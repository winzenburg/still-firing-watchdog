"""Load and validate config.yaml.

Values written as ``${NAME}`` are read from the environment, so keys and
tokens never have to live in the file.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date, time
from pathlib import Path
from typing import Any

import yaml

_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ConfigError(ValueError):
    """Raised when config.yaml is missing something or has a bad value."""


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return _ENV_RE.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    return value


@dataclass
class IBKRConfig:
    host: str = "127.0.0.1"
    port: int = 7497
    client_id: int = 99
    market_data_type: int = 1  # 1 live, 2 frozen, 3 delayed, 4 delayed-frozen
    connect_timeout_seconds: float = 10.0


@dataclass
class AlpacaConfig:
    api_key: str = ""
    secret_key: str = ""
    paper: bool = True
    data_feed: str = "iex"  # iex (free) or sip (paid)


@dataclass
class EmailConfig:
    smtp_host: str
    smtp_port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    to_addrs: list[str] = field(default_factory=list)
    use_ssl: bool = False  # True for port 465; otherwise STARTTLS


@dataclass
class TelegramConfig:
    bot_token: str
    chat_id: str


@dataclass
class NtfyConfig:
    topic: str
    server: str = "https://ntfy.sh"
    token: str = ""


@dataclass
class WebhookConfig:
    url: str


@dataclass
class AlertsConfig:
    email: EmailConfig | None = None
    telegram: TelegramConfig | None = None
    ntfy: NtfyConfig | None = None
    webhooks: list[WebhookConfig] = field(default_factory=list)
    repeat_minutes: float = 30.0  # re-send an open problem this often; 0 = never
    send_recovery: bool = True

    def configured(self) -> list[str]:
        names = []
        if self.email:
            names.append("email")
        if self.telegram:
            names.append("telegram")
        if self.ntfy:
            names.append("ntfy")
        if self.webhooks:
            names.append("webhook")
        return names


@dataclass
class QuietWindow:
    start: time
    end: time  # may be earlier than start: the window wraps past midnight

    def contains(self, t: time) -> bool:
        if self.start <= self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end


@dataclass
class Config:
    broker: str
    symbols: list[str]
    ibkr: IBKRConfig = field(default_factory=IBKRConfig)
    alpaca: AlpacaConfig = field(default_factory=AlpacaConfig)
    alerts: AlertsConfig = field(default_factory=AlertsConfig)
    check_interval_seconds: float = 15.0
    staleness_seconds: float = 120.0
    staleness_overrides: dict[str, float] = field(default_factory=dict)
    order_stuck_seconds: float = 60.0
    market_order_unfilled_seconds: float | None = None
    connection_failures_before_alert: int = 3
    market_timezone: str = "America/New_York"
    market_open: time = time(9, 30)
    market_close: time = time(16, 0)
    market_holidays: list[date] = field(default_factory=list)
    quiet_windows: list[QuietWindow] = field(default_factory=list)
    instance_name: str = ""

    def staleness_for(self, symbol: str) -> float:
        return float(self.staleness_overrides.get(symbol, self.staleness_seconds))


def _parse_time(value: Any, name: str) -> time:
    if isinstance(value, time):
        return value
    if isinstance(value, int):  # YAML reads 09:30 as sexagesimal minutes
        return time(value // 60, value % 60)
    try:
        hh, mm = str(value).strip().split(":")
        return time(int(hh), int(mm))
    except Exception as exc:
        raise ConfigError(f"{name}: expected HH:MM, got {value!r}") from exc


def _parse_quiet(value: Any) -> QuietWindow:
    if not isinstance(value, str) or "-" not in value:
        raise ConfigError(f"quiet_windows: expected 'HH:MM-HH:MM', got {value!r}")
    start, end = value.split("-", 1)
    return QuietWindow(_parse_time(start, "quiet_windows"), _parse_time(end, "quiet_windows"))


def _positive(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{name}: expected a number, got {value!r}") from exc
    if number <= 0:
        raise ConfigError(f"{name}: must be greater than zero")
    return number


def _build(cls, raw: Any, name: str):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(f"{name}: expected a mapping")
    try:
        return cls(**raw)
    except TypeError as exc:
        raise ConfigError(f"{name}: {exc}") from exc


def parse_config(raw: dict[str, Any]) -> Config:
    if not isinstance(raw, dict):
        raise ConfigError("config must be a YAML mapping")
    raw = _expand_env(raw)

    broker = str(raw.get("broker", "")).lower().strip()
    if broker not in ("ibkr", "alpaca"):
        raise ConfigError("broker: must be 'ibkr' or 'alpaca'")

    symbols = raw.get("symbols") or []
    if not isinstance(symbols, list) or not all(isinstance(s, str) and s.strip() for s in symbols):
        raise ConfigError("symbols: expected a list of tickers, for example [SPY, QQQ]")
    symbols = [s.strip().upper() for s in symbols]

    ibkr = _build(IBKRConfig, raw.get("ibkr") or {}, "ibkr")
    alpaca_raw = dict(raw.get("alpaca") or {})
    alpaca_raw.setdefault("api_key", os.environ.get("ALPACA_API_KEY", ""))
    alpaca_raw.setdefault("secret_key", os.environ.get("ALPACA_SECRET_KEY", ""))
    alpaca = _build(AlpacaConfig, alpaca_raw, "alpaca")

    if broker == "alpaca":
        if not (alpaca.api_key and alpaca.secret_key):
            raise ConfigError(
                "alpaca: set ALPACA_API_KEY and ALPACA_SECRET_KEY in the environment "
                "(or alpaca.api_key / alpaca.secret_key in the config)"
            )
        if alpaca.data_feed not in ("iex", "sip", "delayed_sip"):
            raise ConfigError("alpaca.data_feed: must be iex, sip or delayed_sip")

    alerts_raw = raw.get("alerts") or {}
    if not isinstance(alerts_raw, dict):
        raise ConfigError("alerts: expected a mapping")
    email = _build(EmailConfig, alerts_raw.get("email"), "alerts.email")
    if email is not None:
        if isinstance(email.to_addrs, str):
            email.to_addrs = [email.to_addrs]
        if not email.smtp_host or not email.to_addrs:
            raise ConfigError("alerts.email: smtp_host and to_addrs are required")
        email.from_addr = email.from_addr or email.username
    telegram = _build(TelegramConfig, alerts_raw.get("telegram"), "alerts.telegram")
    if telegram is not None and not (telegram.bot_token and telegram.chat_id):
        raise ConfigError("alerts.telegram: bot_token and chat_id are required (check your environment variables)")
    ntfy = _build(NtfyConfig, alerts_raw.get("ntfy"), "alerts.ntfy")
    if ntfy is not None and not ntfy.topic:
        raise ConfigError("alerts.ntfy: topic is required")
    hooks_raw = alerts_raw.get("webhook") or alerts_raw.get("webhooks") or []
    if isinstance(hooks_raw, (str, dict)):
        hooks_raw = [hooks_raw]
    webhooks = []
    for i, hook in enumerate(hooks_raw):
        if isinstance(hook, str):
            hook = {"url": hook}
        built = _build(WebhookConfig, hook, f"alerts.webhook[{i}]")
        if not built.url.startswith(("http://", "https://")):
            raise ConfigError(f"alerts.webhook[{i}]: url must start with http:// or https://")
        webhooks.append(built)

    alerts = AlertsConfig(
        email=email,
        telegram=telegram,
        ntfy=ntfy,
        webhooks=webhooks,
        repeat_minutes=float(alerts_raw.get("repeat_minutes", 30)),
        send_recovery=bool(alerts_raw.get("send_recovery", True)),
    )

    overrides_raw = raw.get("staleness_overrides") or {}
    if not isinstance(overrides_raw, dict):
        raise ConfigError("staleness_overrides: expected a mapping of SYMBOL: seconds")
    overrides = {str(k).upper(): _positive(v, f"staleness_overrides.{k}") for k, v in overrides_raw.items()}

    unfilled = raw.get("market_order_unfilled_seconds")
    holidays = []
    for h in raw.get("market_holidays") or []:
        if isinstance(h, date):
            holidays.append(h)
        else:
            try:
                holidays.append(date.fromisoformat(str(h)))
            except ValueError as exc:
                raise ConfigError(f"market_holidays: expected YYYY-MM-DD, got {h!r}") from exc

    failures = int(raw.get("connection_failures_before_alert", 3))
    if failures < 1:
        raise ConfigError("connection_failures_before_alert: must be 1 or more")

    return Config(
        broker=broker,
        symbols=symbols,
        ibkr=ibkr,
        alpaca=alpaca,
        alerts=alerts,
        check_interval_seconds=_positive(raw.get("check_interval_seconds", 15), "check_interval_seconds"),
        staleness_seconds=_positive(raw.get("staleness_seconds", 120), "staleness_seconds"),
        staleness_overrides=overrides,
        order_stuck_seconds=_positive(raw.get("order_stuck_seconds", 60), "order_stuck_seconds"),
        market_order_unfilled_seconds=None if unfilled is None else _positive(unfilled, "market_order_unfilled_seconds"),
        connection_failures_before_alert=failures,
        market_timezone=str(raw.get("market_timezone", "America/New_York")),
        market_open=_parse_time(raw.get("market_open", "09:30"), "market_open"),
        market_close=_parse_time(raw.get("market_close", "16:00"), "market_close"),
        market_holidays=holidays,
        quiet_windows=[_parse_quiet(w) for w in raw.get("quiet_windows") or []],
        instance_name=str(raw.get("instance_name", "")),
    )


def load_config(path: str | Path) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"{path}: file not found (copy config.example.yaml to start)")
    with path.open() as fh:
        raw = yaml.safe_load(fh) or {}
    return parse_config(raw)
