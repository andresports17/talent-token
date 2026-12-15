"""Command line for talent milestones, consent and privacy.

Guardrails: under-18s are rejected; consent must be the talent's own;
withdrawn consent hides the profile; only hashes and links are produced for
on-chain use -- never personal data.

Usage (from the repo root):
  python3 -m tools.milestones.cli categories
  python3 -m tools.milestones.cli onboard --profile tools/milestones/examples/profile_adult.json --checked-at 2026-12-15T12:00:00Z
  python3 -m tools.milestones.cli consent --profile P --version v1.0 --out consent.json [--at ISO] [--checked-at ISO]
  python3 -m tools.milestones.cli withdraw --consent consent.json --out consent_withdrawn.json [--at ISO]
  python3 -m tools.milestones.cli lint-public --file tools/milestones/examples/public_profile.json
  python3 -m tools.milestones.cli evidence --spec tools/milestones/examples/milestone_spec.json --out out/milestone
  python3 -m tools.milestones.cli verify --proof out/milestone/proof.json --hash 0x...

Exit codes: 0 ok, 1 privacy/validation problems, 2 bad input, 3 rejected (under 18).
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .categories import CATEGORIES, EVIDENCE_CHECKLISTS, ValidationError
from .consent import UnderageError, create_consent_record, withdraw_consent
from .evidence import build_evidence_package, verify_proof_file, write_package
from .privacy import lint_public_profile
from .profile import onboard, validate_profile


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _dump(obj, path=None):
    text = json.dumps(obj, indent=2, sort_keys=True)
    if path:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    else:
        print(text)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tools.milestones.cli", description="Talent milestones, consent and privacy")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("categories", help="list the five categories and evidence checklists")
    o = sub.add_parser("onboard", help="validate a private profile and run the 18+ check")
    o.add_argument("--profile", required=True)
    o.add_argument("--checked-at", help="ISO timestamp of the check (default: now)")
    c = sub.add_parser("consent", help="create the talent's own consent record (18+ only)")
    c.add_argument("--profile", required=True)
    c.add_argument("--version", required=True)
    c.add_argument("--at", help="consent timestamp (default: now)")
    c.add_argument("--checked-at", help="18+ check timestamp (default: now)")
    c.add_argument("--out", required=True)
    w = sub.add_parser("withdraw", help="withdraw consent (profile becomes hidden)")
    w.add_argument("--consent", required=True)
    w.add_argument("--at")
    w.add_argument("--out", required=True)
    l = sub.add_parser("lint-public", help="privacy-lint a public profile before IPFS")
    l.add_argument("--file", required=True)
    e = sub.add_parser("evidence", help="build a milestone evidence package + proof hash")
    e.add_argument("--spec", required=True, help="JSON: title, category, talent_ref, achieved_on, evidence[], consent?")
    e.add_argument("--out", required=True)
    v = sub.add_parser("verify", help="check a proof.json against an on-chain proofHash")
    v.add_argument("--proof", required=True)
    v.add_argument("--hash", required=True)
    a = p.parse_args(argv)

    try:
        if a.cmd == "categories":
            for idx, key, label in CATEGORIES:
                ck = EVIDENCE_CHECKLISTS[key]
                print(f"{idx}  {key:<22} {label}")
                for group in ck["required_any"]:
                    print(f"     required (one of): {', '.join(group)}")
                print(f"     optional: {', '.join(ck['optional'])}")
            return 0
        if a.cmd == "onboard":
            _dump(onboard(_load(a.profile), a.checked_at))
            return 0
        if a.cmd == "consent":
            prof = _load(a.profile)
            problems = [x for x in validate_profile(prof) if not x.startswith("consent")]
            if problems:
                raise ValidationError("; ".join(problems))
            rec = create_consent_record(prof["talent_id"], prof["wallet"], a.version, prof["date_of_birth"],
                                        consented_at=a.at, checked_at=a.checked_at)
            _dump(rec, a.out)
            print(f"Consent recorded for {rec['talent_id']} -> {a.out}")
            return 0
        if a.cmd == "withdraw":
            rec = withdraw_consent(_load(a.consent), a.at)
            _dump(rec, a.out)
            print(f"Consent withdrawn at {rec['withdrawn_at']}; the profile is now hidden.")
            return 0
        if a.cmd == "lint-public":
            violations = lint_public_profile(_load(a.file))
            if violations:
                for x in violations:
                    print(f"BLOCKED {x['path']}: {x['message']} [{x['rule']}]")
                return 1
            print("OK: no personal data found; only whitelisted public fields.")
            return 0
        if a.cmd == "evidence":
            spec = _load(a.spec)
            pkg = build_evidence_package(spec.get("title"), spec.get("category"), spec.get("talent_ref"),
                                         spec.get("evidence") or [], spec.get("achieved_on"), spec.get("consent"),
                                         base_dir=os.path.dirname(os.path.abspath(a.spec)))
            paths = write_package(pkg, a.out)
            print(f"proofHash (bytes32): {pkg['on_chain']['proofHash']}")
            print(f"Wrote {paths['proof']} (upload this to IPFS) and {paths['package']}")
            return 0
        if a.cmd == "verify":
            ok = verify_proof_file(a.proof, a.hash)
            print("MATCH" if ok else "MISMATCH")
            return 0 if ok else 1
    except UnderageError as ex:
        print(f"REJECTED: {ex}", file=sys.stderr)
        return 3
    except ValidationError as ex:
        print(f"INVALID: {ex}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as ex:
        print(f"ERROR: {ex}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
