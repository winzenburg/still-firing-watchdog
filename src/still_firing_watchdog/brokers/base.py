from __future__ import annotations

import socket
from abc import ABC, abstractmethod
from datetime import datetime

from ..models import HeartbeatResult, OrderSnapshot


class BrokerAdapter(ABC):
    """What the watchdog needs from a broker. Read calls only, by design."""

    name: str = "broker"

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    async def heartbeat(self) -> HeartbeatResult: ...

    async def refresh_market_data(self) -> None:
        """Pull fresh data if the adapter polls. Streaming adapters do nothing."""

    @abstractmethod
    def last_data_times(self) -> dict[str, datetime | None]: ...

    @abstractmethod
    async def orders(self, since: datetime) -> list[OrderSnapshot]: ...


def tcp_reachable(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def describe_error(exc: BaseException, limit: int = 160) -> str:
    """Short error text that never comes out empty (TimeoutError has no message)."""
    text = str(exc).strip()
    name = type(exc).__name__
    return (f"{name}: {text}" if text and name not in text else text or name)[:limit]
