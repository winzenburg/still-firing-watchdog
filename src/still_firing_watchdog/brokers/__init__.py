"""Broker adapters. Each wraps read-only calls only: account, orders, market data."""

from __future__ import annotations

from ..config import Config
from .base import BrokerAdapter


def make_adapter(cfg: Config) -> BrokerAdapter:
    if cfg.broker == "ibkr":
        from .ibkr import IBKRAdapter

        return IBKRAdapter(cfg.ibkr, cfg.symbols)
    if cfg.broker == "alpaca":
        from .alpaca import AlpacaAdapter

        return AlpacaAdapter(cfg.alpaca, cfg.symbols)
    raise ValueError(f"unknown broker {cfg.broker!r}")
