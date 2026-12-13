import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from api.db import engine
from api.main import app

client = TestClient(app)


def database_has_data():
    try:
        with engine.connect() as conn:
            return conn.execute(text("SELECT COUNT(*) FROM fact_invoice_line")).scalar() > 0
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not database_has_data(), reason="run the pipeline first")


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


def test_unknown_customer_is_404():
    assert client.get("/customers/99999999/summary").status_code == 404
    assert client.get("/customers/CASH/summary").status_code == 404


def test_customer_summary():
    r = client.get("/customers/13085/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["customer_id"] == "13085"
    assert body["invoice_count"] > 0
    assert body["first_order_date"] <= body["last_order_date"]


def test_bad_month_and_limit_are_422():
    assert client.get("/products/top?month=2011-13").status_code == 422
    assert client.get("/products/top?month=March").status_code == 422
    assert client.get("/products/top?month=2011-03&limit=101").status_code == 422
    assert client.get("/products/top?month=2011-03&limit=0").status_code == 422
    assert client.get("/kpis/monthly?start=2011-05&end=2011-01").status_code == 422


def test_top_products_sorted_by_usd():
    r = client.get("/products/top?month=2011-03&limit=5")
    assert r.status_code == 200
    rows = r.json()
    assert len(rows) == 5
    usd = [x["revenue_usd"] for x in rows]
    assert usd == sorted(usd, reverse=True)


def test_monthly_kpis_december_2010():
    r = client.get("/kpis/monthly?start=2010-12&end=2010-12")
    assert r.status_code == 200
    (row,) = r.json()
    assert row["month"] == "2010-12"
    assert row["revenue_gbp"] == 758167.09
    assert row["revenue_usd"] == 1188446.56


def test_monthly_kpis_region_filter():
    url = "/kpis/monthly?start=2010-12&end=2010-12"
    everything = client.get(url).json()[0]
    uk = client.get(url + "&region=UK %26 Ireland").json()
    assert len(uk) == 1                      # the region really has data
    assert 0 < uk[0]["revenue_gbp"] < everything["revenue_gbp"]
    # a region that does not exist returns nothing, not an error
    assert client.get(url + "&region=Atlantis").json() == []


def test_data_quality_summary():
    r = client.get("/data-quality/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["total_issues"] == sum(x["count"] for x in body["by_rule"])
    assert {x["rule"] for x in body["by_rule"]} >= {"R1", "R2", "R3", "R4", "R5", "R7", "R8"}
