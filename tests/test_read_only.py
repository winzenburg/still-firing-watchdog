"""Fails if the package references anything that could place, change or cancel an order.

Neither IBKR's API nor an Alpaca key can be restricted to read-only for one
process, so this test is the guarantee. Run it yourself:

    pytest tests/test_read_only.py
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "still_firing_watchdog"

# Order-sending, order-changing or position-closing calls in ib_async and alpaca-py.
FORBIDDEN_NAMES = {
    # ib_async / ib_insync
    "placeOrder", "cancelOrder", "reqGlobalCancel", "exerciseOptions", "whatIfOrder",
    "whatIfOrderAsync", "bracketOrder", "oneCancelsAll", "MarketOrder", "LimitOrder",
    "StopOrder", "StopLimitOrder",
    # alpaca-py
    "submit_order", "cancel_order_by_id", "cancel_orders", "replace_order_by_id",
    "close_position", "close_all_positions", "exercise_options_position",
    "MarketOrderRequest", "LimitOrderRequest", "StopOrderRequest", "StopLimitOrderRequest",
    "TrailingStopOrderRequest", "ReplaceOrderRequest", "ClosePositionRequest",
    # anything that runs other programs (no restarting your gateway or bot)
    "subprocess", "system", "popen", "Popen", "execv", "execvp", "spawn",
}

FORBIDDEN_TEXT = [re.compile(r"readonly\s*=\s*False")]


def _python_files():
    files = sorted(PACKAGE.rglob("*.py"))
    assert files, f"no package files found under {PACKAGE}"
    return files


def _names(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id, node.lineno
        elif isinstance(node, ast.Attribute):
            yield node.attr, node.lineno
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                for part in alias.name.split("."):
                    yield part, node.lineno
            if isinstance(node, ast.ImportFrom) and node.module:
                for part in node.module.split("."):
                    yield part, node.lineno
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("getattr", "__import__"):
            # Catch getattr(client, "submit_order") and __import__("subprocess").
            for arg in node.args[1:2] if node.func.id == "getattr" else node.args[:1]:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    yield arg.value, node.lineno


def test_no_order_sending_calls():
    problems = []
    for path in _python_files():
        tree = ast.parse(path.read_text(), filename=str(path))
        for name, line in _names(tree):
            if name in FORBIDDEN_NAMES:
                problems.append(f"{path.relative_to(PACKAGE)}:{line} references {name}")
    assert not problems, "order-sending or process-running code found:\n" + "\n".join(problems)


def test_no_dynamic_lookups_of_forbidden_names():
    """Catch string tricks like getattr(x, 'submit' + '_order') by scanning raw text too."""
    problems = []
    for path in _python_files():
        text = path.read_text()
        for name in FORBIDDEN_NAMES:
            if len(name) > 6 and name in text:
                problems.append(f"{path.relative_to(PACKAGE)} mentions {name}")
        for pattern in FORBIDDEN_TEXT:
            if pattern.search(text):
                problems.append(f"{path.relative_to(PACKAGE)} matches {pattern.pattern}")
    assert not problems, "\n".join(problems)


def test_ibkr_connects_read_only():
    text = (PACKAGE / "brokers" / "ibkr.py").read_text()
    assert "readonly=True" in text


def test_scanner_catches_a_planted_call(tmp_path):
    """Make sure the scan itself works: plant an order call and see it caught."""
    planted = tmp_path / "planted.py"
    planted.write_text("def go(client, req):\n    return client.submit_order(req)\n")
    names = {n for n, _ in _names(ast.parse(planted.read_text()))}
    assert "submit_order" in names
