"""Build synthetic API answers shaped like the Energy-Charts /price response (no real data)."""

from __future__ import annotations

import math
from datetime import date

from clearwatt.ingest import day_window_utc

LICENCE = "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from Bundesnetzagentur | SMARD.de"


def make_payload(day: date, tz: str = "Europe/Berlin", minutes: int = 15, extra_next_midnight: bool = True):
    start, end = day_window_utc(day, tz)
    first, last = int(start.timestamp()), int(end.timestamp())
    stamps = list(range(first, last + (1 if extra_next_midnight else 0), minutes * 60))
    # A smooth daily shape: cheap at night, a morning and an evening peak.
    prices = [
        round(80 + 35 * math.sin((i * minutes / 60 - 9) / 24 * 2 * math.pi) + 15 * math.sin(i / 7), 2)
        for i in range(len(stamps))
    ]
    return {
        "_note": "synthetic test data in the pipeline's common source shape",
        "source": "synthetic",
        "license_info": LICENCE,
        "unix_seconds": stamps,
        "price": prices,
        "unit": "EUR / MWh",
        "deprecated": False,
    }
