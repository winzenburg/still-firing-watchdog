# still-firing-watchdog

A read-only watchdog for trading bots on **Interactive Brokers** and **Alpaca**. It runs outside your strategy and alerts you when the data goes stale, the broker connection drops, or orders get rejected or stuck.

It never places, changes or cancels an order. [`tests/test_read_only.py`](tests/test_read_only.py) fails if anyone adds a call that could.

## Why

"Connected" isn't "working." A bot can keep its process up and its logs quiet while its feed has been dead for an hour. This watches from the outside, so a hung strategy can't silence it.

## What it checks

| Check | Fires when |
|---|---|
| **Data staleness** | No new tick for a symbol within the window you set (per symbol, regular session only) |
| **Connection and heartbeat** | The broker connection drops, or TWS / IB Gateway / Alpaca stops answering, for N checks in a row |
| **Rejected or stuck orders** | An order is rejected, or sits unacknowledged past a limit you set. Optionally, a market order sits unfilled |

Alerts go to email, Telegram, ntfy or any webhook (Slack, Discord). Each problem alerts once, repeats every 30 minutes while it lasts (configurable), and sends a "resolved" note when it clears.

## Quick start

Requires Python 3.11+ on Linux or macOS (Windows through WSL). Start on a paper account.

```bash
git clone https://github.com/winzenburg/still-firing-watchdog.git
cd still-firing-watchdog
pip install -e .
cp config.example.yaml config.yaml   # set broker, symbols and alerts
still-firing-watchdog --config config.yaml --check-config   # validate
still-firing-watchdog --config config.yaml --test-alert     # one test message to every channel
still-firing-watchdog --config config.yaml --once           # connect, run one check, print it
still-firing-watchdog --config config.yaml                  # run
```

Minimal `config.yaml`:

```yaml
broker: ibkr            # or: alpaca
ibkr:
  host: 127.0.0.1
  port: 7497            # paper TWS; IB Gateway paper is 4002
  client_id: 99         # pick an id your strategy doesn't use
symbols: [SPY, QQQ]
staleness_seconds: 120
order_stuck_seconds: 60
alerts:
  telegram:
    bot_token: ${TELEGRAM_BOT_TOKEN}
    chat_id: ${TELEGRAM_CHAT_ID}
```

Anything written as `${NAME}` is read from the environment, so tokens stay out of the file. [`config.example.yaml`](config.example.yaml) lists every option, including per-symbol staleness windows, market holidays, and quiet windows for a nightly broker reset.

For Alpaca, set `broker: alpaca` and put your keys in `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` environment variables. Use paper keys first.

## Broker notes

**Interactive Brokers** uses [`ib_async`](https://github.com/ib-api-reloaded/ib_async) and connects with `readonly=True`. It subscribes to market data for your symbols on its own client id and polls `reqAllOpenOrders` for every client's open orders. To get live status changes (such as rejections) for orders your bot places, set the watchdog's client id as the **Master API client ID** in TWS or IB Gateway under API settings. Without that, rejected orders from other clients may not be seen. If you have no live market data subscription, set `market_data_type: 3` for delayed data.

**Alpaca** uses [`alpaca-py`](https://github.com/alpacahq/alpaca-py). Market data is polled (latest trade and quote per symbol) rather than streamed, because Alpaca allows one data websocket per account and your bot is probably using it. Staleness therefore means "the feed has nothing new for this symbol," measured from Alpaca's own timestamps. On the free IEX feed, thinly traded symbols can go quiet for minutes, so give them a longer window under `staleness_overrides`.

## Read-only, and how you can check

Neither IBKR's API nor an Alpaca key can be limited to read-only for a single process, so this project enforces it in code:

- The broker adapters only wrap read calls (account, orders, market data).
- `tests/test_read_only.py` scans the package and fails if any order-sending, order-changing or position-closing method is referenced, or if anything could run another program.
- The adapter tests use fake brokers that raise on any call they don't expect.
- Run it yourself: `pytest tests/test_read_only.py`

## Running it for real

Run it as its own process, on the same machine as TWS or IB Gateway or anywhere that can reach Alpaca, under systemd, launchd, Docker or tmux. If the watchdog itself dies you get no alerts, so put it under a supervisor that restarts it, and consider an outside uptime check on the host.

## Limits

- US equities and ETFs. Futures and options positions are seen but not checked for roll.
- It tells you something is wrong. It doesn't fix it, pause your strategy or close anything.
- One broker connection per process. Run two processes to watch both brokers.
- Market holidays and early closes are yours to list in the config.
- Not tested on Windows outside WSL.
- The Interactive Brokers side passes its automated tests but hasn't been run against a real paper account yet. The Alpaca side has, including a dropped connection and recovery.
- Rejected and stuck order alerts have only been tested with simulated orders, on both brokers.

## Development

```bash
pip install -e '.[dev]'
pytest
python scripts/scan_secrets.py   # run before every push
```

## Contributing

Issues and pull requests are welcome, especially for other alert channels. Pull requests that add any order-sending call will be closed.

## License

MIT. See [LICENSE](LICENSE).

This software is provided as-is, with no warranty. It's monitoring code, not investment advice, and you're responsible for your own trading systems. Interactive Brokers and Alpaca are trademarks of their owners; this project isn't affiliated with or endorsed by either.

## Related

The watchdog catches when the plumbing breaks. The full Still Firing kit adds the checks for when the plumbing works and the strategy doesn't: a missed-signal check, position reconciliation against the broker, an entries-only halt gate, a daily loss breaker and a failure-mode runbook. It's coming from [labs.winzinvest.com](https://labs.winzinvest.com/?utm_source=github&utm_medium=readme).
