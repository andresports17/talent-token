# FICTIONAL sample data

Everything in this folder is **FICTIONAL** test data: the products, prices, sponsors,
order numbers, agreement and the "talent" (`FICT-TALENT-001`) are made up.
The rows include deliberate mistakes (duplicates, a return with no sale, an unknown
SKU, a zero quantity, a negative price, a sale before the agreement started) so you
can see how the tool reports exclusions.

Run from the repo root:

    python3 -m tools.commercial.cli report --sales tools/commercial/examples/sales.csv \
      --returns tools/commercial/examples/returns.csv --catalog tools/commercial/examples/catalog.json \
      --agreement tools/commercial/examples/agreement.json \
      --sponsorships tools/commercial/examples/sponsorships.json --as-of 2026-12-15 --out /tmp/commercial-report
