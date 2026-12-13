from decimal import Decimal

import pandas as pd

from pipeline import clean


def small_frame(rows):
    return pd.DataFrame(rows, columns=["source_file", "source_row", "invoice", "quantity"])


def test_r2_cancellation_and_writeoff_are_separate():
    df = small_frame([
        ("t", 1, "489434", 12),    # normal sale
        ("t", 2, "C489449", -12),  # cancellation
        ("t", 3, "489500", -5),    # negative qty on a normal invoice = write-off
        ("t", 4, "c489450", -1),   # lower case c still counts as a cancellation
    ])
    out = clean.r2_flag_cancellations(df, [], {})

    assert out["is_cancellation"].tolist() == [False, True, False, True]
    assert out["is_writeoff"].tolist() == [False, False, True, False]
    # a row is never both
    assert not (out["is_cancellation"] & out["is_writeoff"]).any()


def test_r7_weekend_uses_previous_friday_and_keeps_all_rows():
    fx = pd.DataFrame({
        "rate_date": pd.to_datetime(["2010-12-02", "2010-12-03", "2010-12-06"]).astype("datetime64[ns]"),
        "rate": [Decimal("1.5800"), Decimal("1.5900"), Decimal("1.6000")],
    })
    df = pd.DataFrame({
        "source_file": "t",
        "source_row": [1, 2, 3, 4],
        "invoice_date": pd.to_datetime([
            "2010-12-03 10:00",  # Friday, exact match
            "2010-12-04 11:30",  # Saturday, no rate -> Friday
            "2010-12-05 09:00",  # Sunday, no rate -> Friday
            "2010-12-06 08:15",  # Monday
        ]),
        "gross_gbp": [Decimal("10.00")] * 4,
    })
    issues, stats = [], {}
    out = clean.r7_to_usd(df, fx, issues, stats)

    assert len(out) == 4  # nothing lost
    assert out["fx_rate_date"].astype(str).tolist() == [
        "2010-12-03", "2010-12-03", "2010-12-03", "2010-12-06"
    ]
    assert out["gross_usd"].tolist() == [
        Decimal("15.9000"), Decimal("15.9000"), Decimal("15.9000"), Decimal("16.0000")
    ]
    assert stats["r7_rows_using_earlier_rate"] == 2


def test_r7_never_uses_a_later_rate():
    fx = pd.DataFrame({
        "rate_date": pd.to_datetime(["2010-12-10"]).astype("datetime64[ns]"),
        "rate": [Decimal("1.6")],
    })
    df = pd.DataFrame({
        "source_file": "t", "source_row": [1],
        "invoice_date": pd.to_datetime(["2010-12-09 10:00"]),
        "gross_gbp": [Decimal("1")],
    })
    try:
        clean.r7_to_usd(df, fx, [], {})
    except AssertionError:
        return  # expected: no earlier rate exists, so we stop instead of guessing
    raise AssertionError("should have refused to use a later rate")
