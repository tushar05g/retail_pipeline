from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from pipeline.clean import PLACEHOLDER_CUSTOMER

from . import schemas
from .db import get_conn

app = FastAPI(title="Retail sales API")

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"  # YYYY-MM


@app.exception_handler(OperationalError)
def database_down(request: Request, exc: OperationalError):
    return JSONResponse(status_code=503, content={"detail": "database unavailable"})


@app.get("/health", response_model=schemas.Health)
def health(conn=Depends(get_conn)):
    conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@app.get("/customers/{customer_id}/summary", response_model=schemas.CustomerSummary)
def customer_summary(customer_id: str, conn=Depends(get_conn)):
    # the CASH placeholder is not a real customer (R3)
    if customer_id == PLACEHOLDER_CUSTOMER:
        raise HTTPException(404, "customer not found")

    # spend is net of cancellations; invoices and order dates ignore cancellation lines
    row = conn.execute(text("""
        SELECT c.customer_id,
               MIN(CASE WHEN f.is_cancellation = 0 THEN d.full_date END)      AS first_order,
               MAX(CASE WHEN f.is_cancellation = 0 THEN d.full_date END)      AS last_order,
               COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice END) AS invoices,
               ROUND(COALESCE(SUM(CASE WHEN f.is_revenue = 1 THEN f.gross_gbp END), 0), 2) AS spend_gbp,
               ROUND(COALESCE(SUM(CASE WHEN f.is_revenue = 1 THEN f.gross_usd END), 0), 2) AS spend_usd
        FROM dim_customer c
        JOIN fact_invoice_line f ON f.customer_key = c.customer_key
        JOIN dim_date d ON d.date_key = f.date_key
        WHERE c.customer_id = :cid
        GROUP BY c.customer_id
    """), {"cid": customer_id}).mappings().first()

    if row is None:
        raise HTTPException(404, "customer not found")

    # 14 customers appear under more than one country: use the most recent line
    place = conn.execute(text("""
        SELECT k.country_name, k.region
        FROM fact_invoice_line f
        JOIN dim_customer c ON c.customer_key = f.customer_key
        JOIN dim_country k ON k.country_key = f.country_key
        WHERE c.customer_id = :cid
        ORDER BY f.invoice_ts DESC, f.line_id DESC
        LIMIT 1
    """), {"cid": customer_id}).mappings().first()

    return {
        "customer_id": row["customer_id"],
        "country": place["country_name"],
        "region": place["region"],
        "first_order_date": row["first_order"],
        "last_order_date": row["last_order"],
        "invoice_count": row["invoices"],
        "total_spend_gbp": row["spend_gbp"],
        "total_spend_usd": row["spend_usd"],
    }


@app.get("/products/top", response_model=list[schemas.TopProduct])
def top_products(
    month: str = Query(..., pattern=MONTH, description="YYYY-MM"),
    limit: int = Query(10, ge=1, le=100),
    conn=Depends(get_conn),
):
    rows = conn.execute(text("""
        SELECT p.stock_code, p.description,
               SUM(f.quantity)               AS units,
               ROUND(SUM(f.gross_gbp), 2)    AS revenue_gbp,
               ROUND(SUM(f.gross_usd), 2)    AS revenue_usd
        FROM fact_invoice_line f
        JOIN dim_date d    ON d.date_key = f.date_key
        JOIN dim_product p ON p.product_key = f.product_key
        WHERE d.month_label = :month AND f.is_revenue = 1
        GROUP BY p.product_key, p.stock_code, p.description
        ORDER BY SUM(f.gross_usd) DESC, p.stock_code
        LIMIT :limit
    """), {"month": month, "limit": limit}).mappings().all()

    return [
        {"rank": i, "stock_code": r["stock_code"], "description": r["description"],
         "units_sold": int(r["units"]), "revenue_gbp": r["revenue_gbp"],
         "revenue_usd": r["revenue_usd"]}
        for i, r in enumerate(rows, start=1)
    ]


@app.get("/kpis/monthly", response_model=list[schemas.MonthlyKpi])
def monthly_kpis(
    start: str = Query(..., pattern=MONTH, description="YYYY-MM"),
    end: str = Query(..., pattern=MONTH, description="YYYY-MM"),
    region: Optional[str] = Query(None),
    conn=Depends(get_conn),
):
    if start > end:  # YYYY-MM strings sort the same way as dates
        raise HTTPException(422, "start must not be after end")

    rows = conn.execute(text("""
        SELECT d.month_label AS month,
               COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice END) AS invoices,
               SUM(f.quantity)            AS units,
               ROUND(SUM(f.gross_gbp), 2) AS revenue_gbp,
               ROUND(SUM(f.gross_usd), 2) AS revenue_usd
        FROM fact_invoice_line f
        JOIN dim_date d    ON d.date_key = f.date_key
        JOIN dim_country k ON k.country_key = f.country_key
        WHERE f.is_revenue = 1
          AND d.month_label BETWEEN :start AND :end
          AND (:region IS NULL OR k.region = :region)
        GROUP BY d.month_label
        ORDER BY d.month_label
    """), {"start": start, "end": end, "region": region}).mappings().all()

    return [
        {"month": r["month"], "invoice_count": r["invoices"], "units_sold": int(r["units"]),
         "revenue_gbp": r["revenue_gbp"], "revenue_usd": r["revenue_usd"]}
        for r in rows
    ]


@app.get("/data-quality/summary", response_model=schemas.DataQualitySummary)
def data_quality_summary(conn=Depends(get_conn)):
    rows = conn.execute(text("""
        SELECT rule, action, COUNT(*) AS n
        FROM data_quality_issue
        GROUP BY rule, action
        ORDER BY rule, action
    """)).mappings().all()

    by_rule = {}
    for r in rows:
        entry = by_rule.setdefault(r["rule"], {"rule": r["rule"], "count": 0, "by_action": {}})
        entry["count"] += r["n"]
        entry["by_action"][r["action"]] = r["n"]

    return {"total_issues": sum(e["count"] for e in by_rule.values()),
            "by_rule": list(by_rule.values())}
