"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from . import __version__
from .alerts import Dispatcher, build_channels
from .config import ConfigError, load_config
from .models import Alert, Severity


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="still-firing-watchdog",
        description="Read-only watchdog for trading bots on Interactive Brokers and Alpaca.",
    )
    p.add_argument("--config", "-c", default="config.yaml", help="path to config.yaml (default: ./config.yaml)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check-config", action="store_true", help="validate the config and exit")
    mode.add_argument("--test-alert", action="store_true", help="send one test alert to every channel and exit")
    mode.add_argument("--once", action="store_true", help="connect, run one check cycle, print the result and exit")
    p.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


async def _once(cfg) -> int:
    from .runner import Watchdog

    dog = Watchdog(cfg)
    await dog.start()
    try:
        report = await dog.cycle()
    finally:
        await dog.adapter.close()
    print(f"broker: {dog.adapter.name}")
    print(f"connected: {'yes' if report.connected else 'no'}" + (" (quiet window)" if report.quiet else ""))
    for symbol, ts in dog.adapter.last_data_times().items():
        print(f"  {symbol}: last data {ts.isoformat() if ts else 'none yet'}")
    for alert in report.alerts:
        print(f"ALERT {alert.severity.value}: {alert.title}: {alert.message}")
    for err in report.errors:
        print(f"error: {err}")
    return 0 if report.connected and not report.errors else 1


def main(argv: list[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        sys.exit(2)

    if args.check_config:
        channels = cfg.alerts.configured() or ["none (alerts go to the log only)"]
        print(f"config OK: broker={cfg.broker}, symbols={', '.join(cfg.symbols) or 'none'}, alerts={', '.join(channels)}")
        return

    if args.test_alert:
        channels = build_channels(cfg.alerts, cfg.instance_name)
        if not channels:
            print("no alert channels configured", file=sys.stderr)
            sys.exit(2)
        results = Dispatcher(channels).send(
            Alert("test", Severity.INFO, "Test alert", "If you can read this, this channel works.")
        )
        for name, ok in results.items():
            print(f"{name}: {'sent' if ok else 'FAILED'}")
        sys.exit(0 if all(results.values()) else 1)

    if args.once:
        sys.exit(asyncio.run(_once(cfg)))

    from .runner import Watchdog

    if not cfg.alerts.configured():
        logging.warning("no alert channels configured; problems will only be logged")
    try:
        asyncio.run(Watchdog(cfg).run_forever())
    except KeyboardInterrupt:
        pass
