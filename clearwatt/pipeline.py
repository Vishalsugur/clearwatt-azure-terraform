"""One pipeline run for one delivery day:
fetch -> save raw -> licence check -> tidy -> quality checks -> save clean and rejected -> run log.

Outputs are partitioned by delivery day and named by bidding zone, so a rerun overwrites
the same files (idempotent) instead of creating duplicates.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from clearwatt import quality
from clearwatt.config import Settings
from clearwatt.ingest import fetch_prices
from clearwatt.storage import Store, json_bytes, parquet_bytes
from clearwatt.transform import to_price_rows

log = logging.getLogger(__name__)

Fetcher = Callable[[Settings, date], dict[str, Any]]


def target_day(settings: Settings, now: datetime) -> date:
    """The delivery day to load: today (offset 0) or tomorrow (offset 1) in the zone's local time."""
    return now.astimezone(ZoneInfo(settings.timezone)).date() + timedelta(days=settings.day_offset)


def run_pipeline(
    settings: Settings,
    store: Store,
    delivery_date: date | None = None,
    fetch: Fetcher = fetch_prices,
    now: datetime | None = None,
) -> dict[str, Any]:
    started = now or datetime.now(UTC)
    day = delivery_date or target_day(settings, started)
    zone = settings.bidding_zone
    run_id = f"{started:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:6]}"
    partition = f"date={day.isoformat()}"
    t0 = time.perf_counter()
    summary: dict[str, Any] = {
        "run_id": run_id,
        "started_at_utc": started.isoformat(),
        "delivery_date": day.isoformat(),
        "bidding_zone": zone,
        "status": "failed",
    }

    try:
        payload = fetch(settings, day)
        summary["source"] = payload.get("source")
        # Licence first: data that is not openly licensed is never written anywhere.
        summary["licence"] = quality.check_licence(payload)
        store.write_bytes("raw", f"{partition}/{zone}.json", json_bytes(payload))

        rows = to_price_rows(payload, zone, settings.timezone, day, started)
        result = quality.check(
            rows,
            day,
            settings.timezone,
            price_min=settings.price_min,
            price_max=settings.price_max,
            max_reject_rate=settings.max_reject_rate,
            min_completeness=settings.min_completeness,
        )

        store.write_bytes("clean", f"{partition}/{zone}.parquet", parquet_bytes(result.valid))
        # Always written (also when empty), so a rerun replaces old rejects for the same day.
        store.write_bytes("rejected", f"{partition}/{zone}.parquet", parquet_bytes(result.rejected))

        summary.update(result.summary)
        summary["status"] = "succeeded"
        return summary
    except Exception as exc:
        summary["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        summary["duration_s"] = round(time.perf_counter() - t0, 3)
        # The run log feeds the health queries (sql/health_*.sql). It is written even if the run fails.
        try:
            store.write_bytes("runs", f"date={started:%Y-%m-%d}/{run_id}.json", json_bytes(summary))
        except Exception:  # pragma: no cover - never hide the original error
            log.exception("could not write run log")
        log.info("clearwatt_run %s", summary)
