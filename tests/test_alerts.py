import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from conftest import RecordingChannel

from still_firing_watchdog.alerts import AlertTracker, Dispatcher
from still_firing_watchdog.alerts.email import EmailChannel
from still_firing_watchdog.alerts.ntfy import NtfyChannel
from still_firing_watchdog.alerts.telegram import TelegramChannel
from still_firing_watchdog.alerts.webhook import WebhookChannel
from still_firing_watchdog.config import EmailConfig, NtfyConfig, TelegramConfig, WebhookConfig
from still_firing_watchdog.models import Alert, Finding, Severity


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def finding(key="stale:SPY"):
    return Finding(key, Severity.WARNING, "Stale data: SPY", "Last update was 300s ago.")


def test_tracker_alert_repeat_and_recover():
    ch, clock = RecordingChannel(), Clock()
    tracker = AlertTracker(Dispatcher([ch]), repeat_minutes=30, clock=clock)
    tracker.conditions("stale", [finding()])
    clock.t = 60
    tracker.conditions("stale", [finding()])  # still open, not repeated yet
    clock.t = 31 * 60
    tracker.conditions("stale", [finding()])  # repeat
    tracker.conditions("stale", [])  # recovered
    assert [a.resolved for a in ch.sent] == [False, False, True]
    assert ch.sent[1].message.endswith("(still open)")


def test_tracker_only_resolves_its_own_prefix():
    ch = RecordingChannel()
    tracker = AlertTracker(Dispatcher([ch]), clock=Clock())
    tracker.conditions("stale", [finding()])
    tracker.conditions("stuck", [])
    assert len(ch.sent) == 1


def test_events_send_once():
    ch = RecordingChannel()
    tracker = AlertTracker(Dispatcher([ch]), clock=Clock())
    f = Finding("rejected:9", Severity.CRITICAL, "Order rejected: SPY", "x")
    tracker.events([f])
    tracker.events([f])
    assert len(ch.sent) == 1


def test_failing_channel_does_not_stop_others():
    class Broken:
        name = "broken"

        def send(self, alert):
            raise RuntimeError("boom")

    good = RecordingChannel()
    results = Dispatcher([Broken(), good]).send(Alert("k", Severity.WARNING, "t", "m"))
    assert results == {"broken": False, "recording": True}


class FakeSession:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return type("R", (), {"status_code": self.status, "text": ""})()


def test_telegram_payload_escapes_html_and_silences_recoveries():
    s = FakeSession()
    ch = TelegramChannel(TelegramConfig("TOKEN", "42"), session=s)
    assert ch.send(Alert("k", Severity.CRITICAL, "Order <rejected>", "a & b"))
    url, kw = s.calls[0]
    assert url.endswith("/botTOKEN/sendMessage")
    assert "&lt;rejected&gt;" in kw["json"]["text"] and "a &amp; b" in kw["json"]["text"]
    assert kw["json"]["disable_notification"] is False
    assert ch.payload(Alert("k", Severity.INFO, "t", "m", resolved=True))["disable_notification"] is True


def test_ntfy_headers():
    s = FakeSession()
    ch = NtfyChannel(NtfyConfig(topic="mytopic", server="https://ntfy.example/", token="tk"), session=s)
    assert ch.send(Alert("k", Severity.CRITICAL, "Connection down", "m"))
    url, kw = s.calls[0]
    assert url == "https://ntfy.example/mytopic"
    assert kw["headers"]["Priority"] == "5" and kw["headers"]["Authorization"] == "Bearer tk"


def test_http_failure_returns_false():
    ch = NtfyChannel(NtfyConfig(topic="t"), session=FakeSession(status=500))
    assert ch.send(Alert("k", Severity.WARNING, "t", "m")) is False


def test_webhook_posts_json_to_a_real_local_server():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    import requests

    session = requests.Session()
    session.trust_env = False  # don't route the localhost call through a proxy
    ch = WebhookChannel(WebhookConfig(f"http://127.0.0.1:{server.server_port}/hook"), "paper-bot", session=session)
    assert ch.send(Alert("stale:SPY", Severity.WARNING, "Stale data: SPY", "300s"))
    thread.join(5)
    server.server_close()
    assert received[0]["severity"] == "warning" and received[0]["instance"] == "paper-bot"
    assert "Stale data: SPY" in received[0]["text"] and received[0]["content"] == received[0]["text"]


def test_email_message_build():
    ch = EmailChannel(EmailConfig(smtp_host="smtp.example.com", from_addr="a@example.com", to_addrs=["b@example.com"]))
    msg = ch.build(Alert("k", Severity.WARNING, "Stale data: SPY", "300s"))
    assert msg["Subject"] == "WARNING: Stale data: SPY" and msg["To"] == "b@example.com"
