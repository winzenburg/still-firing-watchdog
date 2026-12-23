"""Adapters against fake clients. A fake that raises on any order call
doubles as a runtime read-only check."""

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from still_firing_watchdog.brokers import alpaca as alpaca_mod
from still_firing_watchdog.brokers import ibkr as ibkr_mod
from still_firing_watchdog.brokers.alpaca import AlpacaAdapter
from still_firing_watchdog.brokers.ibkr import IBKRAdapter
from still_firing_watchdog.config import AlpacaConfig, IBKRConfig
from still_firing_watchdog.models import OrderState

NOW = datetime.now(timezone.utc)


class Tripwire:
    """Any attribute not defined on the fake raises, so an order call can't slip through."""

    def __getattr__(self, name):
        raise AssertionError(f"adapter called {name}, which the fake does not allow")


class FakeIB(Tripwire):
    def __init__(self, connected=True, accounts=("DU0000000",)):
        self.connected = connected
        self.accounts = list(accounts)
        self.connect_kwargs = None
        self.session_trades = []
        self.open_trades = []

    async def connectAsync(self, host, port, clientId, timeout, readonly):
        self.connect_kwargs = dict(host=host, port=port, clientId=clientId, readonly=readonly)
        self.connected = True

    def isConnected(self):
        return self.connected

    def disconnect(self):
        self.connected = False

    def managedAccounts(self):
        return self.accounts

    async def reqCurrentTimeAsync(self):
        return NOW

    def reqMarketDataType(self, kind):
        self.market_data_type = kind

    async def qualifyContractsAsync(self, *contracts):
        return [c if c.symbol != "BADSYM" else None for c in contracts]

    def reqMktData(self, contract, *args):
        return SimpleNamespace(contract=contract, time=NOW - timedelta(seconds=5))

    async def reqAllOpenOrdersAsync(self):
        return list(self.open_trades)

    def trades(self):
        return list(self.session_trades)


def ib_trade(perm, status, symbol="SPY", log_msg="", code=0):
    return SimpleNamespace(
        order=SimpleNamespace(permId=perm, clientId=7, orderId=perm, action="BUY", orderType="LMT"),
        contract=SimpleNamespace(symbol=symbol),
        orderStatus=SimpleNamespace(status=status),
        log=[SimpleNamespace(time=NOW - timedelta(seconds=120), status=status, message=log_msg, errorCode=code)],
    )


@pytest.fixture
def tcp_up(monkeypatch):
    monkeypatch.setattr(ibkr_mod, "tcp_reachable", lambda host, port, timeout=3.0: True)


def test_ibkr_connects_read_only_and_subscribes(tcp_up):
    ib = FakeIB(connected=False)
    adapter = IBKRAdapter(IBKRConfig(port=4002, client_id=99), ["SPY", "BADSYM"], ib=ib)
    asyncio.run(adapter.connect())
    assert ib.connect_kwargs["readonly"] is True and ib.connect_kwargs["clientId"] == 99
    times = adapter.last_data_times()
    assert times["SPY"] is not None and times["BADSYM"] is None


def test_ibkr_heartbeat_states(tcp_up, monkeypatch):
    adapter = IBKRAdapter(IBKRConfig(), ["SPY"], ib=FakeIB(accounts=()))
    beat = asyncio.run(adapter.heartbeat())
    assert not beat.ok and "no accounts" in beat.detail
    adapter = IBKRAdapter(IBKRConfig(), ["SPY"], ib=FakeIB())
    assert asyncio.run(adapter.heartbeat()).ok
    monkeypatch.setattr(ibkr_mod, "tcp_reachable", lambda host, port, timeout=3.0: False)
    beat = asyncio.run(adapter.heartbeat())
    assert not beat.ok and "no TCP" in beat.detail


def test_ibkr_orders_normalized_and_deduped(tcp_up):
    ib = FakeIB()
    ib.open_trades = [ib_trade(1, "PendingSubmit"), ib_trade(2, "Submitted")]
    ib.session_trades = [ib_trade(2, "Submitted"), ib_trade(3, "Inactive", log_msg="Order rejected - margin", code=201)]
    adapter = IBKRAdapter(IBKRConfig(), ["SPY"], ib=ib)
    snaps = {s.order_id: s for s in asyncio.run(adapter.orders(NOW))}
    assert set(snaps) == {"1", "2", "3"}
    assert snaps["1"].state is OrderState.UNACKNOWLEDGED
    assert snaps["2"].state is OrderState.WORKING
    assert snaps["3"].state is OrderState.REJECTED and "code 201" in snaps["3"].reason
    assert snaps["1"].created_at <= NOW - timedelta(seconds=119)


class FakeTrading(Tripwire):
    def __init__(self, status="ACTIVE", blocked=False, orders=(), fail=None):
        self.status, self.blocked, self._orders, self.fail = status, blocked, list(orders), fail
        self.order_requests = []

    def get_account(self):
        if self.fail:
            raise self.fail
        return SimpleNamespace(status=SimpleNamespace(value=self.status), trading_blocked=self.blocked)

    def get_orders(self, request):
        self.order_requests.append(request)
        return self._orders


class FakeData(Tripwire):
    def get_stock_latest_trade(self, request):
        return {"SPY": SimpleNamespace(timestamp=NOW - timedelta(seconds=40))}

    def get_stock_latest_quote(self, request):
        return {"SPY": SimpleNamespace(timestamp=NOW - timedelta(seconds=3))}


def alpaca_order(oid, status, otype="market"):
    return SimpleNamespace(
        id=oid, symbol="SPY", side=SimpleNamespace(value="buy"), order_type=SimpleNamespace(value=otype),
        status=SimpleNamespace(value=status), created_at=NOW - timedelta(seconds=90), submitted_at=None,
    )


def test_alpaca_heartbeat():
    assert asyncio.run(AlpacaAdapter(AlpacaConfig(), ["SPY"], FakeTrading(), FakeData()).heartbeat()).ok
    beat = asyncio.run(AlpacaAdapter(AlpacaConfig(), ["SPY"], FakeTrading(status="ACCOUNT_CLOSED"), FakeData()).heartbeat())
    assert not beat.ok and "ACCOUNT_CLOSED" in beat.detail
    beat = asyncio.run(AlpacaAdapter(AlpacaConfig(), ["SPY"], FakeTrading(fail=ConnectionError("down")), FakeData()).heartbeat())
    assert not beat.ok and "ConnectionError" in beat.detail


def test_alpaca_data_uses_newest_of_trade_and_quote():
    adapter = AlpacaAdapter(AlpacaConfig(), ["SPY", "QQQ"], FakeTrading(), FakeData())
    asyncio.run(adapter.refresh_market_data())
    times = adapter.last_data_times()
    assert (NOW - times["SPY"]).total_seconds() < 10
    assert times["QQQ"] is None


def test_alpaca_orders_normalized():
    trading = FakeTrading(orders=[alpaca_order("a", "pending_new"), alpaca_order("b", "rejected"), alpaca_order("c", "partially_filled", "limit")])
    adapter = AlpacaAdapter(AlpacaConfig(), ["SPY"], trading, FakeData())
    snaps = {s.order_id: s for s in asyncio.run(adapter.orders(NOW - timedelta(minutes=5)))}
    assert snaps["a"].state is OrderState.UNACKNOWLEDGED
    assert snaps["b"].state is OrderState.REJECTED
    assert snaps["c"].state is OrderState.WORKING and snaps["c"].order_type == "LIMIT"
    assert trading.order_requests[0].status.value == "all"


def test_alpaca_real_request_objects_build():
    """The real alpaca-py request classes accept what the adapter passes."""
    from alpaca.data.enums import DataFeed
    from alpaca.data.requests import StockLatestTradeRequest

    StockLatestTradeRequest(symbol_or_symbols=["SPY"], feed=DataFeed("iex"))
    assert alpaca_mod.OrderState is OrderState
