"""Alpaca, using alpaca-py's REST clients.

Market data is polled (latest trade and latest quote per symbol) instead of
streamed, because Alpaca allows one data websocket per account and your bot
is probably using it.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from ..config import AlpacaConfig
from ..models import HeartbeatResult, OrderSnapshot, OrderState
from .base import BrokerAdapter, describe_error

log = logging.getLogger(__name__)

_STATE = {
    "pending_new": OrderState.UNACKNOWLEDGED,
    "accepted": OrderState.UNACKNOWLEDGED,
    "pending_cancel": OrderState.UNACKNOWLEDGED,
    "pending_replace": OrderState.UNACKNOWLEDGED,
    "pending_review": OrderState.UNACKNOWLEDGED,
    "accepted_for_bidding": OrderState.UNACKNOWLEDGED,
    "new": OrderState.WORKING,
    "partially_filled": OrderState.WORKING,
    "held": OrderState.WORKING,
    "calculated": OrderState.WORKING,
    "filled": OrderState.FILLED,
    "canceled": OrderState.CANCELLED,
    "expired": OrderState.CANCELLED,
    "replaced": OrderState.CANCELLED,
    "done_for_day": OrderState.CANCELLED,
    "stopped": OrderState.OTHER,
    "rejected": OrderState.REJECTED,
    "suspended": OrderState.REJECTED,
}


def _value(x) -> str:
    return str(getattr(x, "value", x) or "")


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class AlpacaAdapter(BrokerAdapter):
    name = "Alpaca"

    def __init__(self, cfg: AlpacaConfig, symbols: list[str], trading=None, data=None):
        self.cfg = cfg
        self.symbols = symbols
        self.trading = trading
        self.data = data
        self.times: dict[str, datetime | None] = {s: None for s in symbols}

    async def connect(self) -> None:
        if self.trading is None:
            from alpaca.trading.client import TradingClient

            self.trading = TradingClient(self.cfg.api_key, self.cfg.secret_key, paper=self.cfg.paper)
        if self.data is None:
            from alpaca.data.historical import StockHistoricalDataClient

            self.data = StockHistoricalDataClient(self.cfg.api_key, self.cfg.secret_key)

    async def close(self) -> None:
        return None

    async def heartbeat(self) -> HeartbeatResult:
        try:
            account = await asyncio.to_thread(self.trading.get_account)
        except Exception as exc:
            return HeartbeatResult(False, f"account request failed: {describe_error(exc)}")
        status = _value(getattr(account, "status", "")).upper()
        if status and status != "ACTIVE":
            return HeartbeatResult(False, f"account status is {status}")
        if getattr(account, "trading_blocked", False):
            return HeartbeatResult(False, "Alpaca reports trading is blocked on this account")
        return HeartbeatResult(True)

    async def refresh_market_data(self) -> None:
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockLatestQuoteRequest, StockLatestTradeRequest

        feed = DataFeed(self.cfg.data_feed)
        trades = await asyncio.to_thread(
            self.data.get_stock_latest_trade, StockLatestTradeRequest(symbol_or_symbols=self.symbols, feed=feed)
        )
        quotes = await asyncio.to_thread(
            self.data.get_stock_latest_quote, StockLatestQuoteRequest(symbol_or_symbols=self.symbols, feed=feed)
        )
        for symbol in self.symbols:
            stamps = [
                _utc(getattr(item, "timestamp", None))
                for item in ((trades or {}).get(symbol), (quotes or {}).get(symbol))
                if item is not None
            ]
            stamps = [s for s in stamps if s is not None]
            if stamps:
                self.times[symbol] = max(stamps)

    def last_data_times(self) -> dict[str, datetime | None]:
        return dict(self.times)

    async def orders(self, since: datetime) -> list[OrderSnapshot]:
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        request = GetOrdersRequest(status=QueryOrderStatus.ALL, after=since, limit=500, nested=False)
        raw = await asyncio.to_thread(self.trading.get_orders, request)
        snaps = []
        for o in raw or []:
            status = _value(o.status).lower()
            snaps.append(
                OrderSnapshot(
                    order_id=str(o.id),
                    symbol=str(o.symbol or ""),
                    side=_value(o.side).upper(),
                    order_type=_value(getattr(o, "order_type", None) or getattr(o, "type", "")).upper(),
                    state=_STATE.get(status, OrderState.OTHER),
                    raw_status=status,
                    created_at=_utc(getattr(o, "created_at", None) or getattr(o, "submitted_at", None)),
                    reason="",
                )
            )
        return snaps
