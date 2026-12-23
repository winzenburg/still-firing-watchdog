from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from ..config import EmailConfig
from ..models import Alert
from . import format_title

log = logging.getLogger(__name__)


class EmailChannel:
    name = "email"

    def __init__(self, cfg: EmailConfig, instance_name: str = ""):
        self.cfg = cfg
        self.instance_name = instance_name

    def build(self, alert: Alert) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = format_title(alert, self.instance_name)
        msg["From"] = self.cfg.from_addr
        msg["To"] = ", ".join(self.cfg.to_addrs)
        msg.set_content(f"{alert.message}\n\nKey: {alert.key}\n")
        return msg

    def send(self, alert: Alert) -> bool:
        msg = self.build(alert)
        try:
            if self.cfg.use_ssl:
                server = smtplib.SMTP_SSL(self.cfg.smtp_host, self.cfg.smtp_port, timeout=10)
            else:
                server = smtplib.SMTP(self.cfg.smtp_host, self.cfg.smtp_port, timeout=10)
            with server:
                if not self.cfg.use_ssl:
                    server.starttls()
                if self.cfg.username:
                    server.login(self.cfg.username, self.cfg.password)
                server.send_message(msg)
            return True
        except Exception as exc:
            log.warning("email alert failed: %s", exc)
            return False
