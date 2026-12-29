from datetime import date

import pytest
import requests

from clearwatt import ingest
from clearwatt.config import ConfigError, Settings
from tests.payloads import make_payload

DAY = date(2026, 12, 28)
FAST = dict(backoff_s=0, attempts=2)


@pytest.fixture(autouse=True)
def fresh_state():
    ingest._down_until.clear()
    ingest._cache.clear()
    yield
    ingest._down_until.clear()
    ingest._cache.clear()


class FakeResponse:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


class QueueSession:
    """Answers requests in order."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def get(self, url, params=None, **kwargs):
        self.calls.append((url, params))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


class SmardSession:
    """Fake SMARD, shaped like the real files: index_<resolution>.json lists the start of each weekly
    file (Monday 00:00 Berlin, in ms), and each file holds a week of [timestamp_ms, price] pairs."""

    MONDAY_DEC_28 = 1798412400000  # 2026-12-28 00:00 Berlin = 2026-12-27 23:00 UTC
    WEEK_MS = 7 * 86_400_000

    def __init__(self, resolutions=("quarterhour",), down=False):
        self.resolutions = resolutions
        self.down = down
        self.calls = []

    def get(self, url, params=None, **kwargs):
        self.calls.append(url)
        if "energy-charts" in url or self.down:
            raise requests.ConnectionError("No route to host")
        resolution = "quarterhour" if "quarterhour" in url else "hour"
        if resolution not in self.resolutions:
            return FakeResponse(404)
        if "index_" in url:
            return FakeResponse(
                payload={"timestamps": [self.MONDAY_DEC_28 - self.WEEK_MS, self.MONDAY_DEC_28]}
            )
        file_start = int(url.rsplit("_", 1)[1].removesuffix(".json"))
        step_ms = (15 if resolution == "quarterhour" else 60) * 60_000
        points = [[file_start + i * step_ms, 50.0 + i % 7] for i in range(self.WEEK_MS // step_ms)]
        return FakeResponse(payload={"meta_data": {"version": 1}, "series": points})


def settings(**kw):
    return Settings(local_data_dir="data", **kw)


def test_energy_charts_request_covers_the_local_day_in_utc():
    session = QueueSession([FakeResponse(payload=make_payload(DAY))])
    payload = ingest.fetch_energy_charts(settings(), DAY, session=session, **FAST)
    url, params = session.calls[0]
    assert params == {"bzn": "DE-LU", "start": "2026-12-27T23:00Z", "end": "2026-12-28T23:00Z"}
    assert payload["source"] == "energy-charts"


def test_retries_then_success():
    session = QueueSession(
        [
            FakeResponse(429, headers={"Retry-After": "0"}),
            FakeResponse(503),
            FakeResponse(payload=make_payload(DAY)),
        ]
    )
    payload = ingest.fetch_energy_charts(settings(), DAY, session=session, backoff_s=0, attempts=3)
    assert len(session.calls) == 3 and len(payload["price"]) == 97


def test_client_errors_are_not_retried():
    session = QueueSession([FakeResponse(400)])
    with pytest.raises(ingest.IngestError, match="400"):
        ingest.fetch_energy_charts(settings(), DAY, session=session, **FAST)
    assert len(session.calls) == 1


def test_broken_answer_is_rejected():
    session = QueueSession([FakeResponse(payload={"unix_seconds": [1, 2], "price": [1.0]})])
    with pytest.raises(ingest.IngestError, match="differ in length"):
        ingest.fetch_energy_charts(settings(), DAY, session=session, **FAST)


def test_smard_returns_one_local_day_of_quarter_hours():
    payload = ingest.fetch_smard(settings(), DAY, session=SmardSession(), **FAST)
    assert payload["source"] == "smard" and "SMARD" in payload["license_info"]
    assert len(payload["unix_seconds"]) == 96
    assert payload["unix_seconds"][0] == 1798412400  # 2026-12-28 00:00 Berlin


def test_smard_falls_back_to_hourly_data():
    payload = ingest.fetch_smard(settings(), DAY, session=SmardSession(resolutions=("hour",)), **FAST)
    assert payload["resolution"] == "hour" and len(payload["price"]) == 24


def test_fallback_to_second_source_and_circuit_breaker():
    session = SmardSession()
    s = settings(sources=("energy-charts", "smard"))
    first = ingest.fetch_prices(s, DAY, session=session, **FAST)
    assert first["source"] == "smard"
    calls_to_dead_source = sum("energy-charts" in u for u in session.calls)
    ingest.fetch_prices(s, date(2026, 12, 27), session=session, **FAST)
    assert sum("energy-charts" in u for u in session.calls) == calls_to_dead_source  # skipped the 2nd time


def test_all_sources_down():
    with pytest.raises(ingest.IngestError, match="all sources failed"):
        ingest.fetch_prices(settings(), DAY, session=SmardSession(down=True), **FAST)


def test_settings_validation(monkeypatch):
    monkeypatch.setenv("CLEARWATT_LOCAL_DATA_DIR", "data")
    monkeypatch.setenv("CLEARWATT_BIDDING_ZONE", "XX")
    with pytest.raises(ConfigError, match="BIDDING_ZONE"):
        Settings.from_env()
    monkeypatch.setenv("CLEARWATT_BIDDING_ZONE", "DE-LU")
    monkeypatch.setenv("CLEARWATT_DAY_OFFSET", "2")
    with pytest.raises(ConfigError, match="DAY_OFFSET"):
        Settings.from_env()
    monkeypatch.setenv("CLEARWATT_DAY_OFFSET", "0")
    monkeypatch.setenv("CLEARWATT_SOURCES", "smard, nope")
    with pytest.raises(ConfigError, match="SOURCES"):
        Settings.from_env()
    monkeypatch.setenv("CLEARWATT_SOURCES", "energy-charts,smard")
    assert Settings.from_env().sources == ("energy-charts", "smard")


def test_smard_future_nulls_mean_no_data_yet():
    class NotPublishedYet(SmardSession):
        def get(self, url, params=None, **kwargs):
            answer = super().get(url, params, **kwargs)
            if "index_" not in url and answer.status_code == 200:
                answer._payload["series"] = [[t, None] for t, _ in answer._payload["series"]]
            return answer

    with pytest.raises(ingest.IngestError, match="no prices"):
        ingest.fetch_smard(
            settings(), DAY, session=NotPublishedYet(resolutions=("quarterhour", "hour")), **FAST
        )
