#!/usr/bin/env python3
"""Token Radar - Solana Edition: dashboard server.

Stdlib-only web server + JSON API. Serves scorer.py's own output from an
in-memory state store; never calls the CoinGecko API, never imports
collector.py, never reads any credential. Freshness: on startup the scorer
runs synchronously once (before the socket binds, so the stale on-disk
scores.json is never served); a daemon thread then polls
SELECT MAX(ts) FROM snapshots every 30s and re-runs the scorer whenever
the DB advances.
"""
import argparse
import json
import os
import sqlite3
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "radar.db"
SCORES_PATH = ROOT / "data" / "scores.json"
ALERTS_PATH = ROOT / "data" / "alerts.jsonl"
STATIC_DIR = ROOT / "static"

STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
}

# ---------------------------------------------------------------------------
# Read-only DB helpers
# ---------------------------------------------------------------------------

def db_connect():
    return sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10)


def db_max_ts():
    try:
        with db_connect() as db:
            row = db.execute("SELECT MAX(ts) FROM snapshots").fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except sqlite3.Error:
        return 0


def compute_early_detection():
    """Per pool: first 'new' sighting vs first 'trending' sighting."""
    total, caught, leads = 0, 0, []
    try:
        with db_connect() as db:
            rows = db.execute(
                "SELECT MIN(CASE WHEN source='new' THEN ts END),"
                " MIN(CASE WHEN source='trending' THEN ts END)"
                " FROM snapshots GROUP BY pool_address"
                " HAVING MIN(CASE WHEN source='trending' THEN ts END) IS NOT NULL"
            ).fetchall()
    except sqlite3.Error:
        rows = []
    for first_new, first_trending in rows:
        total += 1
        if first_new is not None and first_new < first_trending:
            caught += 1
            leads.append((first_trending - first_new) / 3600.0)
    median_lead = round(statistics.median(leads), 1) if leads else None
    return {"total_trending_pools": total,
            "caught_before_trending": caught,
            "median_lead_hours": median_lead}


# ---------------------------------------------------------------------------
# Alerts: merge scores.json alerts + alerts.jsonl, dedupe, normalize
# ---------------------------------------------------------------------------

def normalize_alert(a):
    return {
        "ts": a.get("detected_at"),
        "pool_address": a.get("pool_address"),
        "pool_name": a.get("name"),
        "code": a.get("type"),
        "pct_liquidity_lost": a.get("drop_pct"),
        "reserve_before_usd": a.get("reserve_before_usd"),
        "reserve_after_usd": a.get("reserve_after_usd"),
        "reason": a.get("reason"),
    }


def merge_alerts(scores_alerts):
    merged = {}
    raw = []
    if ALERTS_PATH.exists():
        for line in ALERTS_PATH.read_text().splitlines():
            try:
                raw.append(json.loads(line))
            except ValueError:
                continue
    raw.extend(scores_alerts or [])
    for a in raw:
        key = (a.get("pool_address"), a.get("type"), a.get("detected_at"))
        if key not in merged:
            merged[key] = normalize_alert(a)
    alerts = list(merged.values())
    alerts.sort(key=lambda a: a["ts"] or "", reverse=True)
    return alerts


# ---------------------------------------------------------------------------
# State store + scorer runner
# ---------------------------------------------------------------------------

class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.scores = {}
        self.alerts = []
        self.early_detection = {"total_trending_pools": 0,
                                "caught_before_trending": 0,
                                "median_lead_hours": None}
        self.last_db_max_ts = 0
        self.refreshing = False


STATE = State()
SCORER_LOCK = threading.Lock()


def run_scorer():
    """Run scorer.py once with a scrubbed env; never overlap runs."""
    if not SCORER_LOCK.acquire(blocking=False):
        return False
    try:
        with STATE.lock:
            STATE.refreshing = True
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
               "LANG": os.environ.get("LANG", "C.UTF-8")}
        try:
            result = subprocess.run(
                [sys.executable, "scorer.py"], cwd=str(ROOT), env=env,
                timeout=30, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"scorer failed: {result.stderr.strip()[:500]}",
                      file=sys.stderr, flush=True)
                return False
        except (subprocess.TimeoutExpired, OSError) as e:
            print(f"scorer run error: {e}", file=sys.stderr, flush=True)
            return False
        return True
    finally:
        with STATE.lock:
            STATE.refreshing = False
        SCORER_LOCK.release()


def reload_state():
    scores = {}
    if SCORES_PATH.exists():
        try:
            scores = json.loads(SCORES_PATH.read_text())
        except ValueError:
            scores = {}
    alerts = merge_alerts(scores.get("alerts"))
    early = compute_early_detection()
    max_ts = db_max_ts()
    with STATE.lock:
        STATE.scores = scores
        STATE.alerts = alerts
        STATE.early_detection = early
        STATE.last_db_max_ts = max_ts


def refresh_cycle():
    if run_scorer():
        reload_state()


def refresh_thread():
    while True:
        time.sleep(30)
        try:
            current = db_max_ts()
            with STATE.lock:
                known = STATE.last_db_max_ts
            if current > known:
                refresh_cycle()
        except Exception as e:  # daemon must survive any single failure
            print(f"refresh error: {e}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# HTTP handlers (route allowlist only; handlers serve from memory)
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "TokenRadar/1.0"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", file=sys.stderr)

    def _json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, name, content_type):
        path = STATIC_DIR / name
        try:
            body = path.read_bytes()
        except OSError:
            return self._json(404, {"error": "not found"})
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in STATIC_ROUTES:
            name, ctype = STATIC_ROUTES[path]
            return self._static(name, ctype)
        with STATE.lock:
            scores = STATE.scores
            alerts = list(STATE.alerts)
            early = dict(STATE.early_detection)
            last_ts = STATE.last_db_max_ts
            refreshing = STATE.refreshing
        base = {"credit": scores.get("credit", "Data by CoinGecko API"),
                "generated_at": scores.get("generated_at"),
                "data_through": scores.get("data_through")}
        if path == "/health":
            return self._json(200, {"status": "ok",
                                    "last_db_max_ts": last_ts,
                                    "refreshing": refreshing})
        if path == "/api/pools":
            pools = []
            for i, rec in enumerate(scores.get("top", []), 1):
                item = dict(rec)
                item["rank"] = i
                pools.append(item)
            return self._json(200, {**base,
                                    "universe": scores.get("universe", {}),
                                    "early_detection": early,
                                    "count": len(pools), "pools": pools})
        if path == "/api/risky":
            risky = scores.get("risky", [])
            return self._json(200, {**base, "count": len(risky),
                                    "pools": risky})
        if path == "/api/alerts":
            return self._json(200, {"credit": base["credit"],
                                    "generated_at": base["generated_at"],
                                    "count": len(alerts), "alerts": alerts})
        return self._json(404, {"error": "not found"})

    def _method_not_allowed(self):
        self._json(405, {"error": "method not allowed"})

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_HEAD = _method_not_allowed
    do_OPTIONS = _method_not_allowed


def main():
    parser = argparse.ArgumentParser(description="Token Radar dashboard server")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    # Freshness first: score synchronously BEFORE binding the socket, so
    # the first request never sees the stale on-disk scores.json.
    print("running scorer for initial fresh state...", flush=True)
    refresh_cycle()
    if not STATE.scores:
        reload_state()

    threading.Thread(target=refresh_thread, daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Token Radar dashboard on http://{args.host}:{args.port}",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
