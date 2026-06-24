"""
Ticker reference data and lightweight sentiment lexicon.

Extracting stock tickers from free text is mostly a disambiguation problem:
``$TSLA`` is unambiguous, but a bare ``A`` or ``IT`` is almost never a stock on
r/wallstreetbets.  We solve this with two lists:

* ``KNOWN_TICKERS`` -- a curated set of commonly traded symbols.  A bare
  upper-case token only counts as a ticker if it lives in this set (a ``$``
  prefix bypasses the check, see ``scraper.py``).
* ``BLOCKLIST``     -- all-caps words / WSB slang that look like tickers but
  are not (YOLO, CEO, DD, USA, ...).

The set is intentionally editable: drop more symbols into ``KNOWN_TICKERS`` (or
point ``WSB_TICKER_FILE`` at a newline-delimited file) to widen coverage.
"""

from __future__ import annotations

import os
from pathlib import Path

# --------------------------------------------------------------------------- #
# Known tickers.  Not exhaustive -- a curated set skewed toward the names that
# actually trend on r/wallstreetbets plus the major indices / ETFs.
# --------------------------------------------------------------------------- #
_KNOWN_TICKERS_RAW = """
SPY QQQ IWM DIA VOO VTI VXX UVXY SQQQ TQQQ SOXL SOXS SPXL SPXS TLT GLD SLV USO
AAPL MSFT NVDA AMZN GOOG GOOGL META TSLA NFLX AMD INTC MU QCOM AVGO TXN ARM
CRM ORCL ADBE NOW SNOW PLTR CRWD PANW ZS NET DDOG MDB SHOP SQ PYPL COIN HOOD
BABA NIO XPEV LI PDD JD BIDU TSM ASML
GME AMC BB BBBY KOSS EXPR NOK CLOV WISH SPCE TLRY SNDL HEXO ACB CGC
F GM RIVN LCID FSR NKLA RIDE GOEV WKHS
JPM BAC WFC C GS MS SCHW BLK V MA AXP COF
BRKB BRK DIS WMT TGT COST HD LOW NKE SBUX MCD KO PEP PG CL JNJ PFE MRNA BNTX
LLY UNH CVS ABBV MRK BMY GILD AMGN BIIB
XOM CVX COP OXY SLB HAL PSX VLO MPC DVN FANG
BA CAT DE HON GE MMM LMT RTX NOC GD UPS FDX
T VZ TMUS CMCSA CHTR
WBD PARA ROKU SPOT SNAP PINS RBLX U DKNG PENN CZR WYNN LVS MGM
UBER LYFT ABNB DASH
SOFI UPST AFRM LC
DELL HPQ HPE IBM CSCO ANET WDC STX
CCL RCL NCLH UAL AAL DAL LUV
MARA RIOT CLSK HUT BITF MSTR
SMCI VRT CEG VST GEV OKLO SMR NNE
ENPH FSLR RUN PLUG FCEL BLDP
CVNA CHWY ETSY W RH
ZM DOCU TWLO OKTA TEAM WDAY
ABT TMO DHR ISRG MDT SYK BSX
"""

# Index / ETF symbols and a handful of crypto-adjacent names worth tracking even
# when they collide with English words ("ALL", "CASH", etc. are deliberately
# *excluded* so we don't generate noise).
KNOWN_TICKERS: set[str] = {
    t.strip().upper()
    for t in _KNOWN_TICKERS_RAW.replace("\n", " ").split(" ")
    if t.strip() and t.strip() != "&"
}


# --------------------------------------------------------------------------- #
# Blocklist: tokens that match the ticker shape (1-5 caps) but are noise.
# --------------------------------------------------------------------------- #
BLOCKLIST: set[str] = {
    # Generic English / chat shorthand
    "A", "I", "AN", "AS", "AT", "BE", "BY", "DO", "GO", "HE", "IF", "IN", "IS",
    "IT", "ME", "MY", "NO", "OF", "OK", "ON", "OR", "SO", "TO", "UP", "US", "WE",
    "ALL", "AND", "ANY", "ARE", "BIG", "BUY", "CAN", "DAY", "DID", "EPS", "FAR",
    "FED", "FOR", "GET", "GOT", "HAS", "HOW", "ITM", "ITS", "LOW", "MAX", "MAY",
    "NEW", "NOT", "NOW", "ONE", "OTM", "OUT", "OWN", "PER", "PUT", "RED", "RUN",
    "SEE", "SET", "TAX", "THE", "TOO", "TOP", "TWO", "USD", "WAS", "WAY", "WHO",
    "WHY", "WIN", "YES", "YOU", "AVG", "EOD", "EOW", "ETF", "GDP", "IPO", "ROI",
    "TLDR", "TLDW", "WSB", "YOLO", "FOMO", "HODL", "FUD", "DCA", "ATH", "ATL",
    "CEO", "CFO", "CTO", "COO", "DD", "EV", "AI", "IV", "OG", "PE", "PM", "PR",
    "QE", "RH", "RIP", "SEC", "FDA", "IRS", "USA", "USD", "GMT", "EST", "PST",
    "LOL", "LMAO", "WTF", "IMO", "IMHO", "TIL", "AMA", "FYI", "ASAP", "EDIT",
    "OP", "MOD", "NSFW", "GG", "EZ", "FD", "FDS", "CALL", "CALLS", "PUTS",
    "MOON", "BEAR", "BULL", "LONG", "GAIN", "LOSS", "PUMP", "DUMP", "BAG",
    "HOLD", "SELL", "RISK", "PT", "EOY", "YTD", "MOM", "WOW", "OMG", "BRO",
    "GUH", "APE", "APES", "TENDIES", "STONK", "STONKS", "DIAMOND", "HANDS",
    "PAPER", "RETARD", "AUTIST", "SMOOTH", "BRAIN", "GANG", "TEAM", "LFG",
    "CPI", "PPI", "FOMC", "QQQ3", "VIX", "DXY", "SPX", "NDX", "DJIA",
}


def load_known_tickers() -> set[str]:
    """Return the known-ticker set, optionally extended from ``WSB_TICKER_FILE``.

    The env var may point at a newline- or whitespace-delimited file of symbols
    (e.g. an export of all NYSE/NASDAQ tickers) to dramatically widen coverage.
    """
    tickers = set(KNOWN_TICKERS)
    path = os.getenv("WSB_TICKER_FILE")
    if path and Path(path).is_file():
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
        for tok in text.replace(",", " ").split():
            tok = tok.strip().upper()
            if 1 <= len(tok) <= 5 and tok.isalpha():
                tickers.add(tok)
    # Anything explicitly blocked never counts, even if a ticker file re-adds it.
    return tickers - BLOCKLIST


# --------------------------------------------------------------------------- #
# Sentiment lexicon -- deliberately tiny and WSB-flavoured.  Each post mentioning
# a ticker contributes a bull/bear tilt based on these cues.  This is a vibe
# check, not financial analysis.
# --------------------------------------------------------------------------- #
BULLISH_WORDS: set[str] = {
    "moon", "mooning", "rocket", "calls", "call", "long", "buy", "buying",
    "bought", "bull", "bullish", "green", "gains", "gain", "tendies", "yolo",
    "squeeze", "breakout", "rip", "ripping", "pump", "lambo", "ath", "send",
    "sending", "up", "rally", "diamond", "hold", "hodl", "undervalued", "load",
    "loaded", "printing", "winner", "beat", "beats", "strong", "surge", "soar",
}
BEARISH_WORDS: set[str] = {
    "puts", "put", "short", "shorting", "sell", "selling", "sold", "bear",
    "bearish", "red", "crash", "crashing", "dump", "dumping", "drop", "tank",
    "tanking", "down", "loss", "losses", "bag", "bagholder", "overvalued",
    "drill", "drilling", "rug", "rugged", "bleed", "bleeding", "miss", "misses",
    "weak", "plunge", "collapse", "fall", "falling", "guh",
}

# Bullish / bearish emoji used as extra signal.
BULLISH_EMOJI = ["🚀", "🌙", "💎", "🙌", "🤑", "📈", "🐂", "🦍", "🟢"]
BEARISH_EMOJI = ["📉", "🩸", "🐻", "💀", "🔴", "🤡", "⚰️"]
