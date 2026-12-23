from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from still_firing_watchdog.config import parse_config

ET = ZoneInfo("America/New_York")


def et(y, m, d, hh, mm, ss=0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=ET).astimezone(timezone.utc)


@pytest.fixture
def cfg():
    return parse_config(
        {
            "broker": "ibkr",
            "symbols": ["SPY", "QQQ"],
            "staleness_seconds": 120,
            "order_stuck_seconds": 60,
            "connection_failures_before_alert": 3,
        }
    )


class RecordingChannel:
    name = "recording"

    def __init__(self):
        self.sent = []

    def send(self, alert):
        self.sent.append(alert)
        return True
