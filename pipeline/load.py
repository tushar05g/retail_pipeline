import pandas as pd
from sqlalchemy import create_engine, text

from . import config

CHUNK = 20000


def get_engine():
    return create_engine(config.DB_URL, pool_pre_ping=True)


def create_tables(engine):
    sql = (config.ROOT / "schema.sql").read_text()
    # strip comment lines, then run statement by statement
    lines = [l.split("--")[0] for l in sql.splitlines()]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


def empty_tables(conn):
    # truncating and reloading is what makes a rerun safe
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
    for table in ("fact_invoice_line", "data_quality_issue",
                  "dim_customer", "dim_product", "dim_country", "dim_date"):
        conn.execute(text(f"TRUNCATE TABLE {table}"))
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def insert(conn, table, df):
    cols = list(df.columns)
    stmt = text(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)})"
    )
    records = df.to_dict("records")
    for i in range(0, len(records), CHUNK):
        conn.execute(stmt, records[i:i + CHUNK])


def build_dimensions(fact):
    customers = pd.DataFrame({"customer_id": sorted(fact["customer_id"].unique())})
    customers["customer_key"] = range(1, len(customers) + 1)
    customers["is_placeholder"] = (customers["customer_id"] == "CASH").astype(int)

    # one description per code: the one used most often, ties broken alphabetically
    named = fact[fact["description"].str.strip() != ""]
    best = (named.groupby(["stock_code_key", "description"]).size().reset_index(name="n")
            .sort_values(["stock_code_key", "n", "description"], ascending=[True, False, True])
            .drop_duplicates("stock_code_key")[["stock_code_key", "description"]])
    products = (fact.groupby("stock_code_key")["is_non_product"].max().reset_index()
                .merge(best, on="stock_code_key", how="left"))
    products["description"] = products["description"].fillna("").str.strip()
    products = products.rename(columns={"stock_code_key": "stock_code"})
    products["is_non_product"] = products["is_non_product"].astype(int)
    products = products.sort_values("stock_code").reset_index(drop=True)
    products["product_key"] = range(1, len(products) + 1)

    countries = (fact[["country_raw", "country_name", "region"]].drop_duplicates()
                 .sort_values("country_raw").reset_index(drop=True))
    countries["country_key"] = range(1, len(countries) + 1)

    days = pd.Series(sorted(fact["invoice_day"].unique()))
    dates = pd.DataFrame({
        "date_key": days.dt.strftime("%Y%m%d").astype(int),
        "full_date": days.dt.date,
        "year": days.dt.year,
        "month": days.dt.month,
        "day": days.dt.day,
        "month_label": days.dt.strftime("%Y-%m"),
        "day_name": days.dt.day_name(),
    })
    return customers, products, countries, dates


def build_fact(fact, customers, products, countries):
    out = fact.merge(customers[["customer_id", "customer_key"]], on="customer_id", how="left")
    out = out.merge(products[["stock_code", "product_key"]],
                    left_on="stock_code_key", right_on="stock_code", how="left",
                    suffixes=("", "_p"))
    out = out.merge(countries[["country_raw", "country_key"]], on="country_raw", how="left")
    assert len(out) == len(fact), "a dimension join changed the row count"
    assert out[["customer_key", "product_key", "country_key"]].notna().all().all()

    out["date_key"] = out["invoice_day"].dt.strftime("%Y%m%d").astype(int)
    out = out.rename(columns={"invoice_date": "invoice_ts"})
    flags = ["is_cancellation", "is_writeoff", "is_cash_sale",
             "is_non_product", "is_zero_price", "is_revenue"]
    for f in flags:
        out[f] = out[f].astype(int)
    cols = ["source_file", "source_row", "invoice", "invoice_ts", "date_key",
            "customer_key", "product_key", "country_key", "quantity", "price",
            "gross_gbp", "fx_rate", "fx_rate_date", "gross_usd"] + flags
    return out[cols]


def load_all(fact, issues):
    engine = get_engine()
    create_tables(engine)

    customers, products, countries, dates = build_dimensions(fact)
    fact_rows = build_fact(fact, customers, products, countries)

    # one transaction: if anything fails, the old data stays untouched
    with engine.begin() as conn:
        empty_tables(conn)
        insert(conn, "dim_customer", customers[["customer_key", "customer_id", "is_placeholder"]])
        insert(conn, "dim_product", products[["product_key", "stock_code", "description", "is_non_product"]])
        insert(conn, "dim_country", countries[["country_key", "country_raw", "country_name", "region"]])
        insert(conn, "dim_date", dates)
        insert(conn, "fact_invoice_line", fact_rows)
        insert(conn, "data_quality_issue",
               issues[["rule", "action", "source_file", "source_row", "detail"]])

    return table_counts(engine)


def table_counts(engine):
    names = ["dim_customer", "dim_product", "dim_country", "dim_date",
             "fact_invoice_line", "data_quality_issue"]
    with engine.connect() as conn:
        return {n: conn.execute(text(f"SELECT COUNT(*) FROM {n}")).scalar() for n in names}
