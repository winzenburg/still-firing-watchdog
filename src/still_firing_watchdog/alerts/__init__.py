"""Alert channels and the tracker that decides when to send."""

from __future__ import annotations

import logging
import time
from typing import Callable, Protocol

from ..config import AlertsConfig
from ..models import Alert, Finding, Severity

log = logging.getLogger(__name__)


class Channel(Protocol):
    name: str

    def send(self, alert: Alert) -> bool: ...


def build_channels(cfg: AlertsConfig, instance_name: str = "") -> list[Channel]:
    from .email import EmailChannel
    from .ntfy import NtfyChannel
    from .telegram import TelegramChannel
    from .webhook import WebhookChannel

    channels: list[Channel] = []
    if cfg.email:
        channels.append(EmailChannel(cfg.email, instance_name))
    if cfg.telegram:
        channels.append(TelegramChannel(cfg.telegram, instance_name))
    if cfg.ntfy:
        channels.append(NtfyChannel(cfg.ntfy, instance_name))
    for hook in cfg.webhooks:
        channels.append(WebhookChannel(hook, instance_name))
    return channels


def format_title(alert: Alert, instance_name: str = "") -> str:
    prefix = "RESOLVED" if alert.resolved else alert.severity.value.upper()
    where = f" [{instance_name}]" if instance_name else ""
    return f"{prefix}{where}: {alert.title}"


class Dispatcher:
    """Sends one alert to every channel. A failing channel never stops the others."""

    def __init__(self, channels: list[Channel]):
        self.channels = channels

    def send(self, alert: Alert) -> dict[str, bool]:
        results = {}
        for ch in self.channels:
            try:
                results[ch.name] = bool(ch.send(alert))
            except Exception as exc:  # a channel must never crash the watchdog
                log.warning("alert channel %s raised: %s", ch.name, exc)
                results[ch.name] = False
        if self.channels and not any(results.values()):
            log.error("No alert channel delivered: %s", alert.title)
        log.log(
            logging.INFO if alert.resolved or alert.severity is Severity.INFO else logging.WARNING,
            "%s: %s",
            alert.title,
            alert.message,
        )
        return results


class AlertTracker:
    """Turns findings into alerts.

    Condition findings (stale data, stuck orders, connection down) alert when
    they appear, repeat every ``repeat_minutes`` while open, and send a
    recovery when a check that ran no longer reports them. Event findings
    (rejected orders) alert once per key.
    """

    def __init__(
        self,
        dispatcher: Dispatcher,
        repeat_minutes: float = 30.0,
        send_recovery: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.dispatcher = dispatcher
        self.repeat_seconds = max(0.0, repeat_minutes) * 60
        self.send_recovery = send_recovery
        self.clock = clock
        self.open: dict[str, tuple[Finding, float]] = {}  # key -> (finding, last sent)
        self.seen_events: set[str] = set()

    def conditions(self, prefix: str, findings: list[Finding]) -> list[Alert]:
        """Report the full current set of findings for one check (keys start with ``prefix:``)."""
        sent: list[Alert] = []
        now = self.clock()
        current = {f.key: f for f in findings}
        for key, finding in current.items():
            previous = self.open.get(key)
            if previous is None or (self.repeat_seconds and now - previous[1] >= self.repeat_seconds):
                alert = Alert(finding.key, finding.severity, finding.title, finding.message)
                if previous is not None:
                    alert.message += " (still open)"
                self.dispatcher.send(alert)
                sent.append(alert)
                self.open[key] = (finding, now)
            else:
                self.open[key] = (finding, previous[1])
        for key in [k for k in self.open if k.startswith(prefix + ":") and k not in current]:
            finding, _ = self.open.pop(key)
            if self.send_recovery:
                alert = Alert(key, Severity.INFO, finding.title, "Back to normal.", resolved=True)
                self.dispatcher.send(alert)
                sent.append(alert)
        return sent

    def events(self, findings: list[Finding]) -> list[Alert]:
        sent = []
        for f in findings:
            if f.key in self.seen_events:
                continue
            self.seen_events.add(f.key)
            alert = Alert(f.key, f.severity, f.title, f.message)
            self.dispatcher.send(alert)
            sent.append(alert)
        return sent
