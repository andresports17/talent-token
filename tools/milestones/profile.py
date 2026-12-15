"""Talent profile validation and onboarding (off-chain, private record).

The PRIVATE talent profile may hold the date of birth (needed for the 18+
check) -- it is never published and never goes on-chain. Only the
``public_profile`` part is ever published, and only after it passes the
privacy linter and while the talent's consent is active.

Onboarding guardrail: anyone under 18 AT THE TIME OF THE CHECK is rejected
(UnderageError). Minors are never tokenized.

Private profile JSON:
{
  "schema_version": 1,
  "talent_id": "FICT-T-001",          # internal / pseudonymous id
  "display_name": "Fictional Talent",
  "category": "athletics",            # one of the five category keys
  "level": "local|regional|national|international",
  "wallet": "0x...",                  # the talent's own wallet
  "date_of_birth": "YYYY-MM-DD",      # PRIVATE - used only for the 18+ check
  "consent": { ...consent record... },  # optional until consent is given
  "public_profile": { ... }           # optional; what would go to IPFS
}
"""

from __future__ import annotations

from typing import Optional

from .categories import CATEGORY_KEYS, CATEGORY_LABELS, ValidationError, category_index
from .consent import (WALLET_RE, UnderageError, check_age, profile_visibility,
                      validate_consent_record)
from .privacy import LEVELS, lint_public_profile

REQUIRED = ("schema_version", "talent_id", "display_name", "category", "level", "wallet", "date_of_birth")


def validate_profile(profile: dict) -> list:
    """Structural validation of a private talent profile. Returns a list of problems."""
    if not isinstance(profile, dict):
        return ["profile must be a JSON object"]
    p = [f"missing '{k}'" for k in REQUIRED if k not in profile]
    if profile.get("schema_version", 1) != 1:
        p.append("schema_version must be 1")
    if "category" in profile:
        try:
            category_index(profile["category"])
        except ValidationError as e:
            p.append(str(e))
    if "level" in profile and profile["level"] not in LEVELS:
        p.append(f"level must be one of {', '.join(sorted(LEVELS))}")
    if "wallet" in profile and not WALLET_RE.match(str(profile["wallet"])):
        p.append("wallet must be a 0x-prefixed 40-hex-character address")
    if "consent" in profile and profile["consent"] is not None:
        p += [f"consent: {x}" for x in validate_consent_record(profile["consent"], profile.get("wallet"))]
        if profile["consent"].get("talent_id") not in (None, profile.get("talent_id")):
            p.append("consent: talent_id does not match the profile")
    pub = profile.get("public_profile")
    if pub is not None:
        p += [f"public_profile{v['path'][1:]}: {v['message']}" for v in lint_public_profile(pub)]
        if isinstance(pub, dict) and pub.get("category") not in (None, profile.get("category")):
            p.append("public_profile.category does not match the profile category")
    return p


def onboard(profile: dict, checked_at=None, method: str = "document_review") -> dict:
    """Run onboarding checks. Raises UnderageError (under 18) or ValidationError (invalid).

    Returns a decision that contains NO date of birth -- safe to store or log.
    """
    problems = validate_profile(profile)
    if problems:
        raise ValidationError("profile is invalid: " + "; ".join(problems))
    age = check_age(profile["date_of_birth"], checked_at, method)
    if not age["is_18_plus"]:
        raise UnderageError(f"Rejected: talent '{profile['talent_id']}' is under 18 at the time of the check "
                            f"({age['checked_at']}). Minors are never tokenized or onboarded.")
    consent = profile.get("consent")
    visibility = profile_visibility(consent)
    if consent and consent.get("status") == "active":
        next_step = "ready: the talent's own on-chain consent can be recorded"
    elif consent and consent.get("status") == "withdrawn":
        next_step = "consent withdrawn: profile hidden; do not publish or launch"
    else:
        next_step = "waiting for the talent's own consent"
    return {
        "talent_id": profile["talent_id"],
        "category": profile["category"],
        "category_index": CATEGORY_KEYS.index(profile["category"]),
        "category_label": CATEGORY_LABELS[profile["category"]],
        "age_check": age,
        "accepted": True,
        "consent_status": (consent or {}).get("status", "none"),
        "visibility": visibility,
        "next_step": next_step,
    }


def public_view(profile: dict) -> Optional[dict]:
    """What may be published right now, or None if the profile must stay hidden.

    Hidden when there is no active consent (including after withdrawal) or when
    the public profile fails the privacy linter.
    """
    if profile_visibility(profile.get("consent")) != "public":
        return None
    pub = profile.get("public_profile")
    if not isinstance(pub, dict) or lint_public_profile(pub):
        return None
    return dict(pub, consent_status="active", visibility="public")
