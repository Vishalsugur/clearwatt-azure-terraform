import json
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from clearwatt import quality
from clearwatt.transform import to_price_rows
from tests.payloads import make_payload

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "price_sample.json").read_text(encoding="utf-8"))
DAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)
TZ = "Europe/Berlin"


def rows(payload=FIXTURE, day=DAY):
    return to_price_rows(payload, "DE-LU", TZ, day, NOW)


def check(df, day=DAY, **kw):
    return quality.check(df, day, TZ, **kw)


def test_bad_rows_are_rejected_with_a_reason():
    result = check(rows())
    assert result.summary["rejected_by_reason"] == {"missing_price": 1, "price_out_of_range": 1}
    assert result.summary["rows_valid"] == 94
    assert result.summary["negative_intervals"] == 1  # negative prices are real, not errors
    assert set(result.rejected.reject_reason) == {"missing_price", "price_out_of_range"}


def test_duplicates_are_rejected():
    df = pd.concat([rows(), rows().head(1)], ignore_index=True)
    assert check(df).summary["rejected_by_reason"]["duplicate"] == 1


def test_incomplete_day_fails():
    with pytest.raises(quality.QualityError, match="intervals are valid"):
        check(rows().head(48))


def test_dst_day_is_complete_with_92_intervals():
    spring = date(2026, 3, 29)
    result = check(rows(make_payload(spring), spring), day=spring)
    assert result.summary["expected_intervals"] == 92
    assert result.summary["completeness"] == 1.0


def test_run_fails_above_reject_rate_limit():
    with pytest.raises(quality.QualityError, match="reject rate"):
        check(rows(), max_reject_rate=0.01)


def test_schema_and_empty_checks():
    with pytest.raises(quality.QualityError, match="schema"):
        check(rows().drop(columns=["price_eur_mwh"]))
    with pytest.raises(quality.QualityError, match="no prices"):
        check(rows().iloc[0:0])


def test_licence_must_be_cc_by():
    assert "CC BY" in quality.check_licence(FIXTURE)
    with pytest.raises(quality.LicenceError):
        quality.check_licence({"license_info": "Private and internal use only"})
    with pytest.raises(quality.LicenceError):
        quality.check_licence({})
