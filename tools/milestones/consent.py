"""Talent consent records and the 18+ check.

Guardrails:
  * NEVER TOKENIZE MINORS. Age is computed from the date of birth AS OF THE
    MOMENT OF THE CHECK (the UTC calendar date of ``checked_at``), never from a
    stored age. Anyone under 18 is rejected with ``UnderageError``.
  * Consent must be the talent's OWN consent (given_by == "self"), tied to the
    talent's own wallet. Guardian or third-party consent is not accepted.
  * The consent record stores only the RESULT of the age check (true/false,
    when, how) -- never the date of birth itself.
  * Withdrawing consent makes the profile hidden.

Timestamps are ISO-8601 with a timezone, e.g. "2026-12-15T14:00:00Z".
"""

from __future__ import annotations

import copy
import datetime as _dt
import re
from typing import Optional

from .categories import ValidationError

ADULT_AGE = 18
WALLET_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
CONSENT_VERSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,32}$")


class UnderageError(ValidationError):
    """The person is under 18 at the time of the check. Minors are never tokenized."""


def parse_timestamp(value, field: str = "timestamp") -> _dt.datetime:
    if isinstance(value, _dt.datetime):
        ts = value
    else:
        try:
            ts = _dt.datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            raise ValidationError(f"{field}: '{value}' is not an ISO-8601 timestamp")
    if ts.tzinfo is None:
        raise ValidationError(f"{field}: timestamp must include a timezone (e.g. 'Z' for UTC)")
    return ts.astimezone(_dt.timezone.utc)


def iso(ts: _dt.datetime) -> str:
    return ts.astimezone(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def now_utc() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def parse_dob(value) -> _dt.date:
    try:
        return _dt.date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValidationError("date_of_birth must be a YYYY-MM-DD date")


def age_on(dob: _dt.date, on: _dt.date) -> int:
    """Whole years completed on date ``on``.

    A 29 February birthday counts as reached on 1 March in non-leap years (the
    stricter reading, so nobody is treated as 18 a day early).
    """
    if on < dob:
        raise ValidationError("date_of_birth is in the future relative to the check date")
    years = on.year - dob.year
    if (on.month, on.day) < (dob.month, dob.day):
        years -= 1
    return years


def check_age(date_of_birth, checked_at=None, method: str = "document_review") -> dict:
    """Run the 18+ check at ``checked_at`` (default: now). Returns the result only -- no DOB."""
    ts = parse_timestamp(checked_at, "checked_at") if checked_at is not None else now_utc()
    dob = parse_dob(date_of_birth)
    age = age_on(dob, ts.date())
    if age > 120:
        raise ValidationError("date_of_birth is implausible (over 120 years)")
    return {"checked_at": iso(ts), "is_18_plus": age >= ADULT_AGE, "method": str(method)}


def require_adult(date_of_birth, checked_at=None, method: str = "document_review") -> dict:
    result = check_age(date_of_birth, checked_at, method)
    if not result["is_18_plus"]:
        raise UnderageError("Rejected: the person is under 18 at the time of the check. Minors are never tokenized "
                            "or onboarded.")
    return result


def create_consent_record(talent_id: str, wallet: str, consent_version: str, date_of_birth,
                          consented_at=None, checked_at=None, given_by: str = "self",
                          signed_by_wallet: Optional[str] = None, method: str = "document_review") -> dict:
    """Create the talent's own consent record. Raises UnderageError for anyone under 18."""
    if given_by != "self":
        raise ValidationError("consent must be given by the talent themself (given_by='self'); "
                              "guardian or third-party consent is not accepted")
    if not WALLET_RE.match(str(wallet)):
        raise ValidationError("wallet must be a 0x-prefixed 40-hex-character address")
    signer = signed_by_wallet or wallet
    if signer.lower() != str(wallet).lower():
        raise ValidationError("consent must be signed from the talent's own wallet")
    if not CONSENT_VERSION_RE.match(str(consent_version)):
        raise ValidationError("consent_version must be a short version label such as 'v1.0'")
    if not str(talent_id).strip():
        raise ValidationError("talent_id is required")
    age = require_adult(date_of_birth, checked_at, method)
    consented = parse_timestamp(consented_at, "consented_at") if consented_at is not None else now_utc()
    if consented < parse_timestamp(age["checked_at"]):
        raise ValidationError("consent cannot be recorded before the 18+ check")
    return {
        "talent_id": str(talent_id),
        "wallet": str(wallet),
        "given_by": "self",
        "consent_version": str(consent_version),
        "consented_at": iso(consented),
        "age_check": age,
        "status": "active",
        "withdrawn_at": None,
    }


def validate_consent_record(record: dict, profile_wallet: Optional[str] = None) -> list:
    """Return a list of problems with a consent record (empty = valid)."""
    p = []
    if not isinstance(record, dict):
        return ["consent record must be an object"]
    if "date_of_birth" in record or "dob" in record:
        p.append("consent record must not contain the date of birth; store only the age-check result")
    if record.get("given_by") != "self":
        p.append("consent must be given by the talent themself (given_by='self')")
    if not WALLET_RE.match(str(record.get("wallet", ""))):
        p.append("consent wallet is missing or invalid")
    elif profile_wallet and record["wallet"].lower() != str(profile_wallet).lower():
        p.append("consent wallet does not match the talent's wallet")
    if not CONSENT_VERSION_RE.match(str(record.get("consent_version", ""))):
        p.append("consent_version is missing or invalid")
    for f in ("consented_at",):
        try:
            parse_timestamp(record.get(f), f)
        except ValidationError as e:
            p.append(str(e))
    age = record.get("age_check") or {}
    if age.get("is_18_plus") is not True:
        p.append("18+ check is missing or did not pass; minors are never tokenized")
    try:
        parse_timestamp(age.get("checked_at"), "age_check.checked_at")
    except ValidationError as e:
        p.append(str(e))
    status = record.get("status")
    if status not in ("active", "withdrawn"):
        p.append("status must be 'active' or 'withdrawn'")
    if status == "withdrawn":
        try:
            parse_timestamp(record.get("withdrawn_at"), "withdrawn_at")
        except ValidationError as e:
            p.append(str(e))
    return p


def withdraw_consent(record: dict, at=None) -> dict:
    """Return a copy of the record marked withdrawn. The profile becomes hidden."""
    if record.get("status") == "withdrawn":
        return copy.deepcopy(record)
    ts = parse_timestamp(at, "withdrawn_at") if at is not None else now_utc()
    if ts < parse_timestamp(record.get("consented_at"), "consented_at"):
        raise ValidationError("withdrawal cannot be dated before the consent")
    out = copy.deepcopy(record)
    out["status"] = "withdrawn"
    out["withdrawn_at"] = iso(ts)
    return out


def profile_visibility(record: Optional[dict]) -> str:
    """'public' only while valid consent is active; otherwise 'hidden'."""
    if not record or record.get("status") != "active" or validate_consent_record(record):
        return "hidden"
    return "public"
