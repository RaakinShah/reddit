#!/usr/bin/env python3
"""
Realtime r/wallstreetbets top-tickers dashboard — terminal edition.

A no-dependency live view that redraws in place every ``--interval`` seconds.
Handy when you can't open a browser (SSH, headless, remote sessions).

    python3 terminal_dashboard.py
    python3 terminal_dashboard.py --interval 30 --top 10
    WSB_SOURCE=demo python3 terminal_dashboard.py

Set REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET (see .env.example) for live data.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import datetime

from scraper import Scraper

# ANSI helpers -------------------------------------------------------------- #
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
GREY = "\033[90m"
CLEAR = "\033[2J\033[H"      # clear screen + cursor home
HIDE_CURSOR = "\033[?25l"
SHOW_CURSOR = "\033[?25h"
BLOCKS = " ▏▎▍▌▋▊▉█"          # sub-cell bar resolution


def _bar(value: int, maximum: int, width: int) -> str:
    """Render a unicode bar of `width` cells representing value/maximum."""
    if maximum <= 0:
        return " " * width
    filled = width * value / maximum
    full = int(filled)
    rem = filled - full
    bar = "█" * full
    if full < width:
        bar += BLOCKS[int(rem * 8)]
        bar += " " * (width - full - 1)
    return bar[:width]


def _sentiment_color(label: str) -> str:
    return {"Bullish": GREEN, "Bearish": RED}.get(label, GREY)


def render(snap: dict, top_n: int) -> str:
    cols = max(72, shutil.get_terminal_size((100, 30)).columns)
    mode = snap.get("mode", "—")
    mode_color = {"LIVE": GREEN, "DEMO": YELLOW, "ERROR": RED}.get(mode, GREY)
    out = [CLEAR]

    title = f"{BOLD}📈 r/wallstreetbets — Top {top_n} Tickers{RESET}"
    badge = f"{mode_color}{BOLD}[{mode}]{RESET}"
    out.append(f"{title}   {badge}")
    updated = datetime.fromtimestamp(snap.get("updated", time.time())).strftime("%H:%M:%S")
    out.append(
        f"{DIM}{snap.get('source','')} · {snap.get('post_count',0)} posts scanned "
        f"· updated {updated}{RESET}"
    )
    out.append(GREY + "─" * cols + RESET)

    top = snap.get("top", [])
    if not top:
        out.append(f"{DIM}No tickers found yet…{RESET}")
        return "\n".join(out)

    max_mentions = max(t["mentions"] for t in top)
    # Layout columns: rank(3) sym(7) bar(flex) mentions(11) sentiment(20)
    bar_width = max(10, cols - 3 - 8 - 13 - 22)
    for i, t in enumerate(top, 1):
        rank_c = YELLOW if i <= 3 else GREY
        sym = f"{CYAN}{BOLD}${t['ticker']:<5}{RESET}"
        bar = f"{CYAN}{_bar(t['mentions'], max_mentions, bar_width)}{RESET}"
        sc = _sentiment_color(t["sentiment"])
        delta = t.get("delta", 0)
        if delta > 0:
            dtxt = f"{GREEN}▲{delta}{RESET}"
        elif delta < 0:
            dtxt = f"{RED}▼{abs(delta)}{RESET}"
        else:
            dtxt = f"{GREY}●{RESET}"
        mentions = f"{BOLD}{t['mentions']:>3}{RESET}{DIM}m{RESET} {dtxt}"
        senti = f"{sc}{t['sentiment']:<7}{RESET} {DIM}{t['bull_pct']:>3}%🐂{RESET}"
        ups = f"{DIM}{_human(t['upvotes']):>5}⬆{RESET}"
        out.append(f"{rank_c}{i:>2}{RESET} {sym} {bar} {mentions:<22} {senti} {ups}")

    out.append(GREY + "─" * cols + RESET)
    out.append(f"{DIM}Ranked by # of posts mentioning each ticker · Ctrl+C to quit{RESET}")
    return "\n".join(out)


def _human(n: int) -> str:
    return f"{n/1000:.1f}k" if n >= 1000 else str(n)


def main() -> None:
    ap = argparse.ArgumentParser(description="Realtime r/wallstreetbets terminal dashboard")
    ap.add_argument("--interval", type=int, default=60, help="seconds between scrapes")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--subreddit", default="wallstreetbets")
    ap.add_argument("--source", default=None, help="auto | oauth | json | demo")
    args = ap.parse_args()

    scraper = Scraper(subreddit=args.subreddit, top_n=args.top, source=args.source)
    prev_mentions: dict[str, int] = {}

    sys.stdout.write(HIDE_CURSOR)
    try:
        while True:
            snap = scraper.snapshot()
            for t in snap.get("top", []):
                prev = prev_mentions.get(t["ticker"])
                t["delta"] = (t["mentions"] - prev) if prev is not None else 0
            prev_mentions = {t["ticker"]: t["mentions"] for t in snap.get("top", [])}
            sys.stdout.write(render(snap, args.top) + "\n")
            sys.stdout.flush()
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write(SHOW_CURSOR + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
