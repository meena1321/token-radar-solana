#!/usr/bin/env python3
"""Token Radar — Solana Edition: scoring engine.

Reads the collector's SQLite snapshot history (READ-ONLY) and scores every
pool on two axes:

  Signal Score (0-100) — how *early/hot* a pool is, built from leading
  signals only (plan Section 2):
    1. Freshness          — pool age; newer = earlier.
    2. Liquidity growth   — reserve change across our own snapshot history
                            (accumulation before the crowd notices).
    3. Volume ignition    — h1 volume / reserve; a quiet pool waking up.
    4. Buy pressure       — h1 buys share of txns, plus its acceleration
                            across snapshots.
    5. Momentum, leashed  — h1 price change helps up to a point, then the
                            score is CUT: parabolic = late, not early.

  Safety Score (0-100) + verdict OK / CAUTION / DANGER — rule-based flags,
  each with a plain-language reason line:
    * Honeypot pattern    — buys flowing, sells ~zero (can't exit).
    * Wash / bundle       — large volume, almost no unique traders.
    * Reserve drain       — reserve falling fast across snapshots.
    * Dust / illiquidity  — reserve below tradable minimums.
    * Fake reserve        — giant reserve but no real trading activity.
  DANGER pools are EXCLUDED from the ranked top list and shown separately.

  Rug-in-progress alerts — a pool whose reserve drops >=40% in a single
  poll interval, or >=60% within one hour, is recorded in the alerts feed
  (data/alerts.jsonl, append-only, de-duplicated) with pool, time and the
  liquidity lost. A >=60% drop across a longer observation gap is recorded
  too, labelled RESERVE_DRAIN_GAP (drain confirmed, timing coarse).

  Ranking gate — the ranked top list only admits pools with a real
  footprint (h1 volume >= $500 or >= 20 h1 trades). One-buy dust pools are
  scored in the full export but can never top the radar.

Every score ships with reason lines ("why was this flagged") — explainability
is the product's differentiator.

The engine never writes to radar.db and never calls the CoinGecko API.
Data by CoinGecko API (collected by collector.py).

Usage:
  scorer.py                      score everything, write exports, print summary
  scorer.py --top 10             headline list size in the summary
  scorer.py --live-window-min 60 pools seen within N minutes of the newest
                                 snapshot count as the live ranking universe
Outputs (in data/):
  scores.json   full export for the dashboard (top list, risky list, alerts,
                every scored pool)
  scores.csv    flat per-pool table
  alerts.jsonl  persistent rug-alert feed (append-only)
"""
import argparse
import csv
import json
import math
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "radar.db"
OUT_DIR = ROOT / "data"

# ---------------------------------------------------------------------------
# Thresholds (calibrated against the collected dataset, 2026-12-05:
# 13,180 snapshots / 8,339 pools; see RUN_REPORT.md for the distributions).
# ---------------------------------------------------------------------------
DUST_RESERVE_USD = 100.0        # below this a pool is effectively untradable
THIN_RESERVE_USD = 1_000.0
LOW_RESERVE_USD = 5_000.0
HONEYPOT_MIN_BUYS = 10          # buys with zero sells in h1
WASH_MIN_TXNS = 30
RUG_INTERVAL_DROP = 0.40        # >=40% reserve loss between two polls
RUG_HOUR_DROP = 0.60            # >=60% reserve loss inside one hour
RUG_MIN_RESERVE_USD = 500.0     # ignore dust-sized "rugs" (noise)
DANGER_SAFETY_BELOW = 40
CAUTION_SAFETY_BELOW = 70


def interp(x, points):
    """Piecewise-linear map of x through sorted [(x, y), ...] points."""
    if x is None:
        return None
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            if x1 == x0:
                return y1
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_created(value, fallback_ts):
    if value:
        try:
            return int(datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
                       .replace(tzinfo=timezone.utc).timestamp())
        except ValueError:
            pass
    return fallback_ts


# ---------------------------------------------------------------------------
# Signal components (each returns 0-100 or None when data is unavailable)
# ---------------------------------------------------------------------------

def c_freshness(age_hours):
    # Half-life ~4h: 1h old -> 84, 4h -> 50, 12h -> 12, 24h -> 2.
    return 100.0 * (0.5 ** (max(age_hours, 0.0) / 4.0))


def c_liquidity_growth(series):
    """series: [(ts, reserve)] non-null, ts-sorted, de-duplicated."""
    if len(series) < 2 or series[-1][0] - series[0][0] < 300:
        return None
    first, last = series[0][1], series[-1][1]
    if first <= 0:
        return None
    growth_pct = (last - first) / first * 100.0
    return interp(growth_pct, [(-80, 0), (-50, 8), (-20, 25), (0, 40),
                               (25, 58), (50, 70), (100, 85), (200, 95),
                               (400, 100)])


def c_volume_ignition(latest):
    reserve, vol = latest["reserve_usd"], latest["vol_h1"]
    if reserve is None or reserve <= 0 or vol is None:
        return None
    ratio = vol / reserve
    return interp(ratio, [(0.0, 2), (0.01, 8), (0.05, 35), (0.2, 60),
                          (0.5, 80), (1.0, 95), (2.0, 100)])


def buy_share(snap):
    """Buy share of h1 txns, Bayesian-smoothed toward 0.5 (prior weight 10):
    1 buy / 0 sells is noise, not pressure — it scores ~0.55, not 1.0."""
    buys, sells = snap["buys_h1"] or 0, snap["sells_h1"] or 0
    if buys + sells == 0:
        return None
    return (buys + 5.0) / (buys + sells + 10.0)


def c_buy_pressure(snaps):
    latest = snaps[-1]
    share = buy_share(latest)
    if share is None:
        return None
    score = interp(share, [(0.0, 2), (0.2, 10), (0.35, 30), (0.5, 50),
                           (0.65, 70), (0.8, 90), (0.9, 100), (1.0, 100)])
    # Acceleration: is buy share higher now than at the reference snapshot
    # (~1h ago, else the earliest one at least 30 min back)?
    ref = None
    for s in reversed(snaps[:-1]):
        if latest["ts"] - s["ts"] >= 1800:
            ref = s
            break
    if ref is not None:
        ref_share = buy_share(ref)
        if ref_share is not None:
            score += max(-10.0, min(10.0, (share - ref_share) * 30.0))
    return max(0.0, min(100.0, score))


def c_momentum_leashed(latest):
    pc = latest["pc_h1"]
    if pc is None:
        return None
    return interp(pc, [(-100, 0), (-50, 5), (-20, 25), (0, 45), (20, 70),
                       (50, 90), (100, 100), (200, 85), (500, 55),
                       (1000, 30), (3000, 15)])


SIGNAL_WEIGHTS = {"freshness": 25, "liquidity_growth": 25, "volume_ignition": 20,
                  "buy_pressure": 20, "momentum": 10}


def signal_score(pool, snaps, reserve_series):
    latest = snaps[-1]
    created = parse_created(pool["pool_created_at"], pool["first_seen_ts"])
    age_hours = (latest["ts"] - created) / 3600.0
    parts = {
        "freshness": c_freshness(age_hours),
        "liquidity_growth": c_liquidity_growth(reserve_series),
        "volume_ignition": c_volume_ignition(latest),
        "buy_pressure": c_buy_pressure(snaps),
        "momentum": c_momentum_leashed(latest),
    }
    total_w = sum(SIGNAL_WEIGHTS[k] for k, v in parts.items() if v is not None)
    if total_w == 0:
        return 0.0, parts, age_hours
    score = sum(parts[k] * SIGNAL_WEIGHTS[k] for k, v in parts.items()
                if v is not None) / total_w
    return round(score, 1), parts, age_hours


def signal_reasons(pool, snaps, parts, age_hours):
    latest = snaps[-1]
    reasons = []
    if age_hours is not None and age_hours < 1:
        reasons.append(f"pool is only {max(int(age_hours * 60), 1)} min old — early")
    if parts.get("liquidity_growth") is not None and parts["liquidity_growth"] >= 70:
        reasons.append("liquidity growing fast across radar snapshots (accumulation)")
    if parts.get("volume_ignition") is not None and parts["volume_ignition"] >= 80:
        reasons.append("volume igniting: h1 volume is large vs reserve")
    if parts.get("buy_pressure") is not None and parts["buy_pressure"] >= 70:
        reasons.append(f"strong buy pressure: {latest['buys_h1'] or 0} buys vs "
                       f"{latest['sells_h1'] or 0} sells in h1")
    pc = latest["pc_h1"]
    if pc is not None and 20 <= pc <= 200:
        reasons.append(f"price +{pc:.0f}% in h1 — moving, not yet parabolic")
    elif pc is not None and pc > 500:
        reasons.append(f"price +{pc:.0f}% in h1 — parabolic, likely late (score leashed)")
    return reasons


# ---------------------------------------------------------------------------
# Safety: rule-based flags. Returns (score, verdict, flags)
# flags: list of dicts {code, reason, deduction}
# ---------------------------------------------------------------------------

def drain_stats(series):
    """Worst reserve drops from the deduped reserve series.
    Returns (interval_drop, interval_pair, hour_drop, hour_pair,
             gap_drop, gap_pair). Interval = consecutive observations at
    most 3h apart; gap = consecutive observations further apart (the pool
    left the tracked lists in between, so timing is coarse)."""
    interval_drop, interval_pair = 0.0, None
    gap_drop, gap_pair = 0.0, None
    for (t0, r0), (t1, r1) in zip(series, series[1:]):
        if r0 and r0 > 0 and t1 > t0:
            drop = (r0 - r1) / r0
            if t1 - t0 <= 3 * 3600:
                if drop > interval_drop:
                    interval_drop, interval_pair = drop, (t0, r0, t1, r1)
            elif drop > gap_drop:
                gap_drop, gap_pair = drop, (t0, r0, t1, r1)
    hour_drop, hour_pair = 0.0, None
    if len(series) >= 2:
        t_last, r_last = series[-1]
        ref = None
        for t, r in reversed(series[:-1]):
            if t <= t_last - 3600:
                ref = (t, r)
                break
        if ref is None and t_last - series[0][0] >= 1200:
            ref = series[0]
        if ref and ref[1] and ref[1] > 0:
            hour_drop = (ref[1] - r_last) / ref[1]
            hour_pair = (ref[0], ref[1], t_last, r_last)
    return interval_drop, interval_pair, hour_drop, hour_pair, gap_drop, gap_pair


def safety_score(latest, series):
    flags = []

    def add(code, reason, deduction):
        flags.append({"code": code, "reason": reason, "deduction": deduction})

    reserve = latest["reserve_usd"]
    buys, sells = latest["buys_h1"] or 0, latest["sells_h1"] or 0
    buyers, sellers = latest["buyers_h1"] or 0, latest["sellers_h1"] or 0
    vol = latest["vol_h1"] or 0.0
    pc = latest["pc_h1"]

    # Honeypot pattern: money goes in, nothing comes out.
    if sells == 0 and buys >= HONEYPOT_MIN_BUYS:
        add("HONEYPOT_SUSPECT",
            f"{buys} buys and 0 sells in the last hour — buyers may be unable to exit",
            55)
    elif buys >= 20 and sells / buys < 0.05:
        add("HONEYPOT_SUSPECT",
            f"only {sells} sells against {buys} buys in h1 — exit side is nearly empty",
            40)

    # Wash / bundle: big numbers, almost no unique humans.
    txns, unique = buys + sells, buyers + sellers
    if txns >= WASH_MIN_TXNS and unique <= max(3, 0.1 * txns):
        add("WASH_SUSPECT",
            f"{txns} trades in h1 from only {unique} unique traders — wash/bundle pattern",
            35)
    elif txns >= 20 and unique >= 1 and vol / unique > 25_000:
        add("BUNDLE_SUSPECT",
            f"${vol:,.0f} h1 volume from only {unique} unique traders — few wallets, huge size",
            20)

    # Reserve drain from snapshot history.
    i_drop, _, h_drop, _, g_drop, _ = drain_stats(series)
    worst = max(i_drop, h_drop)
    if worst >= RUG_HOUR_DROP:
        add("RESERVE_DRAIN_SEVERE",
            f"reserve fell {worst * 100:.0f}% within an hour — liquidity is being pulled",
            50)
    elif worst >= RUG_INTERVAL_DROP:
        add("RESERVE_DRAIN",
            f"reserve fell {worst * 100:.0f}% between polls — liquidity leaving",
            35)
    elif worst >= 0.25:
        add("RESERVE_DRAINING",
            f"reserve down {worst * 100:.0f}% recently — draining, watch closely",
            18)
    # A drain across a longer observation gap is history, not breaking
    # news — but safety has a memory: it happened once, it can happen again.
    if g_drop >= RUG_HOUR_DROP:
        add("HISTORICAL_DRAIN",
            f"reserve fell {g_drop * 100:.0f}% between observations earlier in "
            f"this pool's tracked history — liquidity was pulled before", 35)
    elif g_drop >= RUG_INTERVAL_DROP:
        add("HISTORICAL_DRAIN",
            f"reserve fell {g_drop * 100:.0f}% between observations earlier in "
            f"this pool's tracked history", 18)

    # Dust / illiquidity.
    if reserve is None:
        add("RESERVE_UNKNOWN", "no reserve figure reported for this pool", 15)
    elif reserve < DUST_RESERVE_USD:
        add("DUST_RESERVE",
            f"reserve is only ${reserve:,.0f} — easy to enter, hard to exit", 45)
    elif reserve < THIN_RESERVE_USD:
        add("THIN_RESERVE",
            f"reserve is only ${reserve:,.0f} — very thin liquidity", 30)
    elif reserve < LOW_RESERVE_USD:
        add("LOW_RESERVE", f"reserve ${reserve:,.0f} — thin for sizeable trades", 12)

    # Fake reserve: huge book, no real trading (seen in the data: $2.6B
    # "reserve" with 2 buys and $10k volume).
    if reserve is not None and reserve > 1_000_000 and vol < 100 and txns <= 5:
        add("FAKE_RESERVE_SUSPECT",
            f"reserve claims ${reserve:,.0f} but h1 volume is ${vol:,.0f} with "
            f"{txns} trades — reserve figure is not credible", 30)

    # Parabolic on a thin book.
    if pc is not None and pc > 1000 and reserve is not None and reserve < 10_000:
        add("PARABOLIC_THIN",
            f"price +{pc:.0f}% in h1 on a ${reserve:,.0f} reserve — extreme slippage risk",
            15)

    score = max(0, 100 - sum(f["deduction"] for f in flags))
    codes = {f["code"] for f in flags}
    if score < DANGER_SAFETY_BELOW or "HONEYPOT_SUSPECT" in codes \
            or "RESERVE_DRAIN_SEVERE" in codes:
        verdict = "DANGER"
    elif score < CAUTION_SAFETY_BELOW:
        verdict = "CAUTION"
    else:
        verdict = "OK"
    return score, verdict, flags


def rug_alerts(pool, series):
    """Rug-in-progress events from the reserve series (plan thresholds)."""
    alerts = []
    i_drop, i_pair, h_drop, h_pair, g_drop, g_pair = drain_stats(series)
    name = pool["name"] or pool["pool_address"]
    if i_pair and i_drop >= RUG_INTERVAL_DROP and i_pair[1] >= RUG_MIN_RESERVE_USD:
        t0, r0, t1, r1 = i_pair
        alerts.append({
            "type": "RUG_INTERVAL",
            "pool_address": pool["pool_address"], "name": name,
            "detected_at": iso(t1), "window_start": iso(t0),
            "reserve_before_usd": round(r0, 2), "reserve_after_usd": round(r1, 2),
            "drop_pct": round(i_drop * 100, 1),
            "reason": f"reserve dropped {i_drop * 100:.0f}% between consecutive "
                      f"radar observations (${r0:,.0f} -> ${r1:,.0f})",
        })
    if h_pair and h_drop >= RUG_HOUR_DROP and h_pair[1] >= RUG_MIN_RESERVE_USD:
        t0, r0, t1, r1 = h_pair
        alerts.append({
            "type": "RUG_HOUR",
            "pool_address": pool["pool_address"], "name": name,
            "detected_at": iso(t1), "window_start": iso(t0),
            "reserve_before_usd": round(r0, 2), "reserve_after_usd": round(r1, 2),
            "drop_pct": round(h_drop * 100, 1),
            "reason": f"reserve dropped {h_drop * 100:.0f}% within one hour "
                      f"(${r0:,.0f} -> ${r1:,.0f})",
        })
    if g_pair and g_drop >= RUG_HOUR_DROP and g_pair[1] >= RUG_MIN_RESERVE_USD:
        t0, r0, t1, r1 = g_pair
        alerts.append({
            "type": "RESERVE_DRAIN_GAP",
            "pool_address": pool["pool_address"], "name": name,
            "detected_at": iso(t1), "window_start": iso(t0),
            "reserve_before_usd": round(r0, 2), "reserve_after_usd": round(r1, 2),
            "drop_pct": round(g_drop * 100, 1),
            "reason": f"reserve dropped {g_drop * 100:.0f}% across a "
                      f"{(t1 - t0) / 3600:.0f}h gap between observations "
                      f"(${r0:,.0f} -> ${r1:,.0f}) — drain confirmed, timing coarse",
        })
    return alerts


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

def load_data(db_path):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    pools = {r["pool_address"]: dict(r) for r in db.execute("SELECT * FROM pools")}
    snaps = {}
    for r in db.execute("SELECT * FROM snapshots ORDER BY pool_address, ts, id"):
        snaps.setdefault(r["pool_address"], []).append(dict(r))
    db.close()
    # De-duplicate per (pool, ts): one poll can store the same pool twice
    # (once from new_pools, once from trending_pools) — keep the last row.
    for addr, rows in snaps.items():
        deduped = {}
        for row in rows:
            deduped[row["ts"]] = row
        snaps[addr] = [deduped[ts] for ts in sorted(deduped)]
    return pools, snaps


def score_all(pools, snaps, live_window_min):
    max_ts = max((rows[-1]["ts"] for rows in snaps.values()), default=0)
    live_cutoff = max_ts - live_window_min * 60
    results, alerts = [], []
    for addr, rows in snaps.items():
        pool = pools.get(addr)
        if pool is None:
            continue
        latest = rows[-1]
        series = [(r["ts"], r["reserve_usd"]) for r in rows
                  if r["reserve_usd"] is not None]
        sig, parts, age_h = signal_score(pool, rows, series)
        saf, verdict, flags = safety_score(latest, series)
        alerts.extend(rug_alerts(pool, series))
        results.append({
            "pool_address": addr,
            "name": pool["name"],
            "dex": pool["dex"],
            "base_token": pool["base_token"],
            "pool_created_at": pool["pool_created_at"],
            "age_hours": round(age_h, 2),
            "last_seen": iso(pool["last_seen_ts"]),
            "in_live_window": pool["last_seen_ts"] >= live_cutoff,
            # Rankable = real footprint. A pool with $1 of volume and one
            # buy is not "igniting" — it stays in the full export but never
            # enters the ranked top list.
            "rankable": (latest["vol_h1"] or 0) >= 500
                        or (latest["buys_h1"] or 0) + (latest["sells_h1"] or 0) >= 20,
            "snapshots": len(rows),
            "price_usd": latest["price_usd"],
            "reserve_usd": latest["reserve_usd"],
            "vol_h1": latest["vol_h1"],
            "pc_h1": latest["pc_h1"],
            "buys_h1": latest["buys_h1"],
            "sells_h1": latest["sells_h1"],
            "signal_score": sig,
            "signal_parts": {k: (round(v, 1) if v is not None else None)
                             for k, v in parts.items()},
            "signal_reasons": signal_reasons(pool, rows, parts, age_h),
            "safety_score": saf,
            "verdict": verdict,
            "safety_flags": flags,
            "in_trending": any(r["source"] == "trending" for r in rows),
        })
    alerts.sort(key=lambda a: a["detected_at"])
    return results, alerts, max_ts


def append_alerts_feed(path, alerts):
    seen = set()
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                a = json.loads(line)
                seen.add((a["pool_address"], a["type"], a["detected_at"]))
            except (ValueError, KeyError):
                continue
    new = [a for a in alerts
           if (a["pool_address"], a["type"], a["detected_at"]) not in seen]
    if new:
        with path.open("a") as f:
            for a in new:
                f.write(json.dumps(a) + "\n")
    return len(new)


def main():
    parser = argparse.ArgumentParser(description="Token Radar Solana scoring engine")
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--out-dir", default=str(OUT_DIR))
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--live-window-min", type=int, default=60)
    args = parser.parse_args()

    pools, snaps = load_data(args.db)
    results, alerts, max_ts = score_all(pools, snaps, args.live_window_min)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    live = [r for r in results if r["in_live_window"]]
    top_list = sorted((r for r in live
                       if r["verdict"] != "DANGER" and r["rankable"]),
                      key=lambda r: -r["signal_score"])[:50]
    risky = sorted((r for r in results if r["verdict"] == "DANGER"),
                   key=lambda r: r["safety_score"])
    verdicts = {v: sum(1 for r in results if r["verdict"] == v)
                for v in ("OK", "CAUTION", "DANGER")}

    export = {
        "generated_at": iso(int(datetime.now(timezone.utc).timestamp())),
        "data_through": iso(max_ts),
        "credit": "Data by CoinGecko API",
        "universe": {"pools_scored": len(results),
                     "live_window_min": args.live_window_min,
                     "live_pools": len(live),
                     "verdicts": verdicts,
                     "alerts_total": len(alerts)},
        "top": top_list,
        "risky": risky[:100],
        "alerts": alerts,
        "pools": sorted(results, key=lambda r: -r["signal_score"]),
    }
    (out / "scores.json").write_text(json.dumps(export, indent=1))
    with (out / "scores.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pool_address", "name", "dex", "age_hours", "last_seen",
                    "in_live_window", "rankable", "snapshots", "reserve_usd", "vol_h1",
                    "pc_h1", "buys_h1", "sells_h1", "signal_score",
                    "safety_score", "verdict", "flag_codes"])
        for r in export["pools"]:
            w.writerow([r["pool_address"], r["name"], r["dex"], r["age_hours"],
                        r["last_seen"], r["in_live_window"], r["rankable"], r["snapshots"],
                        r["reserve_usd"], r["vol_h1"], r["pc_h1"], r["buys_h1"],
                        r["sells_h1"], r["signal_score"], r["safety_score"],
                        r["verdict"],
                        ";".join(f["code"] for f in r["safety_flags"])])
    new_alerts = append_alerts_feed(out / "alerts.jsonl", alerts)

    print(f"scored {len(results)} pools | live window ({args.live_window_min}m): "
          f"{len(live)} pools, {sum(1 for r in live if r['rankable'])} rankable | "
          f"verdicts OK={verdicts['OK']} "
          f"CAUTION={verdicts['CAUTION']} DANGER={verdicts['DANGER']}")
    print(f"rug alerts: {len(alerts)} total, {new_alerts} new this run")
    print(f"\nTOP {args.top} (live window, rankable, DANGER excluded):")
    for i, r in enumerate(top_list[:args.top], 1):
        print(f"{i:2}. signal {r['signal_score']:5.1f} | safety {r['safety_score']:3} "
              f"{r['verdict']:7} | {r['name']} | reserve "
              f"${(r['reserve_usd'] or 0):,.0f} | vol_h1 ${(r['vol_h1'] or 0):,.0f} "
              f"| pc_h1 {r['pc_h1'] if r['pc_h1'] is not None else float('nan'):+.0f}% "
              f"| age {r['age_hours']:.1f}h | {r['pool_address'][:12]}…")
        for reason in r["signal_reasons"][:2]:
            print(f"      + {reason}")
    if risky:
        print(f"\nDANGER sample (worst safety first, of {len(risky)}):")
        for r in risky[:5]:
            codes = ", ".join(f["code"] for f in r["safety_flags"])
            print(f"  safety {r['safety_score']:3} | {r['name']} | {codes} "
                  f"| {r['pool_address'][:12]}…")
    print(f"\nexports: {out / 'scores.json'}, {out / 'scores.csv'}, "
          f"{out / 'alerts.jsonl'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
