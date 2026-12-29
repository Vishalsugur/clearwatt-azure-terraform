import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from clearwatt import ingest
from clearwatt.config import Settings
from clearwatt.pipeline import run_pipeline, target_day
from clearwatt.query import run_sql_file
from clearwatt.storage import LocalStore

ROOT = Path(__file__).parents[1]
FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "price_sample.json").read_text(encoding="utf-8"))
DAY = date(2026, 12, 28)
NOW = datetime(2026, 12, 28, 6, 0, tzinfo=UTC)


def settings(tmp_path, **kw):
    return Settings(local_data_dir=str(tmp_path), **kw)


def run(tmp_path, fetch=lambda s, d: FIXTURE, **kw):
    return run_pipeline(
        settings(tmp_path), LocalStore(tmp_path), delivery_date=DAY, fetch=fetch, now=NOW, **kw
    )


def test_end_to_end_writes_all_outputs(tmp_path):
    summary = run(tmp_path)
    assert summary["status"] == "succeeded"
    assert summary["rows_valid"] == 94 and summary["completeness"] == pytest.approx(0.9792)
    for folder in ("raw", "clean", "rejected"):
        assert (tmp_path / folder / "date=2026-12-28").is_dir(), folder
    assert (tmp_path / "clean" / "date=2026-12-28" / "DE-LU.parquet").is_file()
    assert list((tmp_path / "runs").rglob("*.json"))


def test_rerun_is_idempotent(tmp_path):
    run(tmp_path)
    run(tmp_path)
    assert len(list((tmp_path / "clean").rglob("*.parquet"))) == 1
    daily = run_sql_file(tmp_path, ROOT / "sql" / "daily_summary.sql")
    assert len(daily) == 1 and int(daily.loc[0, "intervals"]) == 94


def test_failed_run_still_writes_run_log(tmp_path):
    def broken(_settings, _day):
        raise ingest.IngestError("API answered 404")

    with pytest.raises(ingest.IngestError):
        run(tmp_path, fetch=broken)
    logs = list((tmp_path / "runs").rglob("*.json"))
    assert len(logs) == 1 and json.loads(logs[0].read_text())["status"] == "failed"


def test_data_without_open_licence_is_never_stored(tmp_path):
    private = dict(FIXTURE, license_info="Private and internal use only")
    with pytest.raises(Exception, match="not CC BY"):
        run(tmp_path, fetch=lambda s, d: private)
    assert not (tmp_path / "raw").exists() and not (tmp_path / "clean").exists()


def test_sql_queries_run_on_pipeline_output(tmp_path):
    run(tmp_path)
    for sql in sorted((ROOT / "sql").glob("*.sql")):
        assert not run_sql_file(tmp_path, sql).empty, f"{sql.name} returned no rows"
    health = run_sql_file(tmp_path, ROOT / "sql" / "health_runs.sql")
    assert int(health.loc[0, "succeeded"]) == 1


def test_target_day_uses_local_time(tmp_path):
    late_evening_utc = datetime(2026, 12, 28, 23, 30, tzinfo=UTC)  # already 29 Dec in Berlin
    assert target_day(settings(tmp_path), late_evening_utc) == date(2026, 12, 29)
    assert target_day(settings(tmp_path, day_offset=1), late_evening_utc) == date(2026, 12, 30)


def test_backfill_keeps_going_after_a_bad_day(tmp_path, monkeypatch, capsys):
    from clearwatt import __main__ as cli
    from clearwatt import pipeline
    from tests.payloads import make_payload

    def fake_fetch(_settings, day):
        if day == date(2026, 12, 2):
            raise ingest.IngestError("API answered 404")
        return make_payload(day)

    monkeypatch.setattr(
        cli,
        "run_pipeline",
        lambda s, store, delivery_date: pipeline.run_pipeline(s, store, delivery_date, fake_fetch),
    )
    monkeypatch.setenv("CLEARWATT_LOCAL_DATA_DIR", str(tmp_path))
    code = cli.main(
        [
            "backfill",
            "--start",
            "2026-12-01",
            "--end",
            "2026-12-03",
            "--data-dir",
            str(tmp_path),
            "--pause",
            "0",
        ]
    )
    assert code == 1
    assert "2 of 3 days loaded" in capsys.readouterr().out
    assert len(list((tmp_path / "clean").rglob("*.parquet"))) == 2
