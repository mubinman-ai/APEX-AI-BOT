# APEX AI TRADING BOT — Premium Gold Signal Provider Dashboard

A responsive black-and-gold signal-provider dashboard with signal cards, strategy confirmations, signal history, and mobile-first UI, strategy-based signals, a separate admin portal, and admin-approved access requests.

## What is included

- User access-request form with username, password, and Telegram ID.
- Admin approval, rejection, blocking, unblocking, deletion, and optional access expiry.
- Separate `/admin` page; no admin link is displayed on the public landing page.
- OTCharts symbol list and OHLC candle data.
- 15 strategies from the supplied `quotex_15_strategies.py`.
- Exact final threshold from the supplied strategy: BUY if at least 8 BUY confirmations and BUY > SELL; SELL if at least 8 SELL confirmations and SELL > BUY; otherwise WAIT.
- Pair selection from the live OTCharts catalogue; 1m, 5m, 15m, 30m, and 1h timeframe options.
- Signal detail panel, indicator snapshot, candlestick chart, and recent signal history.
- Telegram access link and supplied Telegram invite link.

## Important API facts

The supplied `quotex-api-main.zip` README says Quotex does not publish an official developer API. The included OTCharts service is independent, read-only market data. It does not access a Quotex trading account and cannot place trades. The `OTCHARTS_API_KEY` is an OTCharts key, not a Quotex key.

The CSV supplied with the strategy has 300 OHLC rows but no symbol or timeframe metadata. It is retained as a sample/backtest input only; live dashboard signals use candles fetched for the selected symbol and timeframe.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Set environment variables. Do not commit secrets or put API/admin passwords in frontend JavaScript.

Windows PowerShell:
```powershell
$env:OTCHARTS_API_KEY="otc_live_your_key"
$env:APEX_ADMIN_USERNAME="your_admin_name"
$env:APEX_ADMIN_PASSWORD="a_long_unique_password"
$env:APEX_SESSION_SECRET="a_random_secret_at_least_32_characters"
uvicorn app:app --host 127.0.0.1 --port 8000
```

macOS/Linux:
```bash
export OTCHARTS_API_KEY="otc_live_your_key"
export APEX_ADMIN_USERNAME="your_admin_name"
export APEX_ADMIN_PASSWORD="a_long_unique_password"
export APEX_SESSION_SECRET="a_random_secret_at_least_32_characters"
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open:
- User dashboard: http://127.0.0.1:8000
- Hidden admin page: http://127.0.0.1:8000/admin

The admin user is bootstrapped on first start from `APEX_ADMIN_USERNAME` and `APEX_ADMIN_PASSWORD`. If you change those environment variables after first initialization, the original admin user row remains; use the admin login endpoint configured in environment for new admin sessions.

## Deployment checklist

- Use HTTPS and set `APEX_COOKIE_SECURE=1`.
- Set strong unique admin password and random session secret.
- Use a persistent disk for `apex_users.sqlite3`.
- Add reverse-proxy rate limiting, backups, monitoring, and a privacy notice.
- Restrict the admin URL at the hosting/network layer if desired.
- Never publish the `.env` file or OTCharts key.

## Signal interpretation

BUY is displayed as CALL and SELL as PUT for the binary-options style dashboard. The strategy output is an indicator vote, not a probability of success. The uploaded strategy has simplified proxies for SAR and Ichimoku and uses RSI/EMA/ADX etc. Signals are not guaranteed; test on historical data and a demo account before relying on them. No trade execution is included.
