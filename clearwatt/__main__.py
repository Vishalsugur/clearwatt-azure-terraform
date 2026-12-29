"""Command line: run the pipeline locally, load past days, or query local data.

python -m clearwatt run --data-dir data                         # today's prices from the live API
python -m clearwatt run --data-dir data --date 2026-12-01       # one chosen delivery day
python -m clearwatt run --data-dir data --fixture tests/fixtures/price_sample.json
python -m clearwatt backfill --start 2026-10-01 --end 2026-12-28 --data-dir data
python -m clearwatt query sql/daily_summary.sql --data-dir data
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from clearwatt.config import Settings
from clearwatt.pipeline import run_pipeline
from clearwatt.storage import LocalStore

MAX_BACKFILL_DAYS = 366
log = logging.getLogger("clearwatt")


def _date(text: str) -> date:
    return date.fromisoformat(text)


def _settings(data_dir: str) -> Settings:
    os.environ.setdefault("CLEARWATT_LOCAL_DATA_DIR", data_dir)
    return Settings.from_env()


def cmd_run(args: argparse.Namespace) -> int:
    settings = _settings(args.data_dir)
    kwargs = {}
    day = args.date
    if args.fixture:
        payload = json.loads(Path(args.fixture).read_text(encoding="utf-8"))
        kwargs["fetch"] = lambda _settings, _day: payload
        if day is None and payload.get("unix_seconds"):
            # Use the fixture's own delivery day, taken from its first timestamp in local time.
            first = datetime.fromtimestamp(payload["unix_seconds"][0], tz=ZoneInfo(settings.timezone))
            day = first.date()
    summary = run_pipeline(settings, LocalStore(args.data_dir), delivery_date=day, **kwargs)
    print(json.dumps(summary, indent=2, default=str))
    return 0


def cmd_backfill(args: argparse.Namespace) -> int:
    if args.end < args.start:
        raise SystemExit("--end must not be before --start")
    days = (args.end - args.start).days + 1
    if days > MAX_BACKFILL_DAYS:
        raise SystemExit(f"backfill at most {MAX_BACKFILL_DAYS} days per call (asked for {days})")

    settings = _settings(args.data_dir)
    store = LocalStore(args.data_dir)
    failed: list[str] = []
    for i in range(days):
        day = args.start + timedelta(days=i)
        try:
            s = run_pipeline(settings, store, delivery_date=day)
            print(f"{day}  ok      {s['rows_valid']:>3} rows  avg {s['avg_price_eur_mwh']:>8} EUR/MWh")
        except Exception as exc:  # one bad day must not stop the backfill
            failed.append(day.isoformat())
            print(f"{day}  FAILED  {type(exc).__name__}: {exc}")
        if i < days - 1:
            time.sleep(args.pause)  # be gentle: the public API is rate limited per IP
    print(
        f"\n{days - len(failed)} of {days} days loaded." + (f" Failed: {', '.join(failed)}" if failed else "")
    )
    return 1 if failed else 0


def cmd_query(args: argparse.Namespace) -> int:
    from clearwatt.query import run_sql_file

    print(run_sql_file(args.data_dir, args.sql_file).to_string(index=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clearwatt")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="load one delivery day into a local folder")
    run.add_argument("--data-dir", default="data")
    run.add_argument("--date", type=_date, help="delivery day YYYY-MM-DD (default: today)")
    run.add_argument("--fixture", help="use a saved API answer instead of calling the API")
    run.set_defaults(func=cmd_run)

    backfill = sub.add_parser("backfill", help="load a range of past delivery days, one request per day")
    backfill.add_argument("--start", type=_date, required=True)
    backfill.add_argument("--end", type=_date, required=True)
    backfill.add_argument("--data-dir", default="data")
    backfill.add_argument("--pause", type=float, default=3.0, help="seconds between requests")
    backfill.set_defaults(func=cmd_backfill)

    query = sub.add_parser("query", help="run a SQL file with DuckDB on local data")
    query.add_argument("sql_file")
    query.add_argument("--data-dir", default="data")
    query.set_defaults(func=cmd_query)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
