"""Tests for talent milestones, consent and privacy. All data is FICTIONAL."""

import copy
import datetime as dt
import hashlib
import json
import os

import pytest

from tools.milestones import cli
from tools.milestones.categories import (CATEGORIES, CATEGORY_KEYS, EVIDENCE_CHECKLISTS, ValidationError,
                                         category_index, check_evidence)
from tools.milestones.consent import (UnderageError, age_on, check_age, create_consent_record,
                                      profile_visibility, validate_consent_record, withdraw_consent)
from tools.milestones.evidence import (build_evidence_package, canonical_json, proof_hash, verify_proof_file,
                                       write_package)
from tools.milestones.privacy import lint_public_profile, scan_text
from tools.milestones.profile import onboard, public_view, validate_profile

EX = os.path.join(os.path.dirname(__file__), "..", "examples")
WALLET = "0x00000000000000000000000000000000000000a1"
CHECK = "2026-12-15T12:00:00Z"


def load_ex(name):
    with open(os.path.join(EX, name), encoding="utf-8") as f:
        return json.load(f)


def consent(**over):
    kw = dict(talent_id="FICT-T-001", wallet=WALLET, consent_version="v1.0", date_of_birth="2000-05-20",
              consented_at="2026-12-15T12:05:00Z", checked_at=CHECK)
    kw.update(over)
    return create_consent_record(**kw)


# ---------- categories ----------

def test_category_keys_match_onchain_enum_order():
    assert CATEGORY_KEYS == ("athletics", "academics_professions", "entrepreneurship", "creative_talent",
                             "leadership_service")
    assert [i for i, _, _ in CATEGORIES] == [0, 1, 2, 3, 4]
    assert [label for _, _, label in CATEGORIES] == ["Athletics", "Academics & Professions", "Entrepreneurship",
                                                     "Creative Talent", "Leadership & Service"]
    assert category_index("leadership_service") == 4
    assert set(EVIDENCE_CHECKLISTS) == set(CATEGORY_KEYS)
    with pytest.raises(ValidationError):
        category_index("Athletics")  # labels are not machine keys


# ---------- age / consent ----------

def test_age_is_computed_at_time_of_check():
    dob = "2008-12-16"
    assert check_age(dob, "2026-12-15T23:59:59Z")["is_18_plus"] is False  # one day short
    assert check_age(dob, "2026-12-16T00:00:00Z")["is_18_plus"] is True   # 18th birthday
    # timezone: 2026-12-16T01:00+05:00 is still 2026-12-15 in UTC -> under 18
    assert check_age(dob, "2026-12-16T01:00:00+05:00")["is_18_plus"] is False


def test_leap_day_birthday_is_strict():
    assert age_on(dt.date(2008, 2, 29), dt.date(2026, 2, 28)) == 17
    assert age_on(dt.date(2008, 2, 29), dt.date(2026, 3, 1)) == 18


def test_age_check_result_never_contains_dob():
    r = check_age("2000-05-20", CHECK)
    assert "2000" not in json.dumps(r) and set(r) == {"checked_at", "is_18_plus", "method"}


def test_future_or_bad_dob_rejected():
    with pytest.raises(ValidationError):
        check_age("2030-01-01", CHECK)
    with pytest.raises(ValidationError):
        check_age("20-05-2000", CHECK)
    with pytest.raises(ValidationError):
        check_age("2000-05-20", "2026-12-15T12:00:00")  # timestamp without timezone


def test_minor_cannot_consent():
    with pytest.raises(UnderageError):
        consent(date_of_birth="2010-08-01")


def test_consent_must_be_the_talents_own():
    with pytest.raises(ValidationError, match="themself"):
        consent(given_by="guardian")
    with pytest.raises(ValidationError, match="own wallet"):
        consent(signed_by_wallet="0x00000000000000000000000000000000000000ff")
    with pytest.raises(ValidationError):
        consent(wallet="not-a-wallet")
    with pytest.raises(ValidationError):
        consent(consented_at="2026-12-15T11:00:00Z")  # before the 18+ check


def test_consent_record_shape_and_validation():
    rec = consent()
    assert rec["status"] == "active" and rec["given_by"] == "self" and rec["age_check"]["is_18_plus"] is True
    assert "date_of_birth" not in rec and "2000-05-20" not in json.dumps(rec)
    assert validate_consent_record(rec, WALLET) == []
    assert validate_consent_record(rec, "0x00000000000000000000000000000000000000ff")
    bad = dict(rec, age_check=dict(rec["age_check"], is_18_plus=False))
    assert any("18+" in p for p in validate_consent_record(bad))
    assert validate_consent_record(dict(rec, date_of_birth="2000-05-20"))


def test_withdrawal_hides_profile():
    rec = consent()
    assert profile_visibility(rec) == "public"
    w = withdraw_consent(rec, "2026-12-20T09:00:00Z")
    assert w["status"] == "withdrawn" and w["withdrawn_at"] == "2026-12-20T09:00:00Z"
    assert rec["status"] == "active"  # original untouched
    assert profile_visibility(w) == "hidden"
    assert profile_visibility(None) == "hidden"
    assert withdraw_consent(w, "2027-01-01T00:00:00Z")["withdrawn_at"] == "2026-12-20T09:00:00Z"
    with pytest.raises(ValidationError):
        withdraw_consent(rec, "2026-01-01T00:00:00Z")


# ---------- profile / onboarding ----------

def test_onboard_adult_and_reject_minor():
    d = onboard(load_ex("profile_adult.json"), CHECK)
    assert d["accepted"] and d["category_index"] == 0 and d["visibility"] == "hidden"
    assert "date_of_birth" not in json.dumps(d) and "2000-05-20" not in json.dumps(d)
    with pytest.raises(UnderageError, match="under 18"):
        onboard(load_ex("profile_minor.json"), CHECK)


def test_minor_rejected_even_with_forged_consent_record():
    prof = load_ex("profile_minor.json")
    prof["consent"] = {"talent_id": "FICT-T-002", "wallet": prof["wallet"], "given_by": "self",
                       "consent_version": "v1.0", "consented_at": CHECK, "status": "active", "withdrawn_at": None,
                       "age_check": {"checked_at": CHECK, "is_18_plus": True, "method": "forged"}}
    with pytest.raises(UnderageError):
        onboard(prof, CHECK)  # age is always recomputed from the DOB at check time


def test_talent_who_turns_18_later_is_accepted_then():
    prof = load_ex("profile_minor.json")  # DOB 2010-08-01
    with pytest.raises(UnderageError):
        onboard(prof, "2028-07-31T23:00:00Z")
    assert onboard(prof, "2028-08-01T00:00:00Z")["accepted"]


def test_profile_validation_errors():
    prof = load_ex("profile_adult.json")
    for k, v in (("category", "soccer"), ("level", "global"), ("wallet", "0x123")):
        bad = dict(prof, **{k: v})
        assert validate_profile(bad), k
    bad = copy.deepcopy(prof)
    del bad["date_of_birth"]
    assert "missing 'date_of_birth'" in validate_profile(bad)
    bad = copy.deepcopy(prof)
    bad["public_profile"]["bio"] = "reach me at fictional@example.com"
    assert any("email" in p for p in validate_profile(bad))


def test_public_view_requires_active_consent():
    prof = load_ex("profile_adult.json")
    assert public_view(prof) is None  # no consent yet
    prof["consent"] = consent()
    view = public_view(prof)
    assert view["visibility"] == "public" and "date_of_birth" not in view and "wallet" not in view
    assert lint_public_profile(view) == []
    prof["consent"] = withdraw_consent(prof["consent"], "2026-12-20T00:00:00Z")
    assert public_view(prof) is None
    assert onboard(prof, CHECK)["visibility"] == "hidden"


# ---------- privacy linter ----------

def test_clean_public_profile_passes():
    assert lint_public_profile(load_ex("public_profile.json")) == []


def test_bad_public_profile_blocked_for_every_category_of_personal_data():
    rules = {v["rule"] for v in lint_public_profile(load_ex("public_profile_bad.json"))}
    assert {"email", "phone", "street_address", "date_of_birth", "id_number", "gps", "forbidden_field",
            "not_whitelisted"} <= rules


@pytest.mark.parametrize("text,rule", [
    ("contact fictional@example.com", "email"),
    ("contact fictional [at] example [dot] com", "email"),
    ("call +1 555-010-0199", "phone"),
    ("call (555) 010 0199", "phone"),
    ("call 5550100199", "phone"),
    ("+44 20 7946 0958", "phone"),
    ("lives at 42 Example Oak Street", "street_address"),
    ("1200 NW Fictional Ave.", "street_address"),
    ("P.O. Box 77", "street_address"),
    ("Apt 4", "street_address"),
    ("Springfield FL 32000", "street_address"),
    ("born on 2000-05-20", "date_of_birth"),
    ("Born May 20", "date_of_birth"),
    ("DOB: 05/20/2000", "date_of_birth"),
    ("born in 2000", "date_of_birth"),
    ("SSN 000-12-3456", "id_number"),
    ("passport no. X12345678", "id_number"),
    ("driver's license D1234567", "id_number"),
    ("account 123456789012", "phone"),
    ("training at 26.12345, -80.12345", "gps"),
    ("mailto:someone", "contact_link"),
])
def test_scan_text_detects_personal_data(text, rule):
    assert rule in {v["rule"] for v in scan_text(text)}


@pytest.mark.parametrize("text", [
    "Scored 21 goals in the 2025 season",
    "Won the U17 regional title in 2024",
    "Led 4 teams the right way",
    "Pass accuracy 0.875, 0.912",
    "Milestone achieved 2025-11-02",
    "Passport to success",
    "0x" + "ab" * 32,
    "ipfs://bafyfictionalproofcid",
])
def test_scan_text_no_false_positives_on_normal_text(text):
    assert scan_text(text) == []


def test_whitelist_and_link_rules():
    base = load_ex("public_profile.json")
    for key, val in (("wallet", WALLET), ("real_name", "x"), ("city", "Anytown")):
        assert any(v["rule"] == "not_whitelisted" for v in lint_public_profile(dict(base, **{key: val})))
    assert lint_public_profile(dict(base, links=["http://insecure.example.org"]))
    assert lint_public_profile(dict(base, links=["tel:+15550100199"]))
    assert lint_public_profile(dict(base, country="Anytown, Florida"))
    assert lint_public_profile(dict(base, category="soccer"))
    assert lint_public_profile(dict(base, milestones=[{"title": "x", "proof_hash": "0x12"}]))
    assert lint_public_profile(dict(base, milestones=[{"title": "x", "location": {"lat": 1.0}}]))
    assert lint_public_profile([]) and lint_public_profile(dict(base, talent_ref="Jane Doe"))


# ---------- evidence ----------

SPEC = load_ex("milestone_spec.json")


def build(**over):
    s = dict(SPEC)
    s.update(over)
    return build_evidence_package(s["title"], s["category"], s["talent_ref"], s["evidence"], s.get("achieved_on"),
                                  s.get("consent"), base_dir=EX)


def test_evidence_package_hash_is_sha256_of_canonical_json(tmp_path):
    pkg = build()
    proof = pkg["proof"]
    expected = "0x" + hashlib.sha256(
        json.dumps(proof, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    assert pkg["on_chain"]["proofHash"] == expected == proof_hash(proof)
    assert len(bytes.fromhex(expected[2:])) == 32  # fits bytes32
    with open(os.path.join(EX, "evidence", "club_letter.txt"), "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() in {e.get("sha256") for e in proof["evidence"]}
    paths = write_package(pkg, str(tmp_path))
    assert verify_proof_file(paths["proof"], expected)
    assert not verify_proof_file(paths["proof"], "0x" + "00" * 32)
    assert build()["on_chain"]["proofHash"] == expected  # deterministic
    assert canonical_json(proof) == open(paths["proof"], "rb").read()


def test_evidence_output_contains_no_file_names_or_paths():
    text = json.dumps(build())
    assert "match_report.txt" not in text and "evidence/" not in text and EX not in text


def test_evidence_order_does_not_change_hash():
    a = build()
    b = build(evidence=list(reversed(SPEC["evidence"])))
    assert a["on_chain"]["proofHash"] == b["on_chain"]["proofHash"]


@pytest.mark.parametrize("category,good,bad", [
    ("athletics", [{"type": "match_report", "uri": "https://example.org/r"}],
     [{"type": "video_link", "uri": "https://example.org/v"}]),
    ("academics_professions", [{"type": "certificate", "issuer": "Fictional University", "uri": "https://example.org/c"}],
     [{"type": "certificate", "uri": "https://example.org/c"}]),  # issuer missing
    ("entrepreneurship", [{"type": "business_registration", "issuer": "Fictional State Registry", "uri": "https://example.org/b"},
                          {"type": "revenue_summary", "uri": "https://example.org/rev"}],
     [{"type": "business_registration", "issuer": "Fictional State Registry", "uri": "https://example.org/b"}]),
    ("creative_talent", [{"type": "published_work_link", "uri": "https://example.org/song"}],
     [{"type": "media_article", "uri": "https://example.org/a"}]),
    ("leadership_service", [{"type": "organization_letter", "issuer": "Fictional Food Bank", "uri": "https://example.org/l"}],
     [{"type": "match_report", "uri": "https://example.org/r"}]),  # wrong category type
])
def test_category_checklists(category, good, bad):
    assert check_evidence(category, good) == []
    assert check_evidence(category, bad)
    build_evidence_package("FICTIONAL milestone", category, "FICT-T-001", good)
    with pytest.raises(ValidationError, match="rejected"):
        build_evidence_package("FICTIONAL milestone", category, "FICT-T-001", bad)


def test_evidence_rejects_personal_data_and_bad_inputs():
    with pytest.raises(ValidationError, match="email"):
        build(title="Goal record - contact fictional@example.com")
    with pytest.raises(ValidationError, match="talent_ref"):
        build(talent_ref="fictional@example.com")
    with pytest.raises(ValidationError):
        build(title="x" * 81)
    with pytest.raises(ValidationError, match="file not found"):
        build(evidence=[{"type": "match_report", "file": "evidence/missing.pdf"}])
    with pytest.raises(ValidationError, match="https"):
        build(evidence=[{"type": "match_report", "uri": "http://example.org/r"}])
    with pytest.raises(ValidationError, match="needs a file"):
        build(evidence=[{"type": "match_report"}])
    with pytest.raises(ValidationError):
        build(category="soccer")
    with pytest.raises(ValidationError):
        build(evidence=[])


def test_evidence_refused_after_consent_withdrawn():
    rec = consent()
    assert build(consent=rec)["on_chain"]["proofHash"].startswith("0x")
    with pytest.raises(ValidationError, match="consent"):
        build(consent=withdraw_consent(rec, "2026-12-20T00:00:00Z"))


# ---------- CLI ----------

def test_cli_flow(tmp_path, capsys):
    p = lambda n: os.path.join(EX, n)  # noqa: E731
    assert cli.main(["categories"]) == 0
    assert cli.main(["onboard", "--profile", p("profile_adult.json"), "--checked-at", CHECK]) == 0
    assert cli.main(["onboard", "--profile", p("profile_minor.json"), "--checked-at", CHECK]) == 3
    assert cli.main(["consent", "--profile", p("profile_minor.json"), "--version", "v1.0",
                     "--out", str(tmp_path / "c_minor.json")]) == 3
    assert not (tmp_path / "c_minor.json").exists()
    c = tmp_path / "c.json"
    assert cli.main(["consent", "--profile", p("profile_adult.json"), "--version", "v1.0", "--out", str(c)]) == 0
    assert cli.main(["withdraw", "--consent", str(c), "--out", str(tmp_path / "w.json")]) == 0
    assert json.loads((tmp_path / "w.json").read_text())["status"] == "withdrawn"
    assert cli.main(["lint-public", "--file", p("public_profile.json")]) == 0
    assert cli.main(["lint-public", "--file", p("public_profile_bad.json")]) == 1
    out = tmp_path / "m"
    assert cli.main(["evidence", "--spec", p("milestone_spec.json"), "--out", str(out)]) == 0
    h = json.loads((out / "package.json").read_text())["on_chain"]["proofHash"]
    assert cli.main(["verify", "--proof", str(out / "proof.json"), "--hash", h]) == 0
    assert cli.main(["verify", "--proof", str(out / "proof.json"), "--hash", "0x" + "00" * 32]) == 1


def test_examples_are_marked_fictional():
    assert "FICTIONAL" in open(os.path.join(EX, "README.md")).read()
    for n in ("profile_adult.json", "profile_minor.json", "milestone_spec.json"):
        assert "FICTIONAL" in load_ex(n)["_notice"]
