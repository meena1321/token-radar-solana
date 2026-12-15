#!/usr/bin/env python3
"""Token Radar — Solana Edition: data collector.

Polls the CoinGecko API for newly created and trending Solana DEX pools and
stores snapshots in SQLite. The history this builds is the fuel for the radar
scoring engine (liquidity growth, volume ignition, buy pressure over time)
and for the proof table: which pools the radar flagged before they trended.

Data sources (CoinGecko API, verified live 2026-12-02):
  GET /api/v3/onchain/networks/solana/new_pools       (pages 1-2)
  GET /api/v3/onchain/networks/solana/trending_pools  (page 1)

Auth: the API key is never read by this script and never stored in a file.
Requests go through the Muse custom.coingecko connector, which places a
surrogate on the request and swaps in the real key only for the registered
CoinGecko hosts. Data by CoinGecko API.

Usage:
  collector.py                 one poll, then exit
  collector.py --loop          poll forever (default interval 600s)
  collector.py --loop --interval 300
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

BASE = "https://pro-api.coingecko.com/api/v3"
HOSTS = ["pro-api.coingecko.com", "api.coingecko.com"]
ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "radar.db"
LOG_PATH = ROOT / "data" / "collector.log"

SCHEMA = """
CREATE TABLE IF NOT EXISTS pools (
    pool_address   TEXT PRIMARY KEY,
    base_token     TEXT,
    quote_token    TEXT,
    dex            TEXT,
    name           TEXT,
    pool_created_at TEXT,
    first_seen_ts  INTEGER,
    last_seen_ts   INTEGER
);
CREATE TABLE IF NOT EXISTS snapshots (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           INTEGER NOT NULL,
    pool_address TEXT NOT NULL,
    source       TEXT NOT NULL,          -- 'new' or 'trending'
    price_usd    REAL,
    reserve_usd  REAL,
    fdv_usd      REAL,
    vol_h1       REAL,
    vol_h24      REAL,
    pc_h1        REAL,
    pc_h24       REAL,
    buys_h1      INTEGER,
    sells_h1     INTEGER,
    buyers_h1    INTEGER,
    sellers_h1   INTEGER,
    buys_h24     INTEGER,
    sells_h24    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_snap_pool_ts ON snapshots(pool_address, ts);
CREATE INDEX IF NOT EXISTS idx_snap_ts ON snapshots(ts);
"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg):
    line = f"{now_iso()} {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def fnum(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def inum(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def fetch(path):
    request = urllib.request.Request(BASE + path)
    add_surrogate_to_request(request, "custom.coingecko", allowed_hosts=HOSTS)
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def rel_id(item, kind):
    data = item.get("relationships", {}).get(kind, {}).get("data", {})
    rid = data.get("id") or ""
    return rid.split("_", 1)[1] if rid.startswith("solana_") else rid


def store(db, items, source, ts):
    pools_new = 0
    snaps = 0
    seen = set()
    for item in items:
        attrs = item.get("attributes", {})
        address = attrs.get("address")
        if not address or address in seen:
            continue
        seen.add(address)
        cur = db.execute(
            "INSERT INTO pools (pool_address, base_token, quote_token, dex, name,"
            " pool_created_at, first_seen_ts, last_seen_ts)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(pool_address) DO UPDATE SET last_seen_ts = excluded.last_seen_ts",
            (
                address,
                rel_id(item, "base_token"),
                rel_id(item, "quote_token"),
                rel_id(item, "dex"),
                attrs.get("name"),
                attrs.get("pool_created_at"),
                ts,
                ts,
            ),
        )
        pools_new += cur.rowcount if cur.rowcount else 0
        tx = attrs.get("transactions", {})
        vol = attrs.get("volume_usd", {})
        pc = attrs.get("price_change_percentage", {})
        h1 = tx.get("h1", {})
        h24 = tx.get("h24", {})
        db.execute(
            "INSERT INTO snapshots (ts, pool_address, source, price_usd, reserve_usd,"
            " fdv_usd, vol_h1, vol_h24, pc_h1, pc_h24, buys_h1, sells_h1, buyers_h1,"
            " sellers_h1, buys_h24, sells_h24)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                ts,
                address,
                source,
                fnum(attrs.get("base_token_price_usd")),
                fnum(attrs.get("reserve_in_usd")),
                fnum(attrs.get("fdv_usd")),
                fnum(vol.get("h1")),
                fnum(vol.get("h24")),
                fnum(pc.get("h1")),
                fnum(pc.get("h24")),
                inum(h1.get("buys")),
                inum(h1.get("sells")),
                inum(h1.get("buyers")),
                inum(h1.get("sellers")),
                inum(h24.get("buys")),
                inum(h24.get("sells")),
            ),
        )
        snaps += 1
    db.commit()
    return pools_new, snaps


def poll(db):
    ts = int(time.time())
    total_snaps = 0
    errors = []
    for source, path in [
        ("new", "/onchain/networks/solana/new_pools?page=1"),
        ("new", "/onchain/networks/solana/new_pools?page=2"),
        ("trending", "/onchain/networks/solana/trending_pools"),
    ]:
        try:
            payload = fetch(path)
            _, snaps = store(db, payload.get("data", []), source, ts)
            total_snaps += snaps
        except (urllib.error.URLError, RuntimeError, ValueError) as e:
            errors.append(f"{path}: {e}")
    pool_count = db.execute("SELECT COUNT(*) FROM pools").fetchone()[0]
    log(
        f"poll done: snapshots +{total_snaps}, pools tracked {pool_count}"
        + (f", ERRORS: {'; '.join(errors)}" if errors else "")
    )
    return not errors


def main():
    parser = argparse.ArgumentParser(description="Token Radar Solana collector")
    parser.add_argument("--loop", action="store_true", help="poll forever")
    parser.add_argument("--interval", type=int, default=600, help="seconds between polls")
    args = parser.parse_args()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    db.commit()

    if not args.loop:
        ok = poll(db)
        db.close()
        return 0 if ok else 1

    log(f"collector loop started, interval {args.interval}s")
    while True:
        try:
            poll(db)
        except Exception as e:  # never let one bad cycle kill the loop
            log(f"poll crashed: {e}")
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
