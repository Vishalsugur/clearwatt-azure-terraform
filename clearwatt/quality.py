"""Data quality checks. Bad rows are not dropped silently: they go to a 'rejected' table.

Row checks:   missing_price, price_out_of_range, duplicate
Batch checks: schema, licence, empty day, completeness (DST-aware), reject rate
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from clearwatt.ingest import day_window_utc
from clearwatt.transform import COLUMNS


class QualityError(RuntimeError):
    """The run produced data that should not be published (the run fails and alerts)."""


class LicenceError(QualityError):
    """The data does not come with an open licence, so it must not be stored."""


@dataclass
class QualityResult:
    valid: pd.DataFrame
    rejected: pd.DataFrame
    summary: dict = field(default_factory=dict)


def licence_of(payload: dict[str, Any]) -> str:
    return str(payload.get("license_info") or payload.get("license") or "")


def check_licence(payload: dict[str, Any]) -> str:
    """Only CC BY data is stored. Energy-Charts marks some zones as private use only."""
    text = licence_of(payload)
    if "CC BY" not in text.upper():
        raise LicenceError(f"data is not CC BY licensed: {text or 'no licence given'}")
    return text


def expected_intervals(delivery_date: date, tz_name: str, resolution_min: int) -> int:
    start, end = day_window_utc(delivery_date, tz_name)
    return int((end - start).total_seconds() // 60 // resolution_min)  # 92/96/100 on 15-min DST days


def check(
    frame: pd.DataFrame,
    delivery_date: date,
    tz_name: str,
    price_min: float = -600.0,
    price_max: float = 4000.0,
    max_reject_rate: float = 0.05,
    min_completeness: float = 0.95,
) -> QualityResult:
    missing = [c for c in COLUMNS if c not in frame.columns]
    if missing:
        raise QualityError(f"schema check failed, missing columns: {missing}")
    if frame.empty:
        raise QualityError(f"no prices received for {delivery_date}")

    df = frame.copy()
    reason = pd.Series(pd.NA, index=df.index, dtype="object")

    def flag(mask: pd.Series, text: str) -> None:
        # Keep the first reason a row fails on.
        reason.loc[mask & reason.isna()] = text

    flag(df["price_eur_mwh"].isna(), "missing_price")
    in_range = df["price_eur_mwh"].between(price_min, price_max)
    flag(~in_range & df["price_eur_mwh"].notna(), "price_out_of_range")
    flag(df.duplicated(subset=["bidding_zone", "interval_start_utc"], keep="first"), "duplicate")

    rejected = df[reason.notna()].assign(reject_reason=reason[reason.notna()])
    valid = df[reason.isna()]

    resolution = int(df["resolution_min"].dropna().iloc[0]) if df["resolution_min"].notna().any() else 60
    expected = expected_intervals(delivery_date, tz_name, resolution)
    rows_in = len(df)
    reject_rate = len(rejected) / rows_in
    completeness = len(valid) / expected if expected else 0.0
    prices = valid["price_eur_mwh"]
    summary = {
        "rows_in": rows_in,
        "rows_valid": len(valid),
        "rows_rejected": len(rejected),
        "reject_rate": round(reject_rate, 4),
        "rejected_by_reason": rejected["reject_reason"].value_counts().to_dict(),
        "resolution_min": resolution,
        "expected_intervals": expected,
        "completeness": round(completeness, 4),
        "avg_price_eur_mwh": round(float(prices.mean()), 2) if len(prices) else None,
        "min_price_eur_mwh": round(float(prices.min()), 2) if len(prices) else None,
        "max_price_eur_mwh": round(float(prices.max()), 2) if len(prices) else None,
        "negative_intervals": int((prices < 0).sum()),
    }

    if len(valid) == 0:
        raise QualityError("all rows were rejected")
    if reject_rate > max_reject_rate:
        raise QualityError(f"reject rate {reject_rate:.0%} is above the limit of {max_reject_rate:.0%}")
    if completeness < min_completeness:
        raise QualityError(
            f"only {len(valid)} of {expected} intervals are valid ({completeness:.0%}), "
            f"below the limit of {min_completeness:.0%}"
        )

    return QualityResult(
        valid=valid.reset_index(drop=True),
        rejected=rejected.reset_index(drop=True),
        summary=summary,
    )
