"""Hard guardrails for the commercial tool.

Nothing in this package may pay token holders or node holders (or any
"supporter") from a talent's wages, transfer fees, prize money or royalties.
The only payee this tool will ever compute an amount for is the PARTICIPANT
(the talent themself) under their own signed merchandise/sponsorship
agreement. Sponsorship money may be recorded as owed to the academy or to the
participant -- never to holders.

These checks deliberately use an ALLOW-list: any role that is not explicitly
allowed is refused, and the forbidden holder/node/supporter family gets an
explicit, explanatory refusal.
"""

from __future__ import annotations


class GuardrailError(ValueError):
    """Raised when an input would break a Talent Token hard guardrail."""


# Roles we will compute an amount owed to (participant agreements).
ALLOWED_PARTICIPANT_ROLES = frozenset({"talent", "participant"})

# Who a sponsorship commitment may benefit.
ALLOWED_SPONSORSHIP_BENEFICIARIES = frozenset({"academy", "talent", "participant"})

# Explicitly forbidden: anything that looks like a token/node holder or supporter.
_FORBIDDEN_ROLE_WORDS = ("holder", "node", "supporter", "investor", "scout", "fan")

# The only income types this tool handles.
ALLOWED_INCOME_TYPES = frozenset({"merchandise", "sponsorship"})

# Talent income the tool must never touch.
FORBIDDEN_INCOME_TYPES = frozenset(
    {"wages", "salary", "transfer_fee", "transfer_fees", "prize_money", "royalties", "image_rights_income"}
)

GUARDRAIL_TEXT = (
    "This tool never pays token holders, node holders or supporters, and never "
    "uses a talent's wages, transfer fees, prize money or royalties. It only "
    "(a) accounts for Talent Token / academy merchandise and (b) computes what is "
    "owed TO the participant (the talent themself) under their own signed agreement."
)


def _norm(value: object) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def is_forbidden_role(role: object) -> bool:
    r = _norm(role)
    return any(word in r for word in _FORBIDDEN_ROLE_WORDS)


def check_payee_role(role: object, *, allowed=ALLOWED_PARTICIPANT_ROLES, context: str = "payee") -> str:
    """Return the normalised role or raise GuardrailError.

    Holder / node / supporter roles are always refused, whatever ``allowed`` says.
    """
    r = _norm(role)
    if not r:
        raise GuardrailError(f"{context} role is missing; it must be one of {sorted(allowed)}")
    if is_forbidden_role(r):
        raise GuardrailError(
            f"Refused: {context} role '{role}' is a token/node holder or supporter role. " + GUARDRAIL_TEXT
        )
    if r not in allowed:
        raise GuardrailError(f"Refused: {context} role '{role}' is not allowed; allowed roles are {sorted(allowed)}")
    return r


def check_income_type(income_type: object) -> str:
    t = _norm(income_type)
    if t in FORBIDDEN_INCOME_TYPES:
        raise GuardrailError(f"Refused: income type '{income_type}' is talent income this tool must never touch. " + GUARDRAIL_TEXT)
    if t not in ALLOWED_INCOME_TYPES:
        raise GuardrailError(f"Refused: income type '{income_type}' is not supported; use one of {sorted(ALLOWED_INCOME_TYPES)}")
    return t
