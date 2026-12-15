# Token Radar — Solana Edition

A live, safety-first radar for new Solana DEX pools. Every pool gets two
scores — how hot it is (**Signal Score**) and how safe it is (**Safety
Score**) — so you see a token *before* it trends, and the scams get filtered
out first.

**Data by CoinGecko API** — built for the CoinGecko × Superteam Long Tail
Hackathon (Analytics track), Dec 2026.

## What it does

- **Polls CoinGecko's on-chain API** (`new_pools` + `trending_pools` for
  Solana) every 10 minutes and stores every snapshot in SQLite.
- **Signal Score (0–100)** — leading signals only: freshness, liquidity
  growth, volume ignition, buy pressure, momentum with a leash (parabolic
  moves get cut, not rewarded). Every score ships with plain-language
  reason lines.
- **Safety Score (0–100) + verdict OK / CAUTION / DANGER** — honeypot
  pattern, wash/bundle suspicion, reserve drain, dust/illiquidity. DANGER
  pools never appear in the top list; they live in a separate Risky view
  with their flags.
- **Rug-in-progress alerts** — when a tracked pool's reserve drops sharply
  between observations, it is flagged in the alerts feed with the exact
  dollar amounts.
- **Early-detection evidence** — the dashboard shows, from the database,
  how many trending pools the radar saw first and the median lead time.

## Live numbers (15 Dec 2026, ~15:23 IST — verified, scorer re-run fresh)

- **78,060 snapshots** across **49,472 pools** scored, collected since 1 Dec
- **254 pools** in the live 60-minute window (174 rankable); verdicts
  OK 43,656 / CAUTION 5,120 / DANGER 696
- **Early detection: 10 of 184 trending pools caught before trending,
  median lead 8.4 hours**
- **20 rug alerts** in the alerts feed, newest: SI-01 / SOL
  (15 Dec)

## Run it

```sh
./start-dashboard.sh          # http://127.0.0.1:8770
```

Python 3 stdlib only — no dependencies to install. The server re-runs the
scorer itself whenever new data lands, so scores are never stale.

| Route | What it serves |
|---|---|
| `GET /` | Dashboard page |
| `GET /api/pools` | Top-ranked pools (no DANGER), with scores + reasons |
| `GET /api/risky` | DANGER pools with all safety flags |
| `GET /api/alerts` | Rug-in-progress alerts, newest first |
| `GET /health` | Server + data freshness status |

The dashboard and API never call CoinGecko and never read any credential.
The collector (`collector.py`) calls CoinGecko server-side through the
project's API connector — **no API key is stored in this repo, in any file.**

## Files

- `collector.py` — CoinGecko poller → `data/radar.db` (SQLite)
- `scorer.py` — Signal + Safety scoring, rug detection, evidence stats
- `server.py` — stdlib HTTP server + live refresh engine
- `static/` — dashboard page (no external resources)
- `start-dashboard.sh` — launcher (localhost, port 8770)

## Scope

v1 is a read-only radar: no wallet connect, no trading, no user accounts,
Solana only.

Data by CoinGecko API.
