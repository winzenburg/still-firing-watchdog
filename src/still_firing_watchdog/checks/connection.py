"""Connection and heartbeat: alert after N failures in a row, not on one blip."""

from __future__ import annotations

from ..models import Finding, HeartbeatResult, Severity


class ConnectionCheck:
    PREFIX = "connection"

    def __init__(self, broker_name: str, failures_before_alert: int = 3):
        self.broker_name = broker_name
        self.failures_before_alert = failures_before_alert
        self.consecutive_failures = 0
        self.last_detail = ""

    @property
    def key(self) -> str:
        return f"{self.PREFIX}:{self.broker_name}"

    def evaluate(self, result: HeartbeatResult) -> list[Finding]:
        if result.ok:
            self.consecutive_failures = 0
            self.last_detail = ""
            return []
        self.consecutive_failures += 1
        self.last_detail = result.detail
        if self.consecutive_failures < self.failures_before_alert:
            return []
        return [
            Finding(
                key=self.key,
                severity=Severity.CRITICAL,
                title=f"{self.broker_name} connection down",
                message=(
                    f"The watchdog has failed to reach {self.broker_name} on "
                    f"{self.consecutive_failures} check{'s' if self.consecutive_failures != 1 else ''} in a row. "
                    f"Last error: {result.detail or 'unknown'}"
                ),
            )
        ]

    @property
    def healthy(self) -> bool:
        return self.consecutive_failures == 0
