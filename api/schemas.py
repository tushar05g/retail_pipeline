from datetime import date
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import BaseModel, PlainSerializer

# money is Decimal in Python and already rounded to 2 places by SQL;
# it only becomes a plain JSON number on the way out
Money = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class Health(BaseModel):
    status: str
    database: str


class CustomerSummary(BaseModel):
    customer_id: str
    country: str
    region: str
    first_order_date: Optional[date]
    last_order_date: Optional[date]
    invoice_count: int
    total_spend_gbp: Money
    total_spend_usd: Money


class TopProduct(BaseModel):
    rank: int
    stock_code: str
    description: str
    units_sold: int
    revenue_gbp: Money
    revenue_usd: Money


class MonthlyKpi(BaseModel):
    month: str
    invoice_count: int
    units_sold: int
    revenue_gbp: Money
    revenue_usd: Money


class RuleCount(BaseModel):
    rule: str
    count: int
    by_action: dict[str, int]


class DataQualitySummary(BaseModel):
    total_issues: int
    by_rule: list[RuleCount]
