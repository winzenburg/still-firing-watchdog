from __future__ import annotations

import html
import logging

import requests

from ..config import TelegramConfig
from ..models import Alert, Severity
from . import format_title

log = logging.getLogger(__name__)


class TelegramChannel:
    """Bot API sendMessage. Uses ``requests``: some edges block urllib's TLS fingerprint."""

    name = "telegram"

    def __init__(self, cfg: TelegramConfig, instance_name: str = "", session: requests.Session | None = None):
        self.cfg = cfg
        self.instance_name = instance_name
        self.session = session or requests.Session()

    def payload(self, alert: Alert) -> dict:
        title = html.escape(format_title(alert, self.instance_name), quote=False)
        body = html.escape(alert.message, quote=False)
        return {
            "chat_id": self.cfg.chat_id,
            "text": f"<b>{title}</b>\n{body}",
            "parse_mode": "HTML",
            # Recoveries and info arrive silently; problems make the phone buzz.
            "disable_notification": alert.resolved or alert.severity is Severity.INFO,
        }

    def send(self, alert: Alert) -> bool:
        url = f"https://api.telegram.org/bot{self.cfg.bot_token}/sendMessage"
        try:
            resp = self.session.post(url, json=self.payload(alert), timeout=10)
            if 200 <= resp.status_code < 300:
                return True
            log.warning("telegram alert HTTP %s", resp.status_code)
        except requests.RequestException as exc:
            # Don't log the exception text: it can contain the URL with the bot token.
            log.warning("telegram alert failed: %s", type(exc).__name__)
        return False
