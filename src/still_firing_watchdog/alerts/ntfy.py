from __future__ import annotations

import logging

import requests

from ..config import NtfyConfig
from ..models import Alert, Severity
from . import format_title

log = logging.getLogger(__name__)

_PRIORITY = {Severity.INFO: "2", Severity.WARNING: "4", Severity.CRITICAL: "5"}


class NtfyChannel:
    """Publishes to an ntfy topic (ntfy.sh or your own server)."""

    name = "ntfy"

    def __init__(self, cfg: NtfyConfig, instance_name: str = "", session: requests.Session | None = None):
        self.cfg = cfg
        self.instance_name = instance_name
        self.session = session or requests.Session()

    def request(self, alert: Alert) -> tuple[str, dict, bytes]:
        url = f"{self.cfg.server.rstrip('/')}/{self.cfg.topic}"
        headers = {
            # HTTP headers must be latin-1; drop anything else from the title.
            "Title": format_title(alert, self.instance_name).encode("latin-1", "replace").decode("latin-1"),
            "Priority": "2" if alert.resolved else _PRIORITY[alert.severity],
            "Tags": "white_check_mark" if alert.resolved else ("rotating_light" if alert.severity is Severity.CRITICAL else "warning"),
        }
        if self.cfg.token:
            headers["Authorization"] = f"Bearer {self.cfg.token}"
        return url, headers, alert.message.encode("utf-8")

    def send(self, alert: Alert) -> bool:
        url, headers, body = self.request(alert)
        try:
            resp = self.session.post(url, data=body, headers=headers, timeout=10)
            if 200 <= resp.status_code < 300:
                return True
            log.warning("ntfy alert HTTP %s", resp.status_code)
        except requests.RequestException as exc:
            log.warning("ntfy alert failed: %s", type(exc).__name__)
        return False
