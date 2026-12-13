# Assumptions

## General
- **Source file.** I used the Kaggle CSV export, which already has both sheets combined
  (1,067,371 rows, 2009-12-01 to 2011-12-09). The loader also reads the original `.xlsx`
  with both sheets. With the CSV the sheet name is not available, so `source_file` holds the
  file name and `source_row` the row number.
- **Layers.** raw = untouched text copy, silver = cleaned rows, gold = MySQL star schema.
- **Counting order.** Rules run in order, so counts for R2 onward are taken after R1.
- **Logging.** Every row that is removed, rejected, flagged or filled gets a row in
  `data_quality_issue`, with an `action` (removed / rejected / flagged / filled).
  Flags are logged too, not only drops, so counts per rule are rows affected.

## R1 duplicates
Exact match on all 8 source columns, first occurrence kept. 34,335 removed. The two sheets
overlap in early December 2010, so some duplicates come from that overlap.

## R2 cancellations
`is_cancellation` = invoice starts with C (case-insensitive). `is_writeoff` = negative quantity
on a non-cancelled invoice. A row is never both. One cancellation line has a positive quantity;
it is still counted as a cancellation and logged with its own detail text.
All 3,393 write-offs have price 0, so they never affect revenue.

## R3 no customer id
Blank ids become the placeholder customer `CASH` (a real row in `dim_customer` with
`is_placeholder = 1`). "Distinct customers" and the customer endpoint leave it out
(`/customers/CASH/summary` returns 404). Customer ids come as `13085.0`; I strip the `.0`.
"Roughly a fifth": 22.8% of raw rows, 22.8% after R1.

## R4 non-product codes
Matched on upper-cased stock code. `M` and `m` both appear in the reference file.
Rows are kept and flagged (`is_non_product`), and left out of revenue. The reference file has a
`treatment` column, always "exclude", which I read as "exclude from product revenue",
consistent with "keep the rows but mark them". 27 of these rows also have price 0, so they are
counted under both R4 and R5.

## R5 prices
Zero price: kept, flagged `is_zero_price`, not counted as revenue. I did not call the flag
"free sample", because all 3,393 write-offs are also zero price. Negative price: 5 rows, all
"Adjust bad debt" (stock code `B`, invoices starting with A, not in the R4 list). Rejected and
logged, not loaded into the fact table.

## R6 line total
`gross_gbp = quantity x price` using Python `Decimal`. Prices have up to 3 decimals, so the
product is exact. The database stores it exactly (`DECIMAL(18,3)`) and rounding to 2 places
happens only when a number is reported. Rounding each line first would make the grand total
2 pence lower (17 lines have more than 2 decimals).

## R7 USD conversion
As-of join: the latest rate on or before the invoice date, never a later one. The row count is
asserted before and after. 133,419 rows used an earlier rate (all weekends, at most 2 days back).
Stored with each row: `fx_rate` and `fx_rate_date`. `gross_usd = gross_gbp x rate`, exact
(`DECIMAL(22,7)`), rounded only when reported.

## R8 country and region
Mapped through `country_region.csv`. `European Community` and `Unspecified` stay as `Unknown`
(813 rows). Nothing was unmapped. `dim_country` is keyed on the raw value so no information is lost.

## Revenue and API definitions
- **Revenue** = lines that are not non-product and not zero price. Cancellations are included
  as negative lines, so revenue is net.
- **Units sold** = net quantity on revenue lines.
- **Invoice count** = distinct invoices on revenue lines, cancellation invoices excluded.
- **Customer summary**: order dates and invoice count ignore cancellation lines, spend is net.
  14 customers appear in more than one country; I report the country of their latest line.
  61 customers have only cancellations and return 0 invoices with null dates.
- **Products**: keyed on upper-cased stock code (5,304 raw spellings -> 5,131 products).
  Description = the most common one for the code. 353 codes have no description.

## Things in the brief that I noticed
- Brief says to round only at the end but also to store money as DECIMAL; I store exact
  values with extra decimals and round on output.
- R4 says keep and mark, while the reference file says "exclude"; handled as above.
- "Weekends and holidays are missing" in the FX file, but the longest gap I hit was 2 days,
  so only weekends needed filling.
- "A very small number" of negative prices: 5, and they are not in the non-product list.
- A cancellation with a positive quantity exists, which the R2 wording does not expect.
- Two sheets overlap in December 2010, so R1 has to run on the combined data.
