#!/usr/bin/env python3
"""
Realtime r/wallstreetbets top-tickers dashboard (stdlib web server).

A background thread re-scrapes Reddit every ``--interval`` seconds and caches the
result.  The browser polls the cached ``/api/top`` endpoint every few seconds and
re-renders, so the page feels live without hammering Reddit.

    python3 dashboard.py                 # http://127.0.0.1:8000
    python3 dashboard.py --port 9000 --interval 30 --top 10
    WSB_SOURCE=demo python3 dashboard.py # force demo data

Set REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET (see .env.example) for live data.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scraper import Scraper


class RefreshWorker(threading.Thread):
    """Periodically refresh the snapshot in the background, thread-safely."""

    def __init__(self, scraper: Scraper, interval: int):
        super().__init__(daemon=True)
        self.scraper = scraper
        self.interval = interval
        self._lock = threading.Lock()
        self._latest: dict = {}
        self._prev_mentions: dict[str, int] = {}
        self._stop = threading.Event()
        self.refresh()  # prime synchronously so the first request has data

    def refresh(self) -> None:
        try:
            snap = self.scraper.snapshot()
        except Exception as e:  # noqa: BLE001 - never let the worker die
            snap = {
                "mode": "ERROR",
                "source": f"refresh failed: {e}",
                "subreddit": self.scraper.subreddit,
                "updated": time.time(),
                "post_count": 0,
                "top": [],
            }
        # Attach a per-ticker mention delta versus the previous refresh so the
        # UI can show movement (▲/▼).  Unseen tickers get 0 (no phantom motion).
        for t in snap.get("top", []):
            prev = self._prev_mentions.get(t["ticker"])
            t["delta"] = (t["mentions"] - prev) if prev is not None else 0
        with self._lock:
            self._latest = snap
            self._prev_mentions = {t["ticker"]: t["mentions"] for t in snap.get("top", [])}

    @property
    def latest(self) -> dict:
        with self._lock:
            return dict(self._latest)

    def run(self) -> None:
        while not self._stop.wait(self.interval):
            self.refresh()

    def stop(self) -> None:
        self._stop.set()


class Handler(BaseHTTPRequestHandler):
    server_version = "WSBDashboard/1.0"

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        path = self.path.split("?", 1)[0]
        if path == "/" or path == "/index.html":
            self._send(200, INDEX_HTML.encode(), "text/html; charset=utf-8")
        elif path == "/api/top":
            body = json.dumps(self.server.worker.latest).encode()
            self._send(200, body, "application/json; charset=utf-8")
        elif path == "/healthz":
            self._send(200, b"ok", "text/plain; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain; charset=utf-8")

    def log_message(self, *args) -> None:  # silence default request logging
        pass


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, worker: RefreshWorker):
        super().__init__(addr, Handler)
        self.worker = worker


# --------------------------------------------------------------------------- #
# Front-end: a single self-contained HTML page that polls /api/top.
# --------------------------------------------------------------------------- #
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>r/wallstreetbets — Top Tickers</title>
<style>
  :root{
    --bg:#0b0e11; --panel:#151a21; --panel2:#1c232c; --line:#262f3a;
    --txt:#e6edf3; --muted:#8b98a5; --green:#2ecc71; --red:#ff5566;
    --accent:#f5c518; --bar:#2b6cb0;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--txt);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  header{display:flex;align-items:center;gap:16px;flex-wrap:wrap;
    padding:18px 24px;border-bottom:1px solid var(--line);background:var(--panel)}
  h1{font-size:19px;margin:0;font-weight:700;letter-spacing:.2px}
  h1 .sub{color:var(--accent)}
  .badge{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;
    text-transform:uppercase;letter-spacing:.6px}
  .badge.LIVE{background:rgba(46,204,113,.15);color:var(--green);border:1px solid var(--green)}
  .badge.DEMO{background:rgba(245,197,24,.13);color:var(--accent);border:1px solid var(--accent)}
  .badge.ERROR{background:rgba(255,85,102,.15);color:var(--red);border:1px solid var(--red)}
  .meta{margin-left:auto;display:flex;gap:18px;align-items:center;
    color:var(--muted);font-size:12.5px}
  .dot{width:8px;height:8px;border-radius:50%;background:var(--green);
    display:inline-block;margin-right:6px;animation:pulse 1.6s infinite}
  @keyframes pulse{0%{opacity:.35}50%{opacity:1}100%{opacity:.35}}
  main{max-width:980px;margin:0 auto;padding:22px 18px 60px}
  .source{color:var(--muted);font-size:12.5px;margin:2px 4px 18px}
  .row{display:grid;grid-template-columns:34px 96px 1fr 132px;gap:14px;
    align-items:center;padding:13px 16px;background:var(--panel);
    border:1px solid var(--line);border-radius:12px;margin-bottom:10px;
    transition:transform .12s ease, border-color .2s}
  .row:hover{transform:translateY(-1px);border-color:#34404e}
  .rank{font-size:18px;font-weight:800;color:var(--muted);text-align:center}
  .rank.top{color:var(--accent)}
  .sym{font-size:21px;font-weight:800;letter-spacing:.3px}
  .sym .delta{font-size:11px;font-weight:700;margin-left:6px;vertical-align:middle}
  .up{color:var(--green)} .down{color:var(--red)} .flat{color:var(--muted)}
  .barwrap{display:flex;flex-direction:column;gap:7px;min-width:0}
  .barline{height:14px;background:var(--panel2);border-radius:7px;overflow:hidden}
  .barfill{height:100%;background:linear-gradient(90deg,#3182ce,#63b3ed);
    border-radius:7px;transition:width .5s ease}
  .stats{display:flex;gap:14px;color:var(--muted);font-size:12px;flex-wrap:wrap}
  .stats b{color:var(--txt);font-weight:600}
  .senti{display:flex;flex-direction:column;gap:6px;align-items:flex-end}
  .pill{font-size:11.5px;font-weight:700;padding:3px 10px;border-radius:999px}
  .pill.Bullish{background:rgba(46,204,113,.15);color:var(--green)}
  .pill.Bearish{background:rgba(255,85,102,.15);color:var(--red)}
  .pill.Neutral{background:rgba(139,152,165,.15);color:var(--muted)}
  .sbar{width:120px;height:6px;border-radius:4px;background:var(--red);overflow:hidden}
  .sbar > div{height:100%;background:var(--green)}
  .posts{grid-column:1 / -1;margin-top:4px;padding-top:10px;
    border-top:1px dashed var(--line);display:none}
  .row.open .posts{display:block}
  .posts a{display:block;color:var(--muted);font-size:12.5px;text-decoration:none;
    padding:3px 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .posts a:hover{color:var(--txt)}
  .empty{color:var(--muted);text-align:center;padding:60px 0}
  footer{color:var(--muted);font-size:12px;text-align:center;padding:8px 0 30px}
  .hint{font-size:11px;color:var(--muted);margin-top:4px}
</style>
</head>
<body>
<header>
  <h1>📈 r/<span class="sub">wallstreetbets</span> — Top Tickers</h1>
  <span id="badge" class="badge DEMO">…</span>
  <div class="meta">
    <span><span class="dot"></span><span id="next">live</span></span>
    <span id="posts">— posts</span>
    <span id="updated">—</span>
  </div>
</header>
<main>
  <div class="source" id="source">connecting…</div>
  <div id="list"></div>
  <div class="hint">Tip: click a row to see top posts driving the mention count.</div>
</main>
<footer>Scrapes r/wallstreetbets · ranks by number of posts mentioning each ticker · sentiment is a keyword vibe-check, not advice.</footer>

<script>
const UI_POLL_MS = 4000;
const fmt = n => n>=1000 ? (n/1000).toFixed(n>=10000?0:1)+'k' : ''+n;
function ago(ts){
  const s = Math.max(0, Math.floor(Date.now()/1000 - ts));
  if(s<60) return s+'s ago';
  if(s<3600) return Math.floor(s/60)+'m ago';
  return Math.floor(s/3600)+'h ago';
}
function deltaHtml(d){
  if(!d) return '<span class="delta flat">●</span>';
  if(d>0) return '<span class="delta up">▲'+d+'</span>';
  return '<span class="delta down">▼'+Math.abs(d)+'</span>';
}
function render(data){
  const badge=document.getElementById('badge');
  badge.className='badge '+(data.mode||'DEMO');
  badge.textContent=data.mode||'—';
  document.getElementById('source').textContent=data.source||'';
  document.getElementById('posts').textContent=fmt(data.post_count||0)+' posts scanned';
  document.getElementById('updated').textContent='updated '+ago(data.updated||0);
  const list=document.getElementById('list');
  const top=data.top||[];
  if(!top.length){ list.innerHTML='<div class="empty">No tickers found yet…</div>'; return; }
  const max=Math.max(...top.map(t=>t.mentions))||1;
  list.innerHTML = top.map((t,i)=>{
    const w=Math.round(100*t.mentions/max);
    const posts=(t.posts||[]).map(p=>
      `<a href="${p.permalink}" target="_blank" rel="noopener">▸ [${fmt(p.score)}] ${escapeHtml(p.title)}</a>`).join('');
    return `<div class="row" onclick="this.classList.toggle('open')">
      <div class="rank ${i<3?'top':''}">${i+1}</div>
      <div class="sym">$${t.ticker}${deltaHtml(t.delta)}</div>
      <div class="barwrap">
        <div class="barline"><div class="barfill" style="width:${w}%"></div></div>
        <div class="stats">
          <span><b>${t.mentions}</b> mentions</span>
          <span><b>${fmt(t.upvotes)}</b> upvotes</span>
          <span><b>${fmt(t.comments)}</b> comments</span>
        </div>
      </div>
      <div class="senti">
        <span class="pill ${t.sentiment}">${t.sentiment}</span>
        <div class="sbar" title="${t.bull_pct}% bullish"><div style="width:${t.bull_pct}%"></div></div>
      </div>
      <div class="posts">${posts||'<span class="hint">no sample posts</span>'}</div>
    </div>`;
  }).join('');
}
function escapeHtml(s){return (s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function tick(){
  try{
    const r=await fetch('/api/top',{cache:'no-store'});
    render(await r.json());
  }catch(e){ document.getElementById('source').textContent='connection lost — retrying…'; }
}
tick(); setInterval(tick, UI_POLL_MS);
</script>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Realtime r/wallstreetbets top-tickers dashboard")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--interval", type=int, default=60, help="seconds between Reddit scrapes")
    ap.add_argument("--top", type=int, default=10, help="number of tickers to show")
    ap.add_argument("--subreddit", default="wallstreetbets")
    ap.add_argument("--source", default=None, help="auto | oauth | json | demo")
    ap.add_argument("--no-browser", action="store_true", help="don't auto-open a browser")
    args = ap.parse_args()

    scraper = Scraper(subreddit=args.subreddit, top_n=args.top, source=args.source)
    worker = RefreshWorker(scraper, args.interval)
    worker.start()

    snap = worker.latest
    server = DashboardServer((args.host, args.port), worker)
    url = f"http://{args.host}:{args.port}"
    print(f"  r/{args.subreddit} dashboard → {url}")
    print(f"  data source: [{snap.get('mode')}] {snap.get('source')}")
    print(f"  scraping every {args.interval}s · showing top {args.top} · Ctrl+C to stop")
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - headless is fine
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  shutting down…")
    finally:
        worker.stop()
        server.shutdown()


if __name__ == "__main__":
    main()
