"""Command line for the commercial accounting tool.

SCOPE: (a) Talent Token / academy merchandise accounting and (b) what is owed
TO A PARTICIPANT (the talent themself) under their own signed agreement.
Never pays token holders, node holders or supporters; never touches a
talent's wages, transfer fees, prize money or royalties.

Usage (from the repo root):
  python3 -m tools.commercial.cli report \
      --sales tools/commercial/examples/sales.csv \
      --returns tools/commercial/examples/returns.csv \
      --catalog tools/commercial/examples/catalog.json \
      --agreement tools/commercial/examples/agreement.json \
      --sponsorships tools/commercial/examples/sponsorships.json \
      --as-of 2026-12-15 --out out/commercial

Exit codes: 0 ok, 2 bad input, 3 refused by a guardrail.
"""

from __future__ import annotations

import argparse
import sys

from .guardrails import GuardrailError
from .report import build_report, write_report
from .util import InputError


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tools.commercial.cli", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report", help="build the JSON + Markdown accounting evidence report")
    r.add_argument("--sales", required=True)
    r.add_argument("--returns")
    r.add_argument("--catalog", help="SKU catalog JSON; strongly recommended (unknown SKUs are excluded)")
    r.add_argument("--agreement", help="participant's signed agreement JSON")
    r.add_argument("--sponsorships", help="sponsorship ledger JSON")
    r.add_argument("--as-of", help="report date YYYY-MM-DD (default: today)")
    r.add_argument("--out", required=True, help="output folder")
    a = p.parse_args(argv)
    try:
        report = build_report(a.sales, a.returns, a.catalog, a.agreement, a.sponsorships, a.as_of)
    except GuardrailError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 3
    except (InputError, OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    jp, mp = write_report(report, a.out)
    comp = report.get("participant_compensation")
    print(f"Wrote {jp} and {mp}")
    print(f"Accepted {report['accepted']['sales']} sales, {report['accepted']['returns']} returns; "
          f"{report['exclusion_count']} exclusion(s).")
    if comp:
        print(f"Amount owed to participant {comp['participant_id']}: {comp['amount_owed_to_participant']} ({comp['basis']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
