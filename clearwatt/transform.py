"""Turn the API answer (parallel arrays) into tidy rows: one row per market time unit."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pandas as pd

COLUMNS = [
    "delivery_date",
    "interval_start_utc",
    "interval_start_local",
    "bidding_zone",
    "source",
    "resolution_min",
    "price_eur_mwh",
    "fetched_at_utc",
]


def _price(value: Any) -> float | None:
    # null means "not (yet) available"; anything that is not a number is treated the same way.
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def resolution_minutes(stamps: pd.Series) -> int | None:
    """15 for quarter-hour products (DE-LU since 1 October 2025), 60 for hourly data."""
    diffs = stamps.drop_duplicates().sort_values().diff().dropna()
    if diffs.empty:
        return None
    return int(diffs.median().total_seconds() // 60)


def to_price_rows(
    payload: dict[str, Any],
    bidding_zone: str,
    tz_name: str,
    delivery_date: date,
    fetched_at: datetime,
) -> pd.DataFrame:
    stamps = payload.get("unix_seconds") or []
    prices = [_price(p) for p in payload.get("price") or []]
    frame = pd.DataFrame({"unix_seconds": stamps, "price_eur_mwh": prices})
    if frame.empty:
        return pd.DataFrame(columns=COLUMNS)

    utc = pd.to_datetime(frame["unix_seconds"], unit="s", utc=True)
    local = utc.dt.tz_convert(tz_name)
    # Keep only the delivery day in local time (the API window can include the next midnight).
    keep = local.dt.date == delivery_date
    frame, utc, local = frame[keep], utc[keep], local[keep]

    out = pd.DataFrame(
        {
            "delivery_date": delivery_date,
            "interval_start_utc": utc,
            # Wall-clock time in the zone, without offset, for hour-of-day and peak/off-peak analysis.
            "interval_start_local": local.dt.tz_localize(None),
            "bidding_zone": bidding_zone,
            "source": str(payload.get("source") or "unknown"),
            "resolution_min": resolution_minutes(utc),
            "price_eur_mwh": pd.to_numeric(frame["price_eur_mwh"], errors="coerce"),
            "fetched_at_utc": pd.Timestamp(fetched_at),
        },
        columns=COLUMNS,
    )
    out["resolution_min"] = out["resolution_min"].astype("Int64")
    return out.reset_index(drop=True)
