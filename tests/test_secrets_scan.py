"""The repo must pass its own secrets scan, and the scan must catch real-looking secrets."""

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scan_secrets.py"
spec = importlib.util.spec_from_file_location("scan_secrets", SCRIPT)
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)


def test_repo_is_clean(capsys):
    assert scan.main() == 0, capsys.readouterr().out


def test_scanner_catches_samples():
    samples = {
        "telegram": "bot_token: 1234567890:" + "A" * 35,
        "ib account": "account = 'DU" + "1234567'",
        "ip": "host: 10.0.4." + "17",
        "email": "to: someone@" + "gmail.com",
        "alpaca": "key: PK" + "ABCDEFGHIJKLMNOPQR12",
        "path": "/Users/" + "someone/trading/",
    }
    for name, text in samples.items():
        assert scan.scan_text(text), f"missed {name}"


def test_placeholders_pass():
    assert not scan.scan_text("host: 127.0.0.1\nto_addrs: [you@example.com]\nbot_token: ${TELEGRAM_BOT_TOKEN}")
