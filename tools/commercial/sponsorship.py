"""Sponsorship ledger: sponsor commitments vs. payments received, outstanding balance.

SCOPE: records money a SPONSOR has committed/paid to the academy or to the
participant (the talent themself) under a signed sponsorship deal. A
commitment whose beneficiary is a token holder, node holder or supporter is
refused with GuardrailError -- sponsorship money is never routed to holders.

Ledger JSON:
{
  "commitments": [{"commitment_id", "sponsor", "beneficiary_role": "academy"|"talent"|"participant",
                   "beneficiary_id", "amount": "1000.00", "due_date": "YYYY-MM-DD", "signed": true}],
  "payments":    [{"payment_id", "commitment_id", "amount": "250.00", "date": "YYYY-MM-DD"}]
}
"""

from __future__ import annotations

import json
from decimal import Decimal
from .guardrails import ALLOWED_SPONSORSHIP_BENEFICIARIES, check_payee_role
from .util import InputError, fmt, parse_date, to_decimal


def load_ledger(path) -> dict:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise InputError("sponsorship ledger must be a JSON object")
    return data


def build_ledger(data: dict, as_of=None) -> dict:
    as_of = parse_date(as_of, "as_of") if isinstance(as_of, str) else as_of
    exclusions = []
    commitments = {}
    for i, c in enumerate(data.get("commitments", []) or []):
        where = f"commitments[{i}]"
        # Guardrail first: never record sponsorship money as owed to holders.
        check_payee_role(c.get("beneficiary_role"), allowed=ALLOWED_SPONSORSHIP_BENEFICIARIES,
                         context=f"{where} beneficiary")
        cid = str(c.get("commitment_id", "")).strip()
        try:
            if not cid:
                raise InputError("commitment_id is empty")
            if cid in commitments:
                raise InputError(f"duplicate commitment_id '{cid}'")
            if c.get("signed") is not True:
                raise InputError("commitment is not signed")
            amount = to_decimal(c.get("amount"), "amount")
            if amount <= 0:
                raise InputError("amount must be greater than zero")
            due = parse_date(c.get("due_date"), "due_date")
        except InputError as e:
            exclusions.append({"source": "sponsorship", "line": where, "reason_code": "invalid_commitment",
                               "reason": str(e), "record": c})
            continue
        commitments[cid] = {
            "commitment_id": cid, "sponsor": str(c.get("sponsor", "")),
            "beneficiary_role": str(c.get("beneficiary_role")).strip().lower(),
            "beneficiary_id": str(c.get("beneficiary_id", "")),
            "committed": amount, "received": Decimal("0"), "due_date": due, "payments": [],
        }
    seen_payments = set()
    for i, p in enumerate(data.get("payments", []) or []):
        where = f"payments[{i}]"
        pid = str(p.get("payment_id", "")).strip()
        try:
            if not pid:
                raise InputError("payment_id is empty")
            if pid in seen_payments:
                exclusions.append({"source": "sponsorship", "line": where, "reason_code": "duplicate_payment",
                                   "reason": f"payment_id '{pid}' already recorded", "record": p})
                continue
            amount = to_decimal(p.get("amount"), "amount")
            if amount <= 0:
                raise InputError("amount must be greater than zero")
            date = parse_date(p.get("date"), "date")
        except InputError as e:
            exclusions.append({"source": "sponsorship", "line": where, "reason_code": "invalid_payment",
                               "reason": str(e), "record": p})
            continue
        c = commitments.get(str(p.get("commitment_id", "")).strip())
        if c is None:
            exclusions.append({"source": "sponsorship", "line": where, "reason_code": "no_matching_commitment",
                               "reason": f"no valid commitment '{p.get('commitment_id')}'", "record": p})
            continue
        seen_payments.add(pid)
        c["received"] += amount
        c["payments"].append({"payment_id": pid, "amount": fmt(amount), "date": date.isoformat()})
    rows = []
    totals = {"committed": Decimal("0"), "received": Decimal("0"), "outstanding": Decimal("0"), "overpaid": Decimal("0")}
    for c in commitments.values():
        outstanding = c["committed"] - c["received"]
        over = -outstanding if outstanding < 0 else Decimal("0")
        outstanding = max(outstanding, Decimal("0"))
        status = "paid" if outstanding == 0 else ("overdue" if as_of and as_of > c["due_date"] else "open")
        if over:
            status = "overpaid"
        totals["committed"] += c["committed"]
        totals["received"] += c["received"]
        totals["outstanding"] += outstanding
        totals["overpaid"] += over
        rows.append({
            "commitment_id": c["commitment_id"], "sponsor": c["sponsor"],
            "beneficiary_role": c["beneficiary_role"], "beneficiary_id": c["beneficiary_id"],
            "committed": fmt(c["committed"]), "received": fmt(c["received"]),
            "outstanding": fmt(outstanding), "overpaid": fmt(over),
            "due_date": c["due_date"].isoformat(), "status": status, "payments": c["payments"],
        })
    return {"as_of": as_of.isoformat() if as_of else None, "commitments": rows,
            "totals": {k: fmt(v) for k, v in totals.items()}, "exclusions": exclusions}
