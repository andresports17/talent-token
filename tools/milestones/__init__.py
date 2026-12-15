"""Talent milestones, consent and privacy tools (off-chain, stdlib only).

Guardrails enforced here:
  * Never tokenize minors: anyone under 18 at the time of the check is rejected
    from onboarding (age is computed from date of birth on the check date).
  * Consent must be the talent's OWN, from their own wallet. Withdrawing consent
    hides the profile.
  * No personal data on-chain: tools only output hashes and links. The privacy
    linter blocks emails, phone numbers, street addresses, dates of birth, ID
    numbers and exact GPS from anything that will be published to IPFS.
"""

from .categories import CATEGORIES, CATEGORY_KEYS, category_index  # noqa: F401

__all__ = ["CATEGORIES", "CATEGORY_KEYS", "category_index"]
