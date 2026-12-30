# AGENTS.md

Instructions for a coding agent helping a trader set up still-firing-watchdog. The watchdog is read-only. It alerts when market data goes stale, the broker connection drops, or orders are rejected or stuck. It never places, changes or cancels an order.

Checked against commit `e248e47` (December 23, 2026).

## Rules

1. Use a paper account only. Get the human to confirm it is paper before the first connection.
2. Never ask for, store, print, log or commit broker credentials or alert tokens. The human enters them, outside this chat.
3. Never add code that places, changes or cancels an order, closes a position, or runs another program.
4. Never delete, skip, weaken or mock around `tests/test_read_only.py`. If it fails, stop and fix the cause.
5. Don't change the trader's strategy code, TWS or IB Gateway settings, or any running process.
6. Give no investment advice. The watchdog is monitoring code.

## 1. Install

Work from the repository root. You need Python 3.11 or later on Linux or macOS (Windows through WSL).

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
pytest
pytest tests/test_read_only.py
```

Stop if any test fails, and report which one.

## 2. Confirm a paper account

Ask the human to confirm, in their own words, that the account is a paper account. Then check the config against that answer.

Interactive Brokers has no paper setting in the config. The port decides which account it reaches:

| Port | Account |
|---|---|
| 7497 | TWS paper |
| 4002 | IB Gateway paper |
| 7496 | TWS live |
| 4001 | IB Gateway live |

Alpaca uses `alpaca.paper`, which defaults to `true`.

Stop and ask the human if any of these is true:

- The IBKR port is 7496 or 4001, or any port not in the table.
- `alpaca.paper` is `false`.
- The human hasn't confirmed the account is paper, or the answer is unclear.

The watchdog doesn't check whether an account is paper. The human's confirmation is the only check.

## 3. Configure

```bash
cp config.example.yaml config.yaml
```

`.gitignore` excludes `config.yaml` and `.env`. Keep it that way.

Edit `config.yaml`:

- Set `broker` to `ibkr` or `alpaca`. One process watches one broker.
- Set `symbols` to the tickers the trader's bot trades, for example `[SPY, QQQ]`.
- For IBKR, set `ibkr.port` to the paper port from the table and `ibkr.client_id` to an id the strategy doesn't use (the example uses 99). If the account has no live market data subscription, set `ibkr.market_data_type: 3` for delayed data.
- For Alpaca, leave `alpaca.paper: true`.

Keep every secret as a `${NAME}` reference, as `config.example.yaml` shows. The names it uses:

- Alpaca: `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`. The loader reads both from the environment.
- Telegram: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- ntfy: `NTFY_TOPIC`, plus `NTFY_TOKEN` for a protected topic.
- Webhook: `SLACK_WEBHOOK_URL` or `DISCORD_WEBHOOK_URL`, or any webhook URL.
- Email: `SMTP_USERNAME` and `SMTP_PASSWORD`.

Ask the human to set these variables in their own shell. Don't ask them to paste a value into the chat. Don't open, print or search `.env`, and don't run `env`, `printenv` or `echo` on these variables. Don't write a key or token directly into `config.yaml`, even though the loader accepts `alpaca.api_key` and `alpaca.secret_key` there.

If a channel reports a missing value, name the variable and let the human fix it.

## 4. Validate and connect

```bash
still-firing-watchdog --config config.yaml --check-config
still-firing-watchdog --config config.yaml --once
```

`--check-config` prints the broker, symbols and configured alert channels. It doesn't connect to the broker.

`--once` connects, runs one check cycle and prints whether the broker is connected, the last data time for each symbol, and any alerts. It exits 0 when connected with no errors. Run it only after the paper confirmation in step 2. If it can't connect, check that TWS or IB Gateway is running and logged in to the paper account, or that the Alpaca variables are set, then try again.

## 5. Send one test alert

```bash
still-firing-watchdog --config config.yaml --test-alert
```

This sends one "Test alert" message to every configured channel and prints `sent` or `FAILED` for each. It doesn't connect to the broker. If no channel is configured, it exits with "no alert channels configured". Ask the human to confirm the message arrived on each channel.

## 6. Keep the read-only test

```bash
pytest tests/test_read_only.py
```

The file holds four tests:

- `test_no_order_sending_calls`
- `test_no_dynamic_lookups_of_forbidden_names`
- `test_ibkr_connects_read_only`
- `test_scanner_catches_a_planted_call`

Run it after every code change, and run the full `pytest` too. Don't remove names from its forbidden list, narrow what it scans, add skip or xfail markers, or replace it with a mock. If it fails, the change is the problem. Revert or fix the change, then run the test again.

Before any commit, also run:

```bash
python scripts/scan_secrets.py
```

It must print "secrets scan: clean".

## 7. Run

```bash
still-firing-watchdog --config config.yaml
```

Leave it running only if the human asks. Stop it with Ctrl+C.

## Report back

Tell the human:

- Which broker and paper port or `alpaca.paper` setting the config uses, and that the human confirmed paper.
- The result of `pytest` and `pytest tests/test_read_only.py`.
- The output of `--check-config`, `--once` and `--test-alert`, with no secret values.
- Anything you stopped on, and why.
