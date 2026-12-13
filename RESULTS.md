# Results

All numbers come from the pipeline run and were re-checked with SQL on the loaded database.

| Item | Value |
|---|---|
| Rows read | 1,067,371 |
| R1 duplicates removed | 34,335 |
| Rows after R1 | 1,033,036 |
| R2 cancellation lines | 19,104 |
| R2 negative quantity, not a cancellation (write-offs) | 3,393 |
| R4 rows excluded (non-product) | 5,674 |
| R5 rows excluded: zero price (flagged) | 6,014 |
| R5 rows excluded: negative price (rejected) | 5 |
| Rows in fact table | 1,033,031 |
| Distinct customers (placeholder not counted) | 5,942 |
| Total revenue GBP | 18,932,945.36 |
| Total revenue USD | 29,888,761.09 |
| December 2010 revenue GBP | 758,167.09 |
| December 2010 revenue USD | 1,188,446.56 |

Revenue is net of cancellations and leaves out non-product and zero-price lines (see ASSUMPTIONS.md).

## Top 5 products by USD revenue, March 2011

| # | Stock code | Description | USD |
|---|---|---|---|
| 1 | 22423 | REGENCY CAKESTAND 3 TIER | 27,178.96 |
| 2 | 85099B | JUMBO BAG RED RETROSPOT | 16,316.73 |
| 3 | 47566 | PARTY BUNTING | 14,675.35 |
| 4 | 85099F | JUMBO BAG STRAWBERRY | 9,431.88 |
| 5 | 85123A | WHITE HANGING HEART T-LIGHT HOLDER | 8,958.84 |

## Data-quality issues per rule

| Rule | Action | Count |
|---|---|---|
| R1 | removed | 34,335 |
| R2 | flagged | 22,497 |
| R3 | flagged | 235,151 |
| R4 | flagged | 5,674 |
| R5 | flagged | 6,014 |
| R5 | rejected | 5 |
| R7 | filled | 133,419 |
| R8 | flagged | 813 |
| | **Total** | **437,908** |

R2 = 19,104 cancellations + 3,393 write-offs, with the one cancellation that has a positive quantity counted among the cancellations.

## Checks
- R7 join: 1,033,031 rows before and after.
- Fact table has no rows without a customer, product, country or date.
- Rerunning the pipeline gives identical counts in every table.
- Total revenue in pandas equals total revenue from SQL to the penny.
- Per-line rounding would give GBP 18,932,945.34 (2 pence lower), see ASSUMPTIONS.md R6.
