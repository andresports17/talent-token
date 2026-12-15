"""The five talent categories and their evidence checklists.

Machine keys are in the on-chain enum order (index 0..4). Do not reorder:
the index is what a contract stores.
"""

from __future__ import annotations

from typing import Dict, List, Tuple


class ValidationError(ValueError):
    """Raised when a profile, consent record or evidence package is invalid."""


# (index, key, human label) -- order MUST match the on-chain enum.
CATEGORIES: Tuple[Tuple[int, str, str], ...] = (
    (0, "athletics", "Athletics"),
    (1, "academics_professions", "Academics & Professions"),
    (2, "entrepreneurship", "Entrepreneurship"),
    (3, "creative_talent", "Creative Talent"),
    (4, "leadership_service", "Leadership & Service"),
)
CATEGORY_KEYS: Tuple[str, ...] = tuple(k for _, k, _ in CATEGORIES)
CATEGORY_LABELS: Dict[str, str] = {k: label for _, k, label in CATEGORIES}


def category_index(key: str) -> int:
    if key not in CATEGORY_KEYS:
        raise ValidationError(
            f"unknown category '{key}'; use one of: "
            + ", ".join(f"{k} ({CATEGORY_LABELS[k]})" for k in CATEGORY_KEYS)
        )
    return CATEGORY_KEYS.index(key)


# Evidence types that must name who issued them (a club, school, registry...).
ISSUER_REQUIRED = frozenset({
    "club_letter", "federation_record", "transcript", "certificate", "professional_license",
    "business_registration", "accountant_letter", "exhibition_letter", "award_certificate",
    "organization_letter", "release_record",
})

# For each category: "required_any" groups -- at least one evidence item from EACH group.
# "optional" lists other accepted evidence types.
EVIDENCE_CHECKLISTS: Dict[str, dict] = {
    "athletics": {
        "required_any": [["match_report", "club_letter", "federation_record"]],
        "optional": ["video_link", "stats_sheet", "media_article", "award_certificate"],
        "guidance": "An official match report, a signed club letter, or a federation/league record.",
    },
    "academics_professions": {
        "required_any": [["transcript", "certificate", "professional_license"]],
        "optional": ["recommendation_letter", "publication_link", "award_certificate"],
        "guidance": "A transcript, certificate or professional licence, always naming the issuing institution.",
    },
    "entrepreneurship": {
        "required_any": [["business_registration", "accountant_letter"],
                         ["product_link", "customer_contract_summary", "revenue_summary", "media_article"]],
        "optional": ["award_certificate", "pitch_deck_link"],
        "guidance": "Proof the business exists (registration or accountant letter) AND proof of traction.",
    },
    "creative_talent": {
        "required_any": [["published_work_link", "release_record", "exhibition_letter", "award_certificate"]],
        "optional": ["media_article", "video_link", "review_link"],
        "guidance": "A link to the published work, a release record, an exhibition letter or an award.",
    },
    "leadership_service": {
        "required_any": [["organization_letter", "service_hours_log", "award_certificate"]],
        "optional": ["media_article", "photo_link", "recommendation_letter"],
        "guidance": "A letter from the organisation served, a signed service-hours log or an award.",
    },
}


def accepted_evidence_types(category: str) -> List[str]:
    c = EVIDENCE_CHECKLISTS[CATEGORY_KEYS[category_index(category)]]
    out = [t for group in c["required_any"] for t in group] + list(c["optional"])
    return sorted(set(out))


def check_evidence(category: str, items: List[dict]) -> List[str]:
    """Return a list of problems (empty list means the checklist is satisfied)."""
    category_index(category)
    checklist = EVIDENCE_CHECKLISTS[category]
    accepted = set(accepted_evidence_types(category))
    problems = []
    types_present = set()
    for i, item in enumerate(items):
        t = str(item.get("type", "")).strip()
        if t not in accepted:
            problems.append(f"evidence[{i}]: type '{t}' is not accepted for {CATEGORY_LABELS[category]}; "
                            f"accepted: {', '.join(sorted(accepted))}")
            continue
        if t in ISSUER_REQUIRED and not str(item.get("issuer", "")).strip():
            problems.append(f"evidence[{i}]: '{t}' must name its issuer (who issued/signed it)")
            continue
        types_present.add(t)
    for group in checklist["required_any"]:
        if not types_present.intersection(group):
            problems.append(f"missing required evidence for {CATEGORY_LABELS[category]}: at least one of "
                            f"{', '.join(group)} ({checklist['guidance']})")
    return problems
