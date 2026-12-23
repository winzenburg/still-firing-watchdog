"""Regular-session awareness. Staleness only matters while the market is open."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .config import Config


def _local(cfg: Config, now: datetime | None) -> datetime:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(ZoneInfo(cfg.market_timezone))


def is_market_open(cfg: Config, now: datetime | None = None) -> bool:
    local = _local(cfg, now)
    if local.weekday() >= 5 or local.date() in cfg.market_holidays:
        return False
    return cfg.market_open <= local.time() < cfg.market_close


def in_quiet_window(cfg: Config, now: datetime | None = None) -> bool:
    """Quiet windows are written in market_timezone, e.g. a nightly broker reset."""
    local = _local(cfg, now).time()
    return any(w.contains(local) for w in cfg.quiet_windows)


def session_open(cfg: Config, now: datetime | None = None) -> datetime | None:
    """Today's open as an aware datetime, or None when the market is closed."""
    if not is_market_open(cfg, now):
        return None
    local = _local(cfg, now)
    return local.replace(hour=cfg.market_open.hour, minute=cfg.market_open.minute, second=0, microsecond=0)


def seconds_since_open(cfg: Config, now: datetime | None = None) -> float | None:
    opened = session_open(cfg, now)
    if opened is None:
        return None
    return (_local(cfg, now) - opened).total_seconds()
