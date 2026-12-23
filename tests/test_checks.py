from datetime import timedelta

from conftest import et

from still_firing_watchdog.checks.connection import ConnectionCheck
from still_firing_watchdog.checks.orders import check_rejected, check_stuck
from still_firing_watchdog.checks.staleness import check_staleness
from still_firing_watchdog.market_hours import is_market_open
from still_firing_watchdog.models import HeartbeatResult, OrderSnapshot, OrderState

# Wednesday January 6, 2027
OPEN_NOON = et(2027, 1, 6, 12, 0)


def order(state, raw, created, order_type="LMT", oid="1"):
    return OrderSnapshot(oid, "SPY", "BUY", order_type, state, raw, created)


def test_market_hours(cfg):
    assert is_market_open(cfg, OPEN_NOON)
    assert not is_market_open(cfg, et(2027, 1, 6, 9, 29))
    assert not is_market_open(cfg, et(2027, 1, 6, 16, 0))
    assert not is_market_open(cfg, et(2027, 1, 9, 12, 0))  # Saturday


def test_stale_symbol_alerts_and_fresh_does_not(cfg):
    times = {"SPY": OPEN_NOON - timedelta(seconds=30), "QQQ": OPEN_NOON - timedelta(seconds=600)}
    findings = check_staleness(cfg, times, OPEN_NOON)
    assert [f.key for f in findings] == ["stale:QQQ"]
    assert "600s" in findings[0].message


def test_never_received_data_is_stale(cfg):
    findings = check_staleness(cfg, {"SPY": None, "QQQ": OPEN_NOON}, OPEN_NOON)
    assert [f.key for f in findings] == ["stale:SPY"]


def test_no_staleness_outside_hours_or_right_after_open(cfg):
    assert check_staleness(cfg, {"SPY": None, "QQQ": None}, et(2027, 1, 6, 20, 0)) == []
    assert check_staleness(cfg, {"SPY": None, "QQQ": None}, et(2027, 1, 6, 9, 31)) == []


def test_connection_needs_consecutive_failures(cfg):
    check = ConnectionCheck("Interactive Brokers", 3)
    down = HeartbeatResult(False, "API handshake timed out")
    assert check.evaluate(down) == []
    assert check.evaluate(down) == []
    third = check.evaluate(down)
    assert third and "3 checks in a row" in third[0].message
    assert check.evaluate(HeartbeatResult(True)) == []
    assert check.evaluate(down) == []  # counter reset


def test_stuck_unacknowledged(cfg):
    orders = [
        order(OrderState.UNACKNOWLEDGED, "PendingSubmit", OPEN_NOON - timedelta(seconds=90), oid="a"),
        order(OrderState.UNACKNOWLEDGED, "PendingSubmit", OPEN_NOON - timedelta(seconds=10), oid="b"),
        order(OrderState.WORKING, "Submitted", OPEN_NOON - timedelta(hours=2), oid="c"),
    ]
    assert [f.key for f in check_stuck(cfg, orders, OPEN_NOON)] == ["stuck:a"]


def test_overnight_order_timed_from_open(cfg):
    placed_overnight = order(OrderState.UNACKNOWLEDGED, "accepted", et(2027, 1, 6, 3, 0))
    assert check_stuck(cfg, [placed_overnight], et(2027, 1, 6, 9, 30, 30)) == []
    assert check_stuck(cfg, [placed_overnight], et(2027, 1, 6, 9, 32))
    assert check_stuck(cfg, [placed_overnight], et(2027, 1, 6, 20, 0)) == []


def test_market_order_unfilled_is_optional(cfg):
    mkt = order(OrderState.WORKING, "Submitted", OPEN_NOON - timedelta(seconds=45), order_type="MKT")
    assert check_stuck(cfg, [mkt], OPEN_NOON) == []
    cfg.market_order_unfilled_seconds = 30
    assert check_stuck(cfg, [mkt], OPEN_NOON)[0].title.startswith("Market order not filling")


def test_rejected_only_after_start(cfg):
    start = OPEN_NOON - timedelta(minutes=10)
    orders = [
        order(OrderState.REJECTED, "Inactive", OPEN_NOON - timedelta(minutes=1), oid="new"),
        order(OrderState.REJECTED, "Inactive", OPEN_NOON - timedelta(hours=3), oid="old"),
        order(OrderState.FILLED, "Filled", OPEN_NOON, oid="ok"),
    ]
    assert [f.key for f in check_rejected(orders, start)] == ["rejected:new"]
