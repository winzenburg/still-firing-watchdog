"""Rejected and stuck orders, read from the broker's order list."""

from __future__ import annotations

from datetime import datetime, timezone

from ..config import Config
from ..market_hours import session_open
from ..models import Finding, OrderSnapshot, OrderState, Severity

STUCK_PREFIX = "stuck"
REJECTED_PREFIX = "rejected"


def _describe(o: OrderSnapshot) -> str:
    return f"{o.side} {o.symbol} {o.order_type} (order {o.order_id})".strip()


def check_stuck(cfg: Config, orders: list[OrderSnapshot], now: datetime | None = None) -> list[Finding]:
    """Ongoing condition: an order that sits unacknowledged, or a market order that sits unfilled.

    Only checked during the regular session. Orders placed while the market
    was closed are timed from the open, since brokers hold them until then.
    """
    now = now or datetime.now(timezone.utc)
    opened = session_open(cfg, now)
    if opened is None:
        return []
    findings = []
    for o in orders:
        if o.created_at is None:
            continue
        age = (now - max(o.created_at, opened)).total_seconds()
        if o.state is OrderState.UNACKNOWLEDGED and age > cfg.order_stuck_seconds:
            findings.append(
                Finding(
                    key=f"{STUCK_PREFIX}:{o.order_id}",
                    severity=Severity.WARNING,
                    title=f"Stuck order: {o.symbol}",
                    message=(
                        f"{_describe(o)} has been '{o.raw_status}' for {int(age)}s without "
                        f"the broker acknowledging it (limit {int(cfg.order_stuck_seconds)}s)."
                    ),
                )
            )
        elif (
            cfg.market_order_unfilled_seconds is not None
            and o.state is OrderState.WORKING
            and o.order_type.upper() in ("MKT", "MARKET")
            and age > cfg.market_order_unfilled_seconds
        ):
            findings.append(
                Finding(
                    key=f"{STUCK_PREFIX}:{o.order_id}",
                    severity=Severity.WARNING,
                    title=f"Market order not filling: {o.symbol}",
                    message=(
                        f"{_describe(o)} is acknowledged but still unfilled after {int(age)}s "
                        f"(limit {int(cfg.market_order_unfilled_seconds)}s)."
                    ),
                )
            )
    return findings


def check_rejected(orders: list[OrderSnapshot], since: datetime) -> list[Finding]:
    """One-off events: each rejected order is reported once."""
    findings = []
    for o in orders:
        if o.state is not OrderState.REJECTED:
            continue
        if o.created_at is not None and o.created_at < since:
            continue  # rejected before the watchdog started watching
        reason = f" Reason: {o.reason}" if o.reason else ""
        findings.append(
            Finding(
                key=f"{REJECTED_PREFIX}:{o.order_id}",
                severity=Severity.CRITICAL,
                title=f"Order rejected: {o.symbol}",
                message=f"The broker rejected {_describe(o)}.{reason}",
            )
        )
    return findings
