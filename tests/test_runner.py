"""One full cycle through the runner with a fake broker and a recording channel."""

import asyncio
from datetime import timedelta

from conftest import RecordingChannel, et

from still_firing_watchdog.alerts import AlertTracker, Dispatcher
from still_firing_watchdog.brokers.base import BrokerAdapter
from still_firing_watchdog.models import HeartbeatResult, OrderSnapshot, OrderState
from still_firing_watchdog.runner import Watchdog

NOON = et(2027, 1, 6, 12, 0)


class FakeBroker(BrokerAdapter):
    name = "Fake broker"

    def __init__(self):
        self.up = True
        self.times = {"SPY": NOON - timedelta(seconds=5), "QQQ": NOON - timedelta(seconds=900)}
        self.order_list = []

    async def connect(self):
        pass

    async def close(self):
        pass

    async def heartbeat(self):
        return HeartbeatResult(self.up, "" if self.up else "socket closed")

    def last_data_times(self):
        return dict(self.times)

    async def orders(self, since):
        return list(self.order_list)


def make(cfg):
    ch = RecordingChannel()
    broker = FakeBroker()
    dog = Watchdog(cfg, adapter=broker, tracker=AlertTracker(Dispatcher([ch])))
    dog.started_at = NOON - timedelta(hours=1)
    return dog, broker, ch


def test_cycle_flags_stale_and_rejected(cfg):
    dog, broker, ch = make(cfg)
    broker.order_list = [OrderSnapshot("9", "SPY", "BUY", "LMT", OrderState.REJECTED, "Inactive", NOON - timedelta(minutes=2), "margin")]
    report = asyncio.run(dog.cycle(NOON))
    titles = sorted(a.title for a in report.alerts)
    assert titles == ["Order rejected: SPY", "Stale data: QQQ"]
    broker.times["QQQ"] = NOON
    asyncio.run(dog.cycle(NOON + timedelta(seconds=15)))
    assert ch.sent[-1].resolved and ch.sent[-1].title == "Stale data: QQQ"


def test_outage_alerts_after_threshold_and_skips_other_checks(cfg):
    dog, broker, ch = make(cfg)
    broker.up = False
    for i in range(3):
        report = asyncio.run(dog.cycle(NOON + timedelta(seconds=15 * i)))
    assert [a.title for a in ch.sent] == ["Fake broker connection down"]
    assert not report.connected
    broker.up = True
    asyncio.run(dog.cycle(NOON + timedelta(seconds=60)))
    assert ch.sent[1].resolved and ch.sent[1].title == "Fake broker connection down"


def test_quiet_window_checks_nothing(cfg):
    from still_firing_watchdog.config import QuietWindow
    from datetime import time

    cfg.quiet_windows = [QuietWindow(time(11, 55), time(12, 5))]
    dog, broker, ch = make(cfg)
    broker.up = False
    for i in range(5):
        report = asyncio.run(dog.cycle(NOON + timedelta(seconds=i)))
    assert report.quiet and ch.sent == []
