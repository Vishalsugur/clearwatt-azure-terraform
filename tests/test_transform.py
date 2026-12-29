import json
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from clearwatt.transform import COLUMNS, to_price_rows
from tests.payloads import make_payload

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "price_sample.json").read_text(encoding="utf-8"))
DAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)
TZ = "Europe/Berlin"


def rows(payload=FIXTURE, day=DAY):
    return to_price_rows(payload, "DE-LU", TZ, day, NOW)


def test_one_row_per_quarter_hour_and_next_midnight_dropped():
    df = rows()
    assert list(df.columns) == COLUMNS
    assert len(FIXTURE["unix_seconds"]) == 97
    assert len(df) == 96
    assert (df.resolution_min == 15).all()


def test_local_and_utc_times_line_up():
    df = rows()
    assert df.interval_start_local.iloc[0] == pd.Timestamp("2026-12-28 00:00")
    assert df.interval_start_utc.iloc[0] == pd.Timestamp("2026-12-27 23:00", tz="UTC")
    assert str(df.interval_start_utc.dt.tz) == "UTC"


def test_null_price_becomes_missing():
    df = rows()
    assert df.price_eur_mwh.isna().sum() == 1


def test_dst_days_have_92_and_100_quarter_hours():
    spring, autumn = date(2026, 3, 29), date(2026, 10, 25)
    assert len(rows(make_payload(spring), spring)) == 92
    assert len(rows(make_payload(autumn), autumn)) == 100


def test_hourly_data_is_detected():
    df = rows(make_payload(DAY, minutes=60), DAY)
    assert len(df) == 24
    assert (df.resolution_min == 60).all()


def test_empty_payload_gives_empty_frame():
    df = rows({"unix_seconds": [], "price": []})
    assert df.empty and list(df.columns) == COLUMNS
