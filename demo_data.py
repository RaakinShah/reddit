"""
Synthetic r/wallstreetbets posts for DEMO mode.

When live Reddit access is unavailable (no API credentials, or Reddit blocks the
request -- which it does for unauthenticated/datacenter traffic), the dashboard
falls back to this generator so it always has something to render.  Each call to
``generate_demo_posts`` jitters scores and reshuffles a little, so the dashboard
visibly "moves" between refreshes the way a live feed would.
"""

from __future__ import annotations

import hashlib
import random
import time

# (ticker, baseline popularity weight, lean)  -- lean biases the title templates
# toward bullish/bearish phrasing so sentiment looks plausible.
_UNIVERSE = [
    ("NVDA", 9, "bull"), ("TSLA", 8, "mixed"), ("SPY", 8, "mixed"),
    ("GME", 7, "bull"), ("PLTR", 6, "bull"), ("AMD", 6, "mixed"),
    ("AAPL", 5, "mixed"), ("AMZN", 4, "bull"), ("META", 4, "bull"),
    ("MSFT", 4, "mixed"), ("QQQ", 5, "mixed"), ("AMC", 4, "bull"),
    ("HOOD", 3, "bull"), ("COIN", 3, "mixed"), ("MSTR", 3, "bull"),
    ("SOFI", 3, "mixed"), ("INTC", 3, "bear"), ("MARA", 2, "mixed"),
    ("SMCI", 3, "mixed"), ("F", 2, "bear"), ("BABA", 2, "mixed"),
    ("NFLX", 2, "bull"), ("BA", 2, "bear"), ("RIVN", 2, "bear"),
    ("GOOGL", 3, "bull"), ("AVGO", 2, "bull"), ("ARM", 2, "mixed"),
    ("LCID", 2, "bear"), ("SNOW", 2, "mixed"), ("UVXY", 2, "bear"),
]

_BULL_TEMPLATES = [
    "{t} to the moon 🚀🚀 loading up on calls",
    "Why I'm all in on {t} — this is the squeeze 🚀",
    "{t} earnings play, buying calls before the rip",
    "{t} breakout confirmed, diamond hands 💎🙌",
    "YOLO update: {t} printing tendies 🤑",
    "{t} is massively undervalued, backing up the truck",
    "{t} 🚀 just bought more, see you on the moon",
    "DD: {t} has the best setup on the board this week 📈",
]
_BEAR_TEMPLATES = [
    "{t} puts are free money, this thing is going to drill 📉",
    "Why {t} crashes next week — loaded on puts 🐻",
    "{t} bagholders in shambles, short it 🩸",
    "{t} overvalued, I'm shorting the bounce",
    "RIP my {t} calls, switching to puts 💀",
    "{t} guh — this is a falling knife, stay away",
]
_MIXED_TEMPLATES = [
    "Thoughts on {t}? Holding through earnings",
    "{t} discussion thread — calls or puts?",
    "Anyone else watching {t} today? Big volume",
    "{t} chopping sideways, waiting for a direction",
    "Is {t} a buy here or a trap?",
    "{t} options flow looks unusual, what's the play",
]

_AUTHORS = [
    "DeepValueDan", "RocketRetard", "ThetaGang_Theo", "DiamondHandsDave",
    "WeekendCalls", "BagholderBob", "MoonMission", "PutsOnEverything",
    "AutistApe", "TendieHunter", "SqueezeSeeker", "GammaGremlin",
]


def _stable_rng(salt: int) -> random.Random:
    """Deterministic RNG seeded from a coarse time bucket.

    ``random.Random()`` is allowed here (we pass an explicit seed), and bucketing
    by ~8s keeps a snapshot stable within a refresh while still evolving."""
    bucket = int(time.time() // 8) + salt
    seed = int(hashlib.sha256(str(bucket).encode()).hexdigest(), 16) % (2**32)
    return random.Random(seed)


def generate_demo_posts(n: int = 60) -> list[dict]:
    """Return a freshly randomized batch of synthetic WSB posts."""
    rng = _stable_rng(0)
    weighted: list[str] = []
    for ticker, weight, _lean in _UNIVERSE:
        weighted.extend([ticker] * weight)

    leans = {t: lean for t, _w, lean in _UNIVERSE}
    posts: list[dict] = []
    now = time.time()
    for i in range(n):
        ticker = rng.choice(weighted)
        lean = leans[ticker]
        if lean == "bull":
            pool = _BULL_TEMPLATES if rng.random() < 0.8 else _MIXED_TEMPLATES
        elif lean == "bear":
            pool = _BEAR_TEMPLATES if rng.random() < 0.8 else _MIXED_TEMPLATES
        else:
            pool = rng.choice([_BULL_TEMPLATES, _BEAR_TEMPLATES, _MIXED_TEMPLATES])
        title = rng.choice(pool).format(t=ticker)
        # Occasionally mention a second ticker for realism.
        if rng.random() < 0.25:
            other = rng.choice(weighted)
            if other != ticker:
                title += f" (vs ${other})"
        posts.append(
            {
                "id": f"demo{i}",
                "title": title,
                "selftext": "",
                "score": rng.randint(1, 4200),
                "num_comments": rng.randint(0, 900),
                "permalink": f"https://www.reddit.com/r/wallstreetbets/comments/demo{i}",
                "created_utc": now - rng.randint(0, 6 * 3600),
                "author": rng.choice(_AUTHORS),
            }
        )
    return posts
