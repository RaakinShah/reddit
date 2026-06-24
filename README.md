# 📈 r/wallstreetbets Realtime Ticker Dashboard

Scrapes [r/wallstreetbets](https://www.reddit.com/r/wallstreetbets/), finds the
**top 10 most-mentioned stock tickers**, and shows them on a live, auto-updating
dashboard — in your **browser** or right in your **terminal**.

For each ticker you get: number of posts mentioning it, total upvotes/comments,
a 🐂/🐻 **sentiment** read (keyword vibe-check), live **movement arrows**, and
the top posts driving the buzz.

> ⚠️ This is a fun data toy, **not financial advice**. Sentiment is a crude
> keyword heuristic. Do not YOLO your rent on it.

---

## Quick start (zero install, zero config)

Runs on the Python standard library alone — nothing to `pip install`.

```bash
# Web dashboard  →  http://127.0.0.1:8000
python3 dashboard.py

# ...or a live terminal view (great over SSH / no browser)
python3 terminal_dashboard.py

# ...or a one-shot print to stdout
python3 scraper.py
```

Reddit blocks unauthenticated/datacenter traffic, so out of the box you'll see a
**`DEMO`** badge with realistic synthetic data. Add API credentials (below) to
flip it to **`LIVE`**.

---

## Get live data (≈2 minutes)

1. Go to <https://www.reddit.com/prefs/apps> → **create another app...**
2. Choose type **script** (or **web app**), set redirect URI to
   `http://localhost:8080` (unused for read-only).
3. Copy the **client ID** (under the app name) and **secret**.
4. Create your env file and fill it in:

   ```bash
   cp .env.example .env
   # edit .env:  REDDIT_CLIENT_ID=...   REDDIT_CLIENT_SECRET=...
   ```

5. Run any of the commands above — the badge turns **`LIVE`** 🎉

Read-only "userless" access is enough; `REDDIT_USERNAME`/`REDDIT_PASSWORD` are
optional and only needed if you want full account-grant access.

---

## Interfaces

| Command | What you get |
|---|---|
| `python3 dashboard.py` | Web dashboard, auto-refreshing in the browser |
| `python3 terminal_dashboard.py` | Live in-terminal dashboard with colored bars |
| `python3 scraper.py` | One-shot top-10 printed to stdout (good for cron/pipes) |

### Common flags

```bash
python3 dashboard.py --port 9000 --interval 30 --top 10 --no-browser
python3 terminal_dashboard.py --interval 30 --top 15
```

| Flag | Default | Meaning |
|---|---|---|
| `--interval` | `60` | Seconds between Reddit scrapes (be polite to the API) |
| `--top` | `10` | How many tickers to show |
| `--subreddit` | `wallstreetbets` | Scrape a different subreddit (e.g. `stocks`, `options`) |
| `--source` | `auto` | `auto` \| `oauth` \| `json` \| `demo` |
| `--port` / `--host` | `8000` / `127.0.0.1` | Web server bind (dashboard only) |

The browser polls a cached endpoint every few seconds, while the server only
re-scrapes Reddit every `--interval` seconds — so it feels realtime without
hammering the API.

---

## How it works

```
 Reddit  ──►  scraper.py  ──►  rank top N  ──►  dashboard.py        (web)
 (OAuth /     • fetch hot+new   by # posts      terminal_dashboard.py (CLI)
  JSON /      • extract tickers  mentioning
  demo)       • score sentiment  each ticker
```

- **`scraper.py`** — fetches posts via a fallback chain (**official OAuth API →
  public JSON → demo data**), extracts tickers, scores sentiment, ranks the top N.
- **`tickers.py`** — curated known-ticker set + a slang blocklist so `YOLO`,
  `CEO`, `DD` etc. aren't mistaken for tickers. `$TSLA` is always accepted;
  a bare `TSLA` counts only if it's a known symbol.
- **`demo_data.py`** — synthetic WSB posts so the dashboard always renders.
- **`dashboard.py`** / **`terminal_dashboard.py`** — the two front-ends.

### Ticker detection
- `$AAPL` / `$aapl` → always counted.
- Bare `AAPL` → counted only if in the known-ticker set (and not slang).
- Want broader coverage? Point `WSB_TICKER_FILE` at a newline-delimited list of
  all exchange symbols and they'll be recognized too.

---

## Notes & caveats
- **Rate limits:** the default 60s scrape interval is well within Reddit's API
  limits. Lower it at your own risk.
- **Sentiment** is a tiny bull/bear keyword + emoji lexicon — a vibe, not NLP.
- **Comments aren't scanned** by default (titles + self-text only) to stay fast
  and within rate limits.
- Not affiliated with Reddit or r/wallstreetbets. Educational use only.
