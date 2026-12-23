from datetime import date, time

import pytest

from still_firing_watchdog.config import ConfigError, load_config, parse_config


def test_example_config_loads(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    cfg = load_config("config.example.yaml")
    assert cfg.broker == "ibkr"
    assert cfg.symbols == ["SPY", "QQQ"]
    assert cfg.market_open == time(9, 30) and cfg.market_close == time(16, 0)
    assert cfg.alerts.telegram.chat_id == "42"


def test_env_expansion_and_missing_env(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(ConfigError, match="telegram"):
        parse_config({"broker": "ibkr", "symbols": ["SPY"], "alerts": {"telegram": {"bot_token": "${TELEGRAM_BOT_TOKEN}", "chat_id": "1"}}})


def test_bad_broker():
    with pytest.raises(ConfigError, match="broker"):
        parse_config({"broker": "robinhood", "symbols": ["SPY"]})


def test_alpaca_needs_keys(monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    with pytest.raises(ConfigError, match="ALPACA_API_KEY"):
        parse_config({"broker": "alpaca", "symbols": ["SPY"]})
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    cfg = parse_config({"broker": "alpaca", "symbols": ["spy"]})
    assert cfg.alpaca.api_key == "k" and cfg.symbols == ["SPY"]


def test_overrides_holidays_quiet_windows():
    cfg = parse_config(
        {
            "broker": "ibkr",
            "symbols": ["SPY", "IWM"],
            "staleness_overrides": {"iwm": 300},
            "market_holidays": ["2027-01-01"],
            "quiet_windows": ["23:40-00:20"],
            "alerts": {"webhook": ["https://example.com/hook"], "ntfy": {"topic": "t"}},
        }
    )
    assert cfg.staleness_for("IWM") == 300 and cfg.staleness_for("SPY") == 120
    assert cfg.market_holidays == [date(2027, 1, 1)]
    assert cfg.quiet_windows[0].contains(time(0, 5)) and not cfg.quiet_windows[0].contains(time(12, 0))
    assert cfg.alerts.configured() == ["ntfy", "webhook"]


def test_rejects_bad_webhook_url():
    with pytest.raises(ConfigError, match="webhook"):
        parse_config({"broker": "ibkr", "symbols": ["SPY"], "alerts": {"webhook": ["ftp://x"]}})
