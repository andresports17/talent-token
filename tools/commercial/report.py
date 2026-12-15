"""Builds the JSON + Markdown "accounting evidence" report.

SCOPE: merchandise accounting and the amount owed TO THE PARTICIPANT under
their own signed agreement. The report never lists a payout to token holders,
node holders or supporters. It is evidence for human review -- it moves no money.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from decimal import Decimal
from typing import Optional

from .agreement import compute_compensation, load_agreement
from .guardrails import GUARDRAIL_TEXT
from .sales import LoadResult, load_catalog, load_returns, load_sales, reconcile
from .sponsorship import build_ledger, load_ledger
from .util import fmt, sha256_file

REPORT_VERSION = 1


def _input(role: str, path) -> dict:
    return {"role": role, "file": os.path.basename(str(path)), "sha256": sha256_file(path)}


def build_report(sales_path, returns_path=None, catalog_path=None, agreement_path=None,
                 sponsorship_path=None, as_of: Optional[str] = None) -> dict:
    as_of = as_of or _dt.date.today().isoformat()
    inputs = []
    catalog = None
    if catalog_path:
        inputs.append(_input("catalog", catalog_path))
        catalog = load_catalog(catalog_path)
    inputs.append(_input("sales", sales_path))
    loaded = load_sales(sales_path, catalog, LoadResult(), source=os.path.basename(str(sales_path)))
    if returns_path:
        inputs.append(_input("returns", returns_path))
        load_returns(returns_path, loaded, source=os.path.basename(str(returns_path)))
    exclusions = list(loaded.exclusions)

    recon = reconcile(loaded.sales, loaded.returns)
    recon_out = {k: {kk: (fmt(vv) if not isinstance(vv, int) else vv) for kk, vv in v.items()} for k, v in recon.items()}

    compensation = None
    if agreement_path:
        inputs.append(_input("agreement", agreement_path))
        agreement = load_agreement(agreement_path)  # raises GuardrailError on unsigned / holder payees
        compensation = compute_compensation(agreement, loaded.sales, loaded.returns)
        exclusions.extend(compensation.pop("exclusions"))

    sponsorship = None
    if sponsorship_path:
        inputs.append(_input("sponsorship", sponsorship_path))
        sponsorship = build_ledger(load_ledger(sponsorship_path), as_of=as_of)
        exclusions.extend(sponsorship.pop("exclusions"))

    totals = {"gross_units": 0, "returned_units": 0, "retained_units": 0}
    for v in recon.values():
        for k in totals:
            totals[k] += v[k]
    money_totals = {}
    for k in ("gross_revenue", "refunds", "net_revenue"):
        money_totals[k] = fmt(sum((v[k] for v in recon.values()), start=Decimal("0")))
    return {
        "report": "Talent Token commercial accounting evidence",
        "report_version": REPORT_VERSION,
        "as_of": as_of,
        "scope": GUARDRAIL_TEXT,
        "notice": "Accounting evidence for human review only. Not tax or legal advice. This tool moves no money.",
        "inputs": inputs,
        "accepted": {"sales": len(loaded.sales), "returns": len(loaded.returns)},
        "reconciliation": {"by_campaign": recon_out, "totals": {**totals, **money_totals}},
        "participant_compensation": compensation,
        "sponsorship_ledger": sponsorship,
        "exclusions": exclusions,
        "exclusion_count": len(exclusions),
    }


def _cell(v) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ")


def render_markdown(r: dict) -> str:
    L = [f"# {r['report']}", "", f"As of: {r['as_of']}", "", f"> {r['scope']}", ">",
         f"> {r['notice']}", "", "## Input files (SHA-256)", "", "| Role | File | SHA-256 |", "|---|---|---|"]
    L += [f"| {i['role']} | {_cell(i['file'])} | `{i['sha256']}` |" for i in r["inputs"]]
    L += ["", f"Accepted: {r['accepted']['sales']} sales rows, {r['accepted']['returns']} return rows.", "",
          "## Reconciliation by campaign", "",
          "| Campaign | Orders | Gross units | Returned | Retained | Gross revenue | Refunds | Net revenue |",
          "|---|---|---|---|---|---|---|---|"]
    for name, c in r["reconciliation"]["by_campaign"].items():
        L.append(f"| {_cell(name)} | {c['orders']} | {c['gross_units']} | {c['returned_units']} | {c['retained_units']} "
                 f"| {c['gross_revenue']} | {c['refunds']} | {c['net_revenue']} |")
    t = r["reconciliation"]["totals"]
    L.append(f"| **Total** | | {t['gross_units']} | {t['returned_units']} | {t['retained_units']} "
             f"| {t['gross_revenue']} | {t['refunds']} | {t['net_revenue']} |")
    c = r.get("participant_compensation")
    if c:
        L += ["", "## Amount owed to the participant", "",
              f"Agreement `{_cell(c['agreement_id'])}`, participant `{_cell(c['participant_id'])}` "
              f"({c['participant_role']}, {c['income_type']}), period {c['period']['start']} to {c['period']['end']}.", "",
              "| Item | Value |", "|---|---|",
              f"| Qualifying units sold | {c['qualifying_gross_units']} |",
              f"| Qualifying units returned | {c['qualifying_returned_units']} |",
              f"| Qualifying units retained | {c['qualifying_retained_units']} |",
              f"| Royalty per unit | {c['royalty_per_unit']} |",
              f"| Royalty total | {c['royalty_total']} |",
              f"| % of net revenue ({c['percent_of_net_revenue']}%) on {c['qualifying_net_revenue']} | {c['percent_total']} |",
              f"| Earned total | {c['earned_total']} |",
              f"| Minimum fee | {c['minimum_fee']} |",
              f"| Cap | {c['cap'] if c['cap'] is not None else 'none'} |",
              f"| Basis used | {c['basis']} |",
              f"| **Amount owed to participant** | **{c['amount_owed_to_participant']}** |"]
    s = r.get("sponsorship_ledger")
    if s:
        L += ["", "## Sponsorship ledger", "",
              "| Commitment | Sponsor | Beneficiary | Committed | Received | Outstanding | Due | Status |",
              "|---|---|---|---|---|---|---|---|"]
        for row in s["commitments"]:
            L.append(f"| {_cell(row['commitment_id'])} | {_cell(row['sponsor'])} | {row['beneficiary_role']} "
                     f"| {row['committed']} | {row['received']} | {row['outstanding']} | {row['due_date']} | {row['status']} |")
        st = s["totals"]
        L.append(f"| **Total** | | | {st['committed']} | {st['received']} | {st['outstanding']} | | |")
    L += ["", f"## Exclusions ({r['exclusion_count']})", ""]
    if r["exclusions"]:
        L += ["| Source | Line | Reason code | Reason |", "|---|---|---|---|"]
        L += [f"| {_cell(e['source'])} | {e['line']} | {e['reason_code']} | {_cell(e['reason'])} |" for e in r["exclusions"]]
    else:
        L.append("None.")
    return "\n".join(L) + "\n"


def write_report(report: dict, out_dir) -> tuple:
    os.makedirs(out_dir, exist_ok=True)
    jp = os.path.join(out_dir, "accounting_evidence.json")
    mp = os.path.join(out_dir, "accounting_evidence.md")
    with open(jp, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=False, default=str)
        f.write("\n")
    with open(mp, "w", encoding="utf-8") as f:
        f.write(render_markdown(report))
    return jp, mp
