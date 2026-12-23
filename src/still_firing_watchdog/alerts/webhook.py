from __future__ import annotations

import logging
from datetime import datetime, timezone

import requests

from ..config import WebhookConfig
from ..models import Alert
from . import format_title

log = logging.getLogger(__name__)


class WebhookChannel:
    """POSTs JSON. ``text`` suits Slack incoming webhooks, ``content`` suits Discord."""

    name = "webhook"

    def __init__(self, cfg: WebhookConfig, instance_name: str = "", session: requests.Session | None = None):
        self.cfg = cfg
        self.instance_name = instance_name
        self.session = session or requests.Session()

    def payload(self, alert: Alert) -> dict:
        title = format_title(alert, self.instance_name)
        line = f"{title}\n{alert.message}"
        return {
            "text": line,
            "content": line[:2000],
            "title": title,
            "message": alert.message,
            "severity": alert.severity.value,
            "resolved": alert.resolved,
            "key": alert.key,
            "instance": self.instance_name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def send(self, alert: Alert) -> bool:
        try:
            resp = self.session.post(self.cfg.url, json=self.payload(alert), timeout=10)
            if 200 <= resp.status_code < 300:
                return True
            log.warning("webhook alert HTTP %s", resp.status_code)
        except requests.RequestException as exc:
            log.warning("webhook alert failed: %s", type(exc).__name__)
        return False
