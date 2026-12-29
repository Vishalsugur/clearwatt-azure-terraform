"""Fetch day-ahead electricity prices (EUR/MWh) for one delivery day. No API key is needed.

Two sources, tried in the order of the CLEARWATT_SOURCES setting:
  smard          - SMARD.de, the Bundesnetzagentur's own data (the original source), licence CC BY 4.0
  energy-charts  - Energy-Charts API by Fraunhofer ISE, which republishes the same SMARD data

If a source cannot be reached, the next one is used, and the failed source is skipped for
30 minutes (a simple circuit breaker), so a backfill does not wait on a dead source every day.
Both sources are turned into the same shape: {"source", "license_info", "unix_seconds", "price"}.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from clearwatt.config import Settings

ENERGY_CHARTS_URL = "https://api.energy-charts.info/price"
SMARD_BASE_URL = "https://www.smard.de/app/chart_data"
SMARD_PRICE_FILTER = {"DE-LU": 4169}  # 4169 = day-ahead market price Germany/Luxembourg
# SMARD's terms: CC BY 4.0, attribution "Bundesnetzagentur | SMARD.de" (smard.de/en/datennutzung).
SMARD_LICENCE = "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de"
USER_AGENT = "clearwatt-portfolio-pipeline/0.1 (one request per day)"
MAX_RETRY_AFTER_S = 60
SOURCE_COOLDOWN_S = 1800
CACHE_TTL_S = 600

log = logging.getLogger(__name__)
_down_until: dict[str, float] = {}
_cache: dict[str, tuple[float, Any]] = {}


class IngestError(RuntimeError):
    """The API answered without usable data, or could not be used."""


class SourceUnavailable(IngestError):
    """The source could not be reached after all retries (network error, 5xx or rate limit)."""


class NotFound(IngestError):
    """The source answered 404."""


def day_window_utc(delivery_date: date, tz_name: str) -> tuple[datetime, datetime]:
    """Start and end of a local delivery day in UTC. DST days are 23 or 25 hours long."""
    tz = ZoneInfo(tz_name)
    start = datetime.combine(delivery_date, dtime(0, 0), tzinfo=tz)
    end = datetime.combine(delivery_date + timedelta(days=1), dtime(0, 0), tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def _iso(ts: datetime) -> str:
    return ts.strftime("%Y-%m-%dT%H:%MZ")


def _get_json(
    http: requests.Session,
    url: str,
    params: dict[str, Any] | None,
    *,
    source: str,
    attempts: int,
    backoff_s: float,
    timeout_s: float,
) -> Any:
    """GET with retries. Network errors, 5xx and 429 are retried (Retry-After is honoured).
    404 and other 4xx answers are not retried, because retrying will not fix them."""
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        wait = backoff_s * 2 ** (attempt - 1)
        try:
            response = http.get(url, params=params, timeout=timeout_s, headers={"User-Agent": USER_AGENT})
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), MAX_RETRY_AFTER_S)
                raise requests.HTTPError("rate limited (429)")
            if response.status_code >= 500:
                raise requests.HTTPError(f"server error {response.status_code}")
            if response.status_code == 404:
                raise NotFound(f"{source} answered 404 for {url}")
            if response.status_code >= 400:
                raise IngestError(f"{source} answered {response.status_code} for {url} {params or ''}")
            return response.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            log.warning("%s request failed (attempt %s/%s): %s", source, attempt, attempts, exc)
            if attempt < attempts:
                time.sleep(wait)
    raise SourceUnavailable(f"{source} not reachable after {attempts} attempts: {last_error}")


def _cached_json(http: requests.Session, url: str, **kwargs: Any) -> Any:
    """SMARD serves whole weeks per file, so a backfill reuses each file for 7 days."""
    hit = _cache.get(url)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    data = _get_json(http, url, None, **kwargs)
    _cache[url] = (time.monotonic() + CACHE_TTL_S, data)
    return data


def fetch_energy_charts(
    settings: Settings,
    delivery_date: date,
    session: requests.Session | None = None,
    attempts: int = 4,
    backoff_s: float = 2.0,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """v1 /price answers with parallel arrays unix_seconds[] and price[] and a license_info text.
    The window ends at the next local midnight; transform keeps only rows of the delivery day."""
    start, end = day_window_utc(delivery_date, settings.timezone)
    params = {"bzn": settings.bidding_zone, "start": _iso(start), "end": _iso(end)}
    payload = _get_json(
        session or requests.Session(),
        ENERGY_CHARTS_URL,
        params,
        source="energy-charts",
        attempts=attempts,
        backoff_s=backoff_s,
        timeout_s=timeout_s,
    )
    if not isinstance(payload, dict):
        raise IngestError("energy-charts answer is not a JSON object")
    stamps, prices = payload.get("unix_seconds"), payload.get("price")
    if not isinstance(stamps, list) or not isinstance(prices, list):
        raise IngestError("energy-charts answer has no unix_seconds/price arrays")
    if len(stamps) != len(prices):
        raise IngestError(f"unix_seconds ({len(stamps)}) and price ({len(prices)}) differ in length")
    payload["source"] = "energy-charts"
    return payload


def fetch_smard(
    settings: Settings,
    delivery_date: date,
    session: requests.Session | None = None,
    attempts: int = 4,
    backoff_s: float = 2.0,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    """SMARD chart data: index_<resolution>.json lists the start (ms) of each file, and each file holds
    "series": [[timestamp_ms, price], ...]. Quarter-hour data is tried first, then hourly."""
    zone = settings.bidding_zone
    if zone not in SMARD_PRICE_FILTER:
        raise IngestError(f"the smard source supports only {sorted(SMARD_PRICE_FILTER)}")
    filter_id = SMARD_PRICE_FILTER[zone]
    http = session or requests.Session()
    options = dict(source="smard", attempts=attempts, backoff_s=backoff_s, timeout_s=timeout_s)
    start, end = day_window_utc(delivery_date, settings.timezone)
    start_ms, end_ms = int(start.timestamp() * 1000), int(end.timestamp() * 1000)
    base = f"{SMARD_BASE_URL}/{filter_id}/{zone}"

    for resolution in ("quarterhour", "hour"):
        try:
            index = _cached_json(http, f"{base}/index_{resolution}.json", **options)
        except NotFound:
            continue
        files = sorted(t for t in (index or {}).get("timestamps", []) if isinstance(t, int))
        before = [t for t in files if t <= start_ms]
        needed = before[-1:] + [t for t in files if start_ms < t < end_ms]
        points: dict[int, Any] = {}
        for t in needed:
            data = _cached_json(http, f"{base}/{filter_id}_{zone}_{resolution}_{t}.json", **options)
            for item in (data or {}).get("series", []):
                if isinstance(item, list) and len(item) == 2 and isinstance(item[0], int):
                    if start_ms <= item[0] < end_ms:
                        points[item[0]] = item[1]
        if any(v is not None for v in points.values()):
            ordered = sorted(points.items())
            return {
                "source": "smard",
                "license_info": SMARD_LICENCE,
                "unit": "EUR / MWh",
                "resolution": resolution,
                "unix_seconds": [ms // 1000 for ms, _ in ordered],
                "price": [value for _, value in ordered],
            }
    raise IngestError(f"smard has no prices for {zone} on {delivery_date}")


SOURCES = {"smard": fetch_smard, "energy-charts": fetch_energy_charts}


def fetch_prices(settings: Settings, delivery_date: date, **kwargs: Any) -> dict[str, Any]:
    """Try each configured source in order and return the first usable answer."""
    errors: list[str] = []
    for name in settings.sources:
        if _down_until.get(name, 0.0) > time.monotonic():
            errors.append(f"{name}: skipped, unreachable in the last {SOURCE_COOLDOWN_S // 60} minutes")
            continue
        try:
            return SOURCES[name](settings, delivery_date, **kwargs)
        except SourceUnavailable as exc:
            _down_until[name] = time.monotonic() + SOURCE_COOLDOWN_S
            errors.append(f"{name}: {exc}")
        except IngestError as exc:
            errors.append(f"{name}: {exc}")
        log.warning("source %s failed, trying the next one", name)
    raise IngestError("all sources failed: " + " | ".join(errors))
