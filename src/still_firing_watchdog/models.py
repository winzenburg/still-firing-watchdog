"""Plain data types shared by brokers, checks and alerts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class OrderState(str, Enum):
    """Broker order statuses, normalized across brokers."""

    UNACKNOWLEDGED = "unacknowledged"  # sent, not yet accepted by broker/exchange
    WORKING = "working"                # acknowledged and live
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    OTHER = "other"


@dataclass(frozen=True)
class HeartbeatResult:
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class OrderSnapshot:
    order_id: str
    symbol: str
    side: str
    order_type: str
    state: OrderState
    raw_status: str
    created_at: datetime | None  # timezone-aware UTC
    reason: str = ""


@dataclass(frozen=True)
class Finding:
    """One problem a check found. ``key`` identifies it across runs."""

    key: str
    severity: Severity
    title: str
    message: str


@dataclass
class Alert:
    key: str
    severity: Severity
    title: str
    message: str
    resolved: bool = False
    tags: list[str] = field(default_factory=list)
