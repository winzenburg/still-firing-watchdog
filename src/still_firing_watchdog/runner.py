"""The main loop: heartbeat, then data and orders, then alerts."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .alerts import AlertTracker, Dispatcher, build_channels
from .brokers import make_adapter
from .brokers.base import BrokerAdapter, describe_error
from .checks import orders as order_checks
from .checks import staleness
from .checks.connection import ConnectionCheck
from .config import Config
from .market_hours import in_quiet_window
from .models import Alert

log = logging.getLogger(__name__)

# Ignore rejections from before the watchdog started, with a little slack.
STARTUP_LOOKBACK = timedelta(minutes=5)


@dataclass
class CycleReport:
    connected: bool
    quiet: bool
    alerts: list[Alert]
    errors: list[str]


class Watchdog:
    def __init__(self, cfg: Config, adapter: BrokerAdapter | None = None, tracker: AlertTracker | None = None):
        self.cfg = cfg
        self.adapter = adapter or make_adapter(cfg)
        if tracker is None:
            dispatcher = Dispatcher(build_channels(cfg.alerts, cfg.instance_name))
            tracker = AlertTracker(dispatcher, cfg.alerts.repeat_minutes, cfg.alerts.send_recovery)
        self.tracker = tracker
        self.connection = ConnectionCheck(self.adapter.name, cfg.connection_failures_before_alert)
        self.started_at = datetime.now(timezone.utc)
        self.connected_once = False

    async def start(self) -> None:
        try:
            await self.adapter.connect()
            self.connected_once = True
        except Exception as exc:
            # Not fatal: the heartbeat keeps retrying and alerts after N failures.
            log.warning("initial connection failed: %s", describe_error(exc, 200))

    async def cycle(self, now: datetime | None = None) -> CycleReport:
        now = now or datetime.now(timezone.utc)
        quiet = in_quiet_window(self.cfg, now)
        sent: list[Alert] = []
        errors: list[str] = []

        if quiet:
            # Expected downtime (a nightly broker reset, say). Track nothing,
            # resolve nothing; whatever is still wrong afterwards alerts then.
            return CycleReport(self.connection.healthy, True, sent, errors)

        beat = await self.adapter.heartbeat()
        sent += self.tracker.conditions(ConnectionCheck.PREFIX, self.connection.evaluate(beat))
        if not beat.ok:
            # Data and order checks would only echo the outage.
            return CycleReport(False, False, sent, errors)
        self.connected_once = True

        try:
            await self.adapter.refresh_market_data()
            findings = staleness.check_staleness(self.cfg, self.adapter.last_data_times(), now)
            sent += self.tracker.conditions(staleness.PREFIX, findings)
        except Exception as exc:
            errors.append(f"market data: {str(exc)[:200]}")
            log.warning("market data check failed: %s", str(exc)[:200])

        try:
            snapshot = await self.adapter.orders(self.started_at - STARTUP_LOOKBACK)
            sent += self.tracker.conditions(order_checks.STUCK_PREFIX, order_checks.check_stuck(self.cfg, snapshot, now))
            sent += self.tracker.events(order_checks.check_rejected(snapshot, self.started_at - STARTUP_LOOKBACK))
        except Exception as exc:
            errors.append(f"orders: {str(exc)[:200]}")
            log.warning("order check failed: %s", str(exc)[:200])

        return CycleReport(True, False, sent, errors)

    async def run_forever(self) -> None:
        await self.start()
        try:
            while True:
                try:
                    await self.cycle()
                except Exception as exc:  # keep watching whatever happens
                    log.exception("check cycle failed: %s", exc)
                await asyncio.sleep(self.cfg.check_interval_seconds)
        finally:
            await self.adapter.close()
