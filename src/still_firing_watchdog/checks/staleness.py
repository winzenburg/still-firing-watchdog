"""Per-symbol data staleness, only while the regular session is open."""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import Config
from ..market_hours import is_market_open, seconds_since_open
from ..models import Finding, Severity

PREFIX = "stale"


def _age(now: datetime, last: datetime | None) -> float | None:
    if last is None:
        return None
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return (now - last).total_seconds()


def check_staleness(
    cfg: Config, last_times: dict[str, datetime | None], now: datetime | None = None
) -> list[Finding]:
    now = now or datetime.now(timezone.utc)
    if not is_market_open(cfg, now):
        return []
    since_open = seconds_since_open(cfg, now) or 0.0
    findings: list[Finding] = []
    for symbol in cfg.symbols:
        limit = cfg.staleness_for(symbol)
        if since_open < limit:
            continue  # give every symbol one full window after the open
        age = _age(now, last_times.get(symbol))
        if age is not None and age <= limit:
            continue
        if age is None:
            detail = "No market data has arrived for this symbol since the watchdog started."
        else:
            detail = f"Last update was {int(age)}s ago; the limit is {int(limit)}s."
        findings.append(
            Finding(
                key=f"{PREFIX}:{symbol}",
                severity=Severity.WARNING,
                title=f"Stale data: {symbol}",
                message=detail,
            )
        )
    return findings
