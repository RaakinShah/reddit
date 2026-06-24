"""
Scrape r/wallstreetbets and rank the most-mentioned stock tickers.

Data-source strategy (automatic fallback chain):

1. **OAuth API** -- if ``REDDIT_CLIENT_ID`` / ``REDDIT_CLIENT_SECRET`` are set,
   use Reddit's official OAuth API (``oauth.reddit.com``).  This is the reliable
   path and what you should use for real data.  Read-only "userless" access is
   enough; username/password are optional.
2. **Public JSON** -- otherwise hit ``reddit.com/r/.../hot.json``.  Works from
   residential IPs but Reddit returns ``403`` for datacenter / unauthenticated
   traffic, so treat it as best-effort.
3. **Demo data** -- if both fail, fall back to ``demo_data`` so the dashboard
   always renders.  The snapshot is clearly badged ``DEMO`` in that case.

Only the standard library is required.  ``praw``/``requests`` are *not* needed.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from demo_data import generate_demo_posts
from tickers import (
    BEARISH_EMOJI,
    BEARISH_WORDS,
    BULLISH_EMOJI,
    BULLISH_WORDS,
    load_known_tickers,
)


def _load_dotenv(path: str = ".env") -> None:
    """Load ``KEY=VALUE`` pairs from a local .env file (no dependency).

    Real environment variables always win (``setdefault``), so exporting a var
    overrides the file.  Lines starting with ``#`` and blank lines are ignored.
    """
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

DEFAULT_USER_AGENT = os.getenv(
    "REDDIT_USER_AGENT", "python:wsb-dashboard:v1.0 (realtime ticker dashboard)"
)

# --------------------------------------------------------------------------- #
# Ticker extraction
# --------------------------------------------------------------------------- #
# ``$TICKER`` (case-insensitive after the dollar sign) is always a candidate.
_DOLLAR_RE = re.compile(r"\$([A-Za-z]{1,5})(?![A-Za-z])")
# A bare ALL-CAPS token, not glued to other letters or a ``$`` we already saw.
_BARE_RE = re.compile(r"(?<![A-Za-z$])([A-Z]{1,5})(?![A-Za-z])")
_WORD_RE = re.compile(r"[a-z']+")


def extract_tickers(text: str, known: set[str]) -> set[str]:
    """Return the set of distinct tickers mentioned in ``text``.

    ``$``-prefixed symbols are always accepted; bare all-caps tokens count only
    if they appear in ``known`` (which already excludes the slang blocklist).
    """
    if not text:
        return set()
    found: set[str] = set()
    for m in _DOLLAR_RE.finditer(text):
        sym = m.group(1).upper()
        if 1 <= len(sym) <= 5:
            found.add(sym)
    for m in _BARE_RE.finditer(text):
        sym = m.group(1)
        if sym in known:
            found.add(sym)
    return found


def score_sentiment(text: str) -> tuple[int, int]:
    """Return ``(bullish_hits, bearish_hits)`` for a blob of text."""
    if not text:
        return 0, 0
    lowered = text.lower()
    words = _WORD_RE.findall(lowered)
    bull = sum(1 for w in words if w in BULLISH_WORDS)
    bear = sum(1 for w in words if w in BEARISH_WORDS)
    bull += sum(text.count(e) for e in BULLISH_EMOJI)
    bear += sum(text.count(e) for e in BEARISH_EMOJI)
    return bull, bear


def analyze(posts: list[dict], known: set[str], top_n: int = 10) -> list[dict]:
    """Aggregate posts into a ranked list of ticker stats (highest first)."""
    stats: dict[str, dict] = {}
    for post in posts:
        text = f"{post.get('title', '')} {post.get('selftext', '')}"
        tickers = extract_tickers(text, known)
        if not tickers:
            continue
        bull, bear = score_sentiment(text)
        for sym in tickers:
            s = stats.get(sym)
            if s is None:
                s = stats[sym] = {
                    "ticker": sym,
                    "mentions": 0,
                    "upvotes": 0,
                    "comments": 0,
                    "bull": 0,
                    "bear": 0,
                    "posts": [],
                }
            s["mentions"] += 1
            s["upvotes"] += int(post.get("score", 0) or 0)
            s["comments"] += int(post.get("num_comments", 0) or 0)
            s["bull"] += bull
            s["bear"] += bear
            s["posts"].append(
                {
                    "title": post.get("title", ""),
                    "permalink": post.get("permalink", ""),
                    "score": int(post.get("score", 0) or 0),
                }
            )

    ranked = sorted(
        stats.values(),
        key=lambda s: (s["mentions"], s["upvotes"]),
        reverse=True,
    )[:top_n]

    for s in ranked:
        total = s["bull"] + s["bear"]
        s["bull_pct"] = round(100 * s["bull"] / total) if total else 50
        if s["bull"] > s["bear"]:
            s["sentiment"] = "Bullish"
        elif s["bear"] > s["bull"]:
            s["sentiment"] = "Bearish"
        else:
            s["sentiment"] = "Neutral"
        # Keep only the three highest-scoring sample posts to send to the UI.
        s["posts"] = sorted(s["posts"], key=lambda p: p["score"], reverse=True)[:3]
    return ranked


# --------------------------------------------------------------------------- #
# HTTP helpers (stdlib only)
# --------------------------------------------------------------------------- #
class RedditError(RuntimeError):
    """Raised when a live Reddit fetch fails so the caller can fall back."""


def _http_get(url: str, headers: dict[str, str], timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post(url: str, data: dict, headers: dict, auth: tuple | None, timeout: int = 20) -> bytes:
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    if auth:
        import base64

        token = base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# --------------------------------------------------------------------------- #
# OAuth (official API) source
# --------------------------------------------------------------------------- #
class _OAuthClient:
    """Minimal Reddit OAuth client: fetches a token and reads listings."""

    TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
    API_BASE = "https://oauth.reddit.com"

    def __init__(self, client_id, client_secret, username=None, password=None, user_agent=DEFAULT_USER_AGENT):
        self.client_id = client_id
        self.client_secret = client_secret or ""
        self.username = username
        self.password = password
        self.user_agent = user_agent
        self._token = None
        self._token_expiry = 0.0

    def _ensure_token(self) -> str:
        if self._token and time.time() < self._token_expiry - 60:
            return self._token
        if self.username and self.password:
            data = {"grant_type": "password", "username": self.username, "password": self.password}
        elif self.client_secret:
            # Confidential client (web/script app): userless read-only token.
            data = {"grant_type": "client_credentials"}
        else:
            # Public/installed app: no secret, use the installed-client grant.
            data = {
                "grant_type": "https://oauth.reddit.com/grants/installed_client",
                "device_id": "DO_NOT_TRACK_THIS_DEVICE",
            }
        try:
            raw = _http_post(
                self.TOKEN_URL,
                data=data,
                headers={"User-Agent": self.user_agent},
                auth=(self.client_id, self.client_secret),
            )
            payload = json.loads(raw)
        except Exception as e:  # noqa: BLE001 - convert any failure to RedditError
            raise RedditError(f"OAuth token request failed: {e}") from e
        if "access_token" not in payload:
            raise RedditError(f"OAuth token response missing access_token: {payload}")
        self._token = payload["access_token"]
        self._token_expiry = time.time() + int(payload.get("expires_in", 3600))
        return self._token

    def fetch_listing(self, subreddit: str, listing: str, limit: int) -> list[dict]:
        token = self._ensure_token()
        url = f"{self.API_BASE}/r/{subreddit}/{listing}?limit={min(limit, 100)}&raw_json=1"
        try:
            raw = _http_get(url, headers={"User-Agent": self.user_agent, "Authorization": f"bearer {token}"})
            data = json.loads(raw)
        except Exception as e:  # noqa: BLE001
            raise RedditError(f"OAuth listing fetch failed: {e}") from e
        return _parse_children(data)


def _parse_children(data: dict) -> list[dict]:
    """Normalise a Reddit listing payload into our flat post dicts."""
    posts = []
    for child in data.get("data", {}).get("children", []):
        d = child.get("data", {})
        if child.get("kind") != "t3":  # t3 == link/post
            continue
        permalink = d.get("permalink", "")
        posts.append(
            {
                "id": d.get("id", ""),
                "title": d.get("title", ""),
                "selftext": d.get("selftext", "") or "",
                "score": d.get("score", 0),
                "num_comments": d.get("num_comments", 0),
                "permalink": f"https://www.reddit.com{permalink}" if permalink else d.get("url", ""),
                "created_utc": d.get("created_utc", 0),
                "author": d.get("author", ""),
            }
        )
    return posts


# --------------------------------------------------------------------------- #
# Public JSON source (best effort)
# --------------------------------------------------------------------------- #
def _fetch_listing_json(subreddit: str, listing: str, limit: int, user_agent: str) -> list[dict]:
    url = f"https://www.reddit.com/r/{subreddit}/{listing}.json?limit={min(limit, 100)}&raw_json=1"
    try:
        raw = _http_get(url, headers={"User-Agent": user_agent})
        data = json.loads(raw)
    except urllib.error.HTTPError as e:
        raise RedditError(f"Public JSON HTTP {e.code} for r/{subreddit}/{listing}") from e
    except Exception as e:  # noqa: BLE001
        raise RedditError(f"Public JSON fetch failed: {e}") from e
    return _parse_children(data)


# --------------------------------------------------------------------------- #
# Scraper: ties the sources together with a fallback chain
# --------------------------------------------------------------------------- #
class Scraper:
    def __init__(
        self,
        subreddit: str = "wallstreetbets",
        listings: tuple[str, ...] = ("hot", "new"),
        limit: int = 100,
        top_n: int = 10,
        source: str | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
    ):
        self.subreddit = subreddit
        self.listings = listings
        self.limit = limit
        self.top_n = top_n
        self.user_agent = user_agent
        # auto | oauth | json | demo
        self.source = (source or os.getenv("WSB_SOURCE", "auto")).lower()
        self.known = load_known_tickers()

        cid = os.getenv("REDDIT_CLIENT_ID")
        csecret = os.getenv("REDDIT_CLIENT_SECRET")
        self._oauth = (
            _OAuthClient(
                cid,
                csecret,
                username=os.getenv("REDDIT_USERNAME"),
                password=os.getenv("REDDIT_PASSWORD"),
                user_agent=user_agent,
            )
            if cid
            else None
        )

    # -- individual sources -------------------------------------------------- #
    def _collect(self, fetch_one) -> list[dict]:
        seen: set[str] = set()
        posts: list[dict] = []
        for listing in self.listings:
            for p in fetch_one(listing):
                pid = p.get("id") or p.get("permalink")
                if pid in seen:
                    continue
                seen.add(pid)
                posts.append(p)
        return posts

    def _fetch(self) -> tuple[list[dict], str, str]:
        """Return ``(posts, mode, note)`` honouring the configured source."""
        order = []
        if self.source == "auto":
            if self._oauth:
                order.append("oauth")
            order += ["json", "demo"]
        else:
            order = [self.source]

        last_err = ""
        for src in order:
            try:
                if src == "oauth":
                    if not self._oauth:
                        raise RedditError("No REDDIT_CLIENT_ID configured")
                    posts = self._collect(
                        lambda lst: self._oauth.fetch_listing(self.subreddit, lst, self.limit)
                    )
                    return posts, "LIVE", "Official Reddit OAuth API"
                if src == "json":
                    posts = self._collect(
                        lambda lst: _fetch_listing_json(self.subreddit, lst, self.limit, self.user_agent)
                    )
                    return posts, "LIVE", "Public reddit.com JSON"
                if src == "demo":
                    return generate_demo_posts(60), "DEMO", "Synthetic demo data (no live access)"
            except RedditError as e:
                last_err = str(e)
                continue
        # Only reached if a forced non-demo source failed.
        return generate_demo_posts(60), "DEMO", f"Fell back to demo data: {last_err}"

    # -- public API ---------------------------------------------------------- #
    def snapshot(self) -> dict:
        """Fetch, analyse, and return a full dashboard payload."""
        posts, mode, note = self._fetch()
        ranked = analyze(posts, self.known, self.top_n)
        return {
            "mode": mode,
            "source": note,
            "subreddit": self.subreddit,
            "updated": time.time(),
            "post_count": len(posts),
            "top": ranked,
        }


if __name__ == "__main__":
    # Quick CLI sanity check: print the current top tickers as JSON.
    snap = Scraper().snapshot()
    print(f"[{snap['mode']}] {snap['source']} -- scanned {snap['post_count']} posts")
    for i, t in enumerate(snap["top"], 1):
        print(
            f"{i:>2}. {t['ticker']:<6} {t['mentions']:>3} mentions  "
            f"{t['sentiment']:<8} ({t['bull_pct']}% bull)  {t['upvotes']:>6} upvotes"
        )
