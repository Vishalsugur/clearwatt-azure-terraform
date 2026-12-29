"""Runtime settings, read from environment variables (Azure app settings in the cloud)."""

from __future__ import annotations

import os
from dataclasses import dataclass 

# Bidding zones this pipeline knows, with the time zone that defines their delivery day.
# Check the licence of a zone before you use it: the pipeline refuses data that is not CC BY.
ZONE_TIMEZONES = {
    "DE-LU": "Europe/Berlin",
    "AT": "Europe/Vienna",
    "BE": "Europe/Brussels",
    "CH": "Europe/Zurich",
    "CZ": "Europe/Prague",
    "DK1": "Europe/Copenhagen",
    "DK2": "Europe/Copenhagen",
    "FR": "Europe/Paris",
    "NL": "Europe/Amsterdam",
    "PL": "Europe/Warsaw",
}


KNOWN_SOURCES = ("smard", "energy-charts")


class ConfigError(ValueError):
    """Raised when a required setting is missing or invalid."""


def _float(name: str, default: str) -> float:
    raw = os.getenv(name, default)
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc


def _int(name: str, default: str) -> int:
    raw = os.getenv(name, default)
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    bidding_zone: str = "DE-LU"
    day_offset: int = 0
    data_account_url: str | None = None
    local_data_dir: str | None = None
    max_reject_rate: float = 0.05
    min_completeness: float = 0.95
    price_min: float = -600.0
    price_max: float = 4000.0
    sources: tuple[str, ...] = ("smard", "energy-charts")
    

    @property
    def timezone(self) -> str:
        return ZONE_TIMEZONES[self.bidding_zone]

    @classmethod
    def from_env(cls) -> "Settings":
        settings = cls(
            bidding_zone=os.getenv("CLEARWATT_BIDDING_ZONE", "DE-LU"),
            day_offset=_int("CLEARWATT_DAY_OFFSET", "0"),
            data_account_url=os.getenv("DATA_ACCOUNT_URL") or None,
            local_data_dir=os.getenv("CLEARWATT_LOCAL_DATA_DIR") or None,
            max_reject_rate=_float("CLEARWATT_MAX_REJECT_RATE", "0.05"),
            min_completeness=_float("CLEARWATT_MIN_COMPLETENESS", "0.95"),
            price_min=_float("CLEARWATT_PRICE_MIN", "-600"),
            price_max=_float("CLEARWATT_PRICE_MAX", "4000"),
            sources=tuple(
                name.strip().lower()
                for name in os.getenv("CLEARWATT_SOURCES", "smard,energy-charts").split(",")
                if name.strip()
            ),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.bidding_zone not in ZONE_TIMEZONES:
            raise ConfigError(f"CLEARWATT_BIDDING_ZONE must be one of {sorted(ZONE_TIMEZONES)}")
        # 0 = today's delivery day, 1 = tomorrow's (published after the noon auction).
        if self.day_offset not in (0, 1):
            raise ConfigError("CLEARWATT_DAY_OFFSET must be 0 (today) or 1 (tomorrow)")
        if not 0 <= self.max_reject_rate <= 1:
            raise ConfigError("CLEARWATT_MAX_REJECT_RATE must be between 0 and 1")
        if not 0 < self.min_completeness <= 1:
            raise ConfigError("CLEARWATT_MIN_COMPLETENESS must be above 0 and at most 1")
        if self.price_min >= self.price_max:
            raise ConfigError("CLEARWATT_PRICE_MIN must be below CLEARWATT_PRICE_MAX")
        unknown = [name for name in self.sources if name not in KNOWN_SOURCES]
        if not self.sources or unknown:
            raise ConfigError(f"CLEARWATT_SOURCES must list some of {KNOWN_SOURCES}, got {self.sources}")
        if not self.data_account_url and not self.local_data_dir:
            raise ConfigError("Set DATA_ACCOUNT_URL (Azure) or CLEARWATT_LOCAL_DATA_DIR (local)")
