"""Interactive Brokers through TWS or IB Gateway, using ib_async.

The connection is opened with ``readonly=True``. Use a client id your
strategy doesn't use. To see orders placed by *other* clients (your bot),
the watchdog calls ``reqAllOpenOrders``; for live status updates on those
orders, set this client id as the "Master API client ID" in TWS / Gateway
API settings.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from ..config import IBKRConfig
from ..models import HeartbeatResult, OrderSnapshot, OrderState
from .base import BrokerAdapter, describe_error, tcp_reachable

log = logging.getLogger(__name__)

_STATE = {
    "PendingSubmit": OrderState.UNACKNOWLEDGED,
    "ApiPending": OrderState.UNACKNOWLEDGED,
    "PendingCancel": OrderState.UNACKNOWLEDGED,
    "PreSubmitted": OrderState.WORKING,
    "Submitted": OrderState.WORKING,
    "Filled": OrderState.FILLED,
    "Cancelled": OrderState.CANCELLED,
    "ApiCancelled": OrderState.CANCELLED,
    "Inactive": OrderState.REJECTED,
}


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class IBKRAdapter(BrokerAdapter):
    name = "Interactive Brokers"

    def __init__(self, cfg: IBKRConfig, symbols: list[str], ib=None):
        self.cfg = cfg
        self.symbols = symbols
        if ib is None:
            from ib_async import IB

            ib = IB()
        self.ib = ib
        self.tickers: dict[str, object] = {}
        self.first_seen: dict[str, datetime] = {}

    async def connect(self) -> None:
        if not await asyncio.to_thread(tcp_reachable, self.cfg.host, self.cfg.port):
            raise ConnectionError(f"nothing is listening on {self.cfg.host}:{self.cfg.port}")
        await self.ib.connectAsync(
            self.cfg.host,
            self.cfg.port,
            clientId=self.cfg.client_id,
            timeout=self.cfg.connect_timeout_seconds,
            readonly=True,
        )
        self.ib.reqMarketDataType(self.cfg.market_data_type)
        await self._subscribe()

    async def _subscribe(self) -> None:
        from ib_async import Stock

        self.tickers = {}
        contracts = [Stock(s, "SMART", "USD") for s in self.symbols]
        qualified = await self.ib.qualifyContractsAsync(*contracts)
        for symbol, contract in zip(self.symbols, qualified):
            if not contract or isinstance(contract, list):
                log.warning("could not find a unique US stock contract for %s; it will show as stale", symbol)
                continue
            self.tickers[symbol] = self.ib.reqMktData(contract, "", False, False)

    async def close(self) -> None:
        try:
            if self.ib.isConnected():
                self.ib.disconnect()
        except Exception:
            pass

    async def heartbeat(self) -> HeartbeatResult:
        if not await asyncio.to_thread(tcp_reachable, self.cfg.host, self.cfg.port):
            return HeartbeatResult(False, f"no TCP connection to {self.cfg.host}:{self.cfg.port}")
        if not self.ib.isConnected():
            try:
                await self.connect()
            except Exception as exc:
                return HeartbeatResult(False, f"API reconnect failed: {describe_error(exc)}")
        # A gateway that is still logging in to IB's servers accepts the socket
        # but reports no managed accounts. Treat that as down.
        if not self.ib.managedAccounts():
            return HeartbeatResult(False, "connected, but the gateway reports no accounts (still logging in?)")
        try:
            await asyncio.wait_for(self.ib.reqCurrentTimeAsync(), timeout=self.cfg.connect_timeout_seconds)
        except asyncio.TimeoutError:
            return HeartbeatResult(False, "API did not answer a current-time request")
        except Exception as exc:
            return HeartbeatResult(False, f"API error: {describe_error(exc)}")
        return HeartbeatResult(True)

    def last_data_times(self) -> dict[str, datetime | None]:
        return {s: _utc(getattr(self.tickers.get(s), "time", None)) for s in self.symbols}

    def _snapshot(self, trade) -> OrderSnapshot:
        order = trade.order
        oid = str(order.permId or f"{order.clientId}-{order.orderId}")
        status = trade.orderStatus.status or ""
        now = datetime.now(timezone.utc)
        first = self.first_seen.setdefault(oid, now)
        log_times = [_utc(e.time) for e in (trade.log or []) if getattr(e, "time", None)]
        created = min([first, *log_times]) if log_times else first
        reason = ""
        for entry in reversed(trade.log or []):
            if entry.message:
                reason = f"{entry.message} (code {entry.errorCode})" if entry.errorCode else entry.message
                break
        return OrderSnapshot(
            order_id=oid,
            symbol=getattr(trade.contract, "symbol", "") or "",
            side=order.action or "",
            order_type=order.orderType or "",
            state=_STATE.get(status, OrderState.OTHER),
            raw_status=status,
            created_at=created,
            reason=reason,
        )

    async def orders(self, since: datetime) -> list[OrderSnapshot]:
        trades = list(await self.ib.reqAllOpenOrdersAsync())
        # Trades this session already knows about include ones that were
        # rejected or cancelled since the last poll.
        trades.extend(self.ib.trades())
        seen: dict[str, OrderSnapshot] = {}
        for trade in trades:
            snap = self._snapshot(trade)
            seen[snap.order_id] = snap
        return list(seen.values())
