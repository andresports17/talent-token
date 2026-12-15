"""Talent Token commercial accounting tools (off-chain, stdlib only).

SCOPE -- READ BEFORE USING
==========================
This package does exactly two things:

  (a) Accounting for Talent Token / academy MERCHANDISE sales and returns
      (reconciliation per campaign, duplicate and error detection).
  (b) Computing what is owed TO A PARTICIPANT -- the talent themself -- under
      THEIR OWN signed merchandise or sponsorship agreement.

It NEVER computes, splits or routes money to token holders, node holders or
supporters, and it never touches a talent's wages, transfer fees, prize money
or royalties (FIFA RSTP Art. 18ter; securities risk). Any payee or beneficiary
whose role is "holder", "node", "supporter" (or a variant) is refused with
``GuardrailError``. The tool moves no money: it only produces accounting
evidence for a human to review.

Money is always ``decimal.Decimal`` -- never float.
"""

from .guardrails import GuardrailError, check_payee_role, check_income_type  # noqa: F401

__all__ = ["GuardrailError", "check_payee_role", "check_income_type"]
