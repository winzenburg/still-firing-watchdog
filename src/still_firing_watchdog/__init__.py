"""still-firing-watchdog: a read-only watchdog for trading bots.

It watches a broker connection from outside your strategy and alerts when
market data goes stale, the connection drops, or orders are rejected or stuck.
It never places, changes or cancels an order.
"""

__version__ = "0.1.0"
