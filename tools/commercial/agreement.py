"""Participant compensation under the participant's OWN signed agreement.

SCOPE: this computes what is owed TO A PARTICIPANT (the talent themself) for
merchandise/sponsorship under their own signed agreement. It never computes an
amount for token holders, node holders or supporters (refused with
GuardrailError), and it never takes a talent's wages, transfer fees, prize
money or royalties as input. It moves no money; it produces evidence for a
human to review and pay through normal channels.

Agreement JSON fields:
  agreement_id        str   (required)
  participant_id      str   (required)
  participant_role    "talent" | "participant"   (default "talent"; holder/node/supporter refused)
  income_type         "merchandise" | "sponsorship" (default "merchandise")
  signed              true  (required; unsigned agreements are refused)
  start_date/end_date YYYY-MM-DD, inclusive (required)
  royalty_per_unit    "8.00"  per retained (qualifying) unit
  percent_of_net_revenue  "5" means 5% of qualifying net revenue (optional)
  minimum_fee         "500.00"  pay the greater of minimum and earned total (optional)
  cap                 "2000.00" maximum payable (optional; must be >= minimum_fee)
  campaigns / skus    optional lists restricting which sales qualify
  payees              optional; if present, every entry must be the participant
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from typing import List, Optional

from .guardrails import GuardrailError, check_income_type, check_payee_role
from .sales import Return, Sale, returned_units_by_order
from .util import InputError, fmt, money, parse_date, to_decimal


@dataclass
class Agreement:
    agreement_id: str
    participant_id: str
    participant_role: str
    income_type: str
    start_date: object
    end_date: object
    royalty_per_unit: Decimal
    percent_of_net_revenue: Decimal
    minimum_fee: Decimal
    cap: Optional[Decimal]
    campaigns: Optional[List[str]]
    skus: Optional[List[str]]


def _nonneg(data: dict, key: str) -> Decimal:
    d = to_decimal(data.get(key, "0"), key)
    if d < 0:
        raise InputError(f"{key}: must not be negative")
    return d


def parse_agreement(data: dict) -> Agreement:
    if not isinstance(data, dict):
        raise InputError("agreement must be a JSON object")
    role = check_payee_role(data.get("participant_role", "talent"), context="participant")
    # Any extra payee list may only name the participant themself.
    for p in data.get("payees", []) or []:
        check_payee_role((p or {}).get("role"), context="payee")
        if (p or {}).get("id") != data.get("participant_id"):
            raise GuardrailError("Refused: the only payee allowed is the participant named in the agreement")
    income = check_income_type(data.get("income_type", "merchandise"))
    for k in ("agreement_id", "participant_id"):
        if not str(data.get(k, "")).strip():
            raise InputError(f"agreement is missing '{k}'")
    if data.get("signed") is not True:
        raise GuardrailError("Refused: agreement is not signed (signed must be true). Nothing is owed under an unsigned agreement.")
    if "start_date" not in data or "end_date" not in data:
        raise InputError("agreement needs start_date and end_date")
    start, end = parse_date(data["start_date"], "start_date"), parse_date(data["end_date"], "end_date")
    if end < start:
        raise InputError("end_date is before start_date")
    royalty = _nonneg(data, "royalty_per_unit")
    pct = _nonneg(data, "percent_of_net_revenue")
    if pct > 100:
        raise InputError("percent_of_net_revenue cannot exceed 100")
    minimum = _nonneg(data, "minimum_fee")
    cap = None
    if data.get("cap") not in (None, ""):
        cap = _nonneg(data, "cap")
        if cap < minimum:
            raise InputError("cap is lower than minimum_fee; fix the agreement terms")
    if royalty == 0 and pct == 0 and minimum == 0:
        raise InputError("agreement has no royalty, percentage or minimum fee")
    lists = {}
    for k in ("campaigns", "skus"):
        v = data.get(k)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, str) for x in v)):
            raise InputError(f"{k} must be a list of strings")
        lists[k] = v
    return Agreement(str(data["agreement_id"]), str(data["participant_id"]), role, income, start, end,
                     royalty, pct, minimum, cap, lists["campaigns"], lists["skus"])


def load_agreement(path) -> Agreement:
    with open(path, encoding="utf-8") as f:
        return parse_agreement(json.load(f))


def compute_compensation(agreement: Agreement, sales: List[Sale], returns: List[Return]) -> dict:
    """Return the amount owed to the participant plus every excluded sale and why."""
    returned = returned_units_by_order(returns)
    exclusions = []
    gross_units = returned_units = 0
    net_revenue = Decimal("0")
    for s in sales:
        reason = None
        if s.date < agreement.start_date:
            reason = ("outside_agreement_dates", f"sale date {s.date} is before the agreement start {agreement.start_date}")
        elif s.date > agreement.end_date:
            reason = ("outside_agreement_dates", f"sale date {s.date} is after the agreement end {agreement.end_date}")
        elif agreement.campaigns is not None and s.campaign not in agreement.campaigns:
            reason = ("campaign_not_covered", f"campaign '{s.campaign}' is not covered by the agreement")
        elif agreement.skus is not None and s.sku not in agreement.skus:
            reason = ("sku_not_covered", f"SKU '{s.sku}' is not covered by the agreement")
        if reason:
            exclusions.append({"source": "agreement scope (sales line)", "line": s.line, "reason_code": reason[0], "reason": reason[1],
                               "record": {"order_id": s.order_id, "sku": s.sku, "campaign": s.campaign,
                                          "units": s.units, "date": s.date.isoformat()}})
            continue
        r = returned.get(s.order_id, 0)
        gross_units += s.units
        returned_units += r
        net_revenue += s.unit_price * (s.units - r)
    retained = gross_units - returned_units
    royalty_total = money(agreement.royalty_per_unit * retained)
    percent_total = money(net_revenue * agreement.percent_of_net_revenue / Decimal(100))
    earned = royalty_total + percent_total
    if agreement.minimum_fee > earned:
        payable, basis = money(agreement.minimum_fee), "minimum_fee"
    else:
        payable, basis = earned, "earned"
    cap_applied = False
    if agreement.cap is not None and payable > agreement.cap:
        payable, cap_applied = money(agreement.cap), True
    return {
        "agreement_id": agreement.agreement_id,
        "participant_id": agreement.participant_id,
        "participant_role": agreement.participant_role,
        "income_type": agreement.income_type,
        "period": {"start": agreement.start_date.isoformat(), "end": agreement.end_date.isoformat()},
        "qualifying_gross_units": gross_units,
        "qualifying_returned_units": returned_units,
        "qualifying_retained_units": retained,
        "qualifying_net_revenue": fmt(net_revenue),
        "royalty_per_unit": fmt(agreement.royalty_per_unit),
        "royalty_total": fmt(royalty_total),
        "percent_of_net_revenue": str(agreement.percent_of_net_revenue),
        "percent_total": fmt(percent_total),
        "earned_total": fmt(earned),
        "minimum_fee": fmt(agreement.minimum_fee),
        "cap": fmt(agreement.cap) if agreement.cap is not None else None,
        "cap_applied": cap_applied,
        "basis": "cap" if cap_applied else basis,
        "amount_owed_to_participant": fmt(payable),
        "exclusions": exclusions,
    }
