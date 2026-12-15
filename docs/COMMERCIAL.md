# Commercial accounting tool: plain-language guide

The commercial tool lives in `tools/commercial/`. It runs on a computer and checks spreadsheets. It does **not** touch the blockchain and it **never sends money**. It gives you a clear report that you, your bookkeeper or your accountant can check and sign off.

## What it is for (and the only things it is for)

1. **Merchandise bookkeeping** for Talent Token and the academy, such as scarves, jerseys and balls: what sold, what came back and what was kept, campaign by campaign.
2. **Working out what a participant is owed**, meaning the talent themself, under **their own signed** merchandise or sponsorship agreement. For example: "$8 for every shirt with their name that was sold and not returned, with at least $500 guaranteed."

## What it will never do (hard rules)

- It never pays token holders, node holders or supporters. If an agreement or sponsorship names a "holder", "node", "supporter" (or "investor", "scout" or "fan") as the person to be paid, the tool **refuses to run**.
- It never uses a talent's **wages, transfer fees, prize money or royalties**. If an agreement says it covers any of those, the tool refuses. (FIFA rules and securities law are the reasons. See `CLAUDE.md`.)
- It refuses an **unsigned** agreement. If an agreement isn't signed, nothing is owed under it.
- Amounts are worked out exactly to the cent, with no rounding errors from computer arithmetic.

## What you give it

| File | What's in it |
|---|---|
| Sales sheet (CSV) | One row per order: order number, product code (SKU), campaign, how many, price each, date |
| Returns sheet (CSV) | One row per return: the original order number, product code, how many came back, date |
| Product list (JSON) | The product codes you really sell. Any other code is flagged as unknown. |
| Participant agreement (JSON) | Who the participant is, that it's signed, start and end dates, $ per unit, optional % of sales, minimum fee and optional cap |
| Sponsorship ledger (JSON, optional) | What each sponsor promised (to the academy or to the participant) and the payments received so far |

Ready-made **FICTIONAL** examples are in `tools/commercial/examples/`.

## What it checks automatically

- **Double entries**: the same order number twice, or an exact copy of a row.
- **Returns that don't add up**: more returned than were sold, or a return for an order that doesn't exist.
- **Bad numbers**: zero or negative quantities or prices, and bad dates.
- **Unknown products** that aren't on your product list.
- **Sales outside the agreement dates**: anything before the start or after the end doesn't count toward the participant's pay.

Nothing gets left out silently. Every row that's skipped appears in the report with the reason.

## How the participant's amount is worked out

1. Count the units sold during the agreement dates, minus the units returned. These are the **kept units**.
2. Kept units × the per-unit amount = **royalty total**.
3. Add the optional percentage of net sales (sales minus refunds).
4. If that total is less than the **minimum fee**, the participant gets the minimum.
5. If there's a **cap**, the amount can't go above it.

Worked example (this is an automated test):

- 100 sold, 10 returned, so 90 kept.
- 90 × $8 = **$720**. The minimum is $500. $720 is more, so **$720 is owed**.
- With 50 sold and 10 returned, 40 × $8 = $320. That's less than the $500 minimum, so **$500 is owed**.

## Sponsorship ledger

For each sponsor deal it shows what was promised, what has arrived, what's still outstanding, and whether the deal is open, paid, overdue or overpaid. Duplicate payments and payments that don't match any deal are listed as exclusions.

## The report

The tool writes two files, `accounting_evidence.json` (for computers) and `accounting_evidence.md` (for people). Both contain:

- the **SHA-256 fingerprint** of every input file, so anyone can later prove which exact spreadsheets were used
- totals per campaign: units sold, returned and kept, gross sales, refunds and net sales
- the participant's amount, showing which rule decided it (earned, minimum or cap)
- the sponsorship balances
- **every exclusion and its reason**

## How to run it

From the project folder:

```
python3 -m tools.commercial.cli report \
  --sales tools/commercial/examples/sales.csv \
  --returns tools/commercial/examples/returns.csv \
  --catalog tools/commercial/examples/catalog.json \
  --agreement tools/commercial/examples/agreement.json \
  --sponsorships tools/commercial/examples/sponsorships.json \
  --as-of 2026-12-15 --out commercial-report
```

The tool finishes with one of three results: `0` means it worked, `2` means an input file has a problem, and `3` means a hard rule refused the run.

Tests: `python3 -m pytest tools/commercial -q`. GitHub runs them on every push.

This report is evidence for a person to review. It is not tax or legal advice. Have your accountant check it before anyone is paid.
