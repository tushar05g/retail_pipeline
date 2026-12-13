from decimal import Decimal, ROUND_HALF_UP

import numpy as np
import pandas as pd

from . import config

PLACEHOLDER_CUSTOMER = "CASH"

KEY_COLS = config.SOURCE_COLUMNS  # the 8 columns that define an "exact" duplicate


def note(issues, rows, rule, action, detail):
    """Add one data-quality entry per row in `rows`."""
    if len(rows) == 0:
        return
    issues.append(pd.DataFrame({
        "rule": rule,
        "action": action,
        "source_file": rows["source_file"].values,
        "source_row": rows["source_row"].values,
        "detail": detail if isinstance(detail, str) else np.asarray(detail),
    }))


def r1_remove_duplicates(raw, issues, stats):
    dup = raw.duplicated(subset=KEY_COLS, keep="first")
    note(issues, raw[dup], "R1", "removed", "exact duplicate of an earlier row")
    stats["rows_read"] = len(raw)
    stats["r1_duplicates_removed"] = int(dup.sum())
    return raw[~dup].copy()


def parse_types(df, issues, stats):
    out = pd.DataFrame({
        "source_file": df["source_file"],
        "source_row": df["source_row"],
        "invoice": df["Invoice"].str.strip(),
        "stock_code": df["StockCode"].str.strip(),
        "description": df["Description"],
        "quantity": pd.to_numeric(df["Quantity"], errors="coerce"),
        "invoice_date": pd.to_datetime(df["InvoiceDate"], errors="coerce"),
        "country_raw": df["Country"].str.strip(),
    })
    # prices as Decimal so no float rounding ever touches the money
    out["price"] = df["Price"].map(_to_decimal)
    # customer id comes as "13085.0" -> "13085"; blank stays blank for R3
    out["customer_id"] = df["Customer ID"].str.strip().str.replace(r"\.0$", "", regex=True)

    bad = out["quantity"].isna() | out["invoice_date"].isna() | out["price"].isna()
    note(issues, out[bad], "PARSE", "rejected", "quantity, date or price could not be read")
    stats["parse_rejected"] = int(bad.sum())
    out = out[~bad].copy()
    out["quantity"] = out["quantity"].astype(int)
    return out


def _to_decimal(s):
    try:
        return Decimal(s)
    except Exception:
        return None


def r2_flag_cancellations(df, issues, stats):
    df["is_cancellation"] = df["invoice"].str.upper().str.startswith("C")
    # a negative quantity on a normal invoice is a write-off, not a return
    df["is_writeoff"] = (df["quantity"] < 0) & ~df["is_cancellation"]

    odd = df["is_cancellation"] & (df["quantity"] > 0)
    note(issues, df[df["is_cancellation"] & ~odd], "R2", "flagged", "cancelled invoice")
    note(issues, df[odd], "R2", "flagged", "cancelled invoice but quantity is positive")
    note(issues, df[df["is_writeoff"]], "R2", "flagged", "negative quantity on a normal invoice (write-off)")

    stats["r2_cancellation_lines"] = int(df["is_cancellation"].sum())
    stats["r2_writeoff_lines"] = int(df["is_writeoff"].sum())
    stats["r2_cancellation_positive_qty"] = int(odd.sum())
    return df


def r3_cash_customers(df, issues, stats):
    blank = df["customer_id"] == ""
    df["is_cash_sale"] = blank
    df.loc[blank, "customer_id"] = PLACEHOLDER_CUSTOMER
    note(issues, df[blank], "R3", "flagged", "no customer id, grouped under placeholder")
    stats["r3_cash_sale_rows"] = int(blank.sum())
    return df


def r4_flag_non_products(df, issues, stats):
    ref = pd.read_csv(config.REFERENCE_DIR / "non_product_codes.csv", dtype=str)
    codes = set(ref["stock_code"].str.strip().str.upper())
    df["stock_code_key"] = df["stock_code"].str.upper()
    df["is_non_product"] = df["stock_code_key"].isin(codes)
    note(issues, df[df["is_non_product"]], "R4", "flagged", "not a product (postage, fee or adjustment)")
    stats["r4_non_product_rows"] = int(df["is_non_product"].sum())
    return df


def r5_odd_prices(df, issues, stats):
    zero = df["price"] == 0
    negative = df["price"] < 0
    df["is_zero_price"] = zero
    note(issues, df[zero], "R5", "flagged", "price is zero, kept but not counted as revenue")
    note(issues, df[negative], "R5", "rejected", "negative price")
    stats["r5_zero_price_rows"] = int(zero.sum())
    stats["r5_negative_price_rows"] = int(negative.sum())
    stats["r5_zero_price_that_are_writeoffs"] = int((zero & df["is_writeoff"]).sum())
    return df[~negative].copy()


def r6_line_total(df):
    # exact: quantity is a whole number and price has at most 3 decimals
    df["gross_gbp"] = [Decimal(q) * p for q, p in zip(df["quantity"], df["price"])]
    # money counted as revenue: real products with a price above zero
    df["is_revenue"] = ~df["is_non_product"] & ~df["is_zero_price"]
    return df


def load_fx():
    fx = pd.read_csv(config.REFERENCE_DIR / "fx_rates_gbp_usd.csv", dtype=str)
    fx["rate_date"] = pd.to_datetime(fx["rate_date"]).astype("datetime64[ns]")
    fx["rate"] = fx["rate"].map(Decimal)
    return fx.sort_values("rate_date").reset_index(drop=True)


def r7_to_usd(df, fx, issues, stats):
    before = len(df)
    df = df.copy()
    df["invoice_day"] = df["invoice_date"].dt.normalize().astype("datetime64[ns]")

    # as-of join: for each invoice day take the latest rate on or before it
    order = df.sort_values("invoice_day", kind="stable")
    joined = pd.merge_asof(
        order, fx[["rate_date"]],
        left_on="invoice_day", right_on="rate_date", direction="backward",
    )
    joined.index = order.index
    df = joined.loc[df.index]

    assert len(df) == before, "R7 join changed the row count"
    assert df["rate_date"].notna().all(), "some invoice dates have no earlier rate"

    rates = dict(zip(fx["rate_date"], fx["rate"]))
    df["fx_rate"] = df["rate_date"].map(rates)
    df["fx_rate_date"] = df["rate_date"].dt.date
    df = df.drop(columns=["rate_date"])
    df["gross_usd"] = [g * r for g, r in zip(df["gross_gbp"], df["fx_rate"])]

    filled = df["invoice_day"].dt.date != df["fx_rate_date"]
    detail = ("no rate on " + df.loc[filled, "invoice_day"].dt.strftime("%Y-%m-%d")
              + ", used " + df.loc[filled, "fx_rate_date"].astype(str))
    note(issues, df[filled], "R7", "filled", detail)
    stats["r7_rows_before_join"] = before
    stats["r7_rows_after_join"] = len(df)
    stats["r7_rows_using_earlier_rate"] = int(filled.sum())
    return df


def r8_country_region(df, issues, stats):
    ref = pd.read_csv(config.REFERENCE_DIR / "country_region.csv", dtype=str)
    names = dict(zip(ref["country_raw"], ref["country_name"]))
    regions = dict(zip(ref["country_raw"], ref["region"]))

    df["country_name"] = df["country_raw"].map(names)
    df["region"] = df["country_raw"].map(regions)

    unmapped = df["country_name"].isna()
    note(issues, df[unmapped], "R8", "flagged", "country not in country_region.csv, set to Unknown")
    df.loc[unmapped, ["country_name", "region"]] = "Unknown"

    unknown = df["country_name"] == "Unknown"
    note(issues, df[unknown & ~unmapped], "R8", "flagged", "country maps to Unknown in the reference file")
    stats["r8_unknown_country_rows"] = int(unknown.sum())
    stats["r8_unmapped_values"] = int(unmapped.sum())
    return df


def run_all(raw):
    issues, stats = [], {}
    fx = load_fx()

    df = r1_remove_duplicates(raw, issues, stats)
    df = parse_types(df, issues, stats)
    df = r2_flag_cancellations(df, issues, stats)
    df = r3_cash_customers(df, issues, stats)
    df = r4_flag_non_products(df, issues, stats)
    df = r5_odd_prices(df, issues, stats)
    df = r6_line_total(df)
    df = r7_to_usd(df, fx, issues, stats)
    df = r8_country_region(df, issues, stats)

    issues = pd.concat(issues, ignore_index=True)
    stats["rows_in_fact"] = len(df)
    return df, issues, stats


def money(x):
    """Round to 2 places - only used when a number is reported."""
    return Decimal(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def save_silver(fact, issues):
    config.SILVER_DIR.mkdir(parents=True, exist_ok=True)
    # Decimal columns are written as text, so no precision is lost
    fact.to_csv(config.SILVER_DIR / "fact_clean.csv.gz", index=False, compression="gzip")
    issues.to_csv(config.SILVER_DIR / "issues.csv.gz", index=False, compression="gzip")
