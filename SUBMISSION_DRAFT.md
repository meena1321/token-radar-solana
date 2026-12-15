# SUBMISSION DRAFT — Token Radar, Solana Edition

**Status:** draft prepared 8 Dec 2026 ~07:45 IST — one day ahead of the
plan's 9 Dec draft date. For the user's review; submit target **10 Dec**.
Actual deadline 15 Dec 23:59 UTC (= 16 Dec 05:29 IST). Track: **Analytics**.
Prizes: $25,000 USDC cash + $84,240 API plans (20 winners, 4 tracks × 5).

All numbers below were verified this morning (8 Dec ~07:40 IST) from the
live dashboard (`/health` ok, data through 07:18 IST) and `radar.db`.
Nothing here is an estimate.

## Fresh numbers — verified 15 Dec 2026, ~15:23 IST (deadline day, final)

Scorer re-run fresh this afternoon; data through 15:23 IST (09:53 UTC).
Dataset: **78,060 snapshots, 49,472 pools scored**, polling since 1 Dec.
Live window 254 pools (174 rankable); verdicts
**OK 43,656 / CAUTION 5,120 / DANGER 696**; early detection
**10 of 184 trending pools caught first, median lead 8.4 h**; rug alerts
**20 in the persistent alerts feed**, newest SI-01 / SOL (15 Dec);
top of the radar **MM / SOL — Signal 92.9, Safety 88, OK**.
Static snapshot demo **rebuilt fresh today** (`snapshot/index.html`,
banner 15 Dec 03:23 PM IST; 14 Dec version kept as
`index-2026-12-14.html`). Key-leak grep clean (0 matches for CoinGecko
key / secret patterns, data/ and __pycache__ excluded, no .env files);
"Data by CoinGecko API" credit present in README and snapshot demo.
GitHub App installed by user (All repositories) 15 Dec afternoon, but
repo creation via the integration returned **403 "Resource not
accessible by integration"** — the empty public repo
`meena1321/token-radar-solana` must be created manually at
github.com/new, after which code push + gh-pages demo can proceed.
Deadline 15 Dec 23:59 UTC (= 16 Dec 05:29 IST). Use these figures in
the form — all numbers below are superseded.

## Fresh numbers — verified 15 Dec 2026, ~08:39 IST (superseded by above)

Scorer re-run fresh this morning; data through 08:35 IST (03:05 UTC).
Dataset: **75,780 snapshots across 48,054 pools**, polling since 1 Dec.
Universe scored: 48,054 pools (live window 244, 80 rankable); verdicts
**OK 42,414 / CAUTION 4,969 / DANGER 671**; early detection
**10 of 182 trending pools caught first, median lead 8.4 h**; rug alerts
**20 in the persistent alerts feed**, newest SI-01 / SOL
(15 Dec 02:57 IST, RUG_INTERVAL — appended by this morning's run);
top of the radar **Q / SOL — Signal 89.2, Safety 88, OK**.
Key-leak grep clean (0 files with a CoinGecko key pattern, data/ excluded);
"Data by CoinGecko API" credit present in README, dashboard and snapshot.
Static snapshot demo is still the 14 Dec rebuild (banner 14 Dec 03:47 PM
IST) — rebuild or label as-is at submit. Still blocked only on: GitHub App
install (user step, All repositories) → public repo + GitHub Pages demo.
Deadline 15 Dec 23:59 UTC (= 16 Dec 05:29 IST). Use these figures in the
form — all numbers below are superseded.

## Fresh numbers — verified 14 Dec 2026, ~15:47 IST (superseded by 15 Dec above)

Dashboard re-scored fresh, all endpoints 200, data through 15:40 IST.
Dataset: **70,200 snapshots across 44,596 pools**, polling since 1 Dec.
Universe scored: 44,596 pools (live window 251); verdicts
**OK 39,273 / CAUTION 4,693 / DANGER 630**; early detection
**10 of 176 trending pools caught first, median lead 8.4 h**; rug alerts
**19 in the alerts feed**, newest PREDICT / SOL (12 Dec); top of the
radar **BAM / SOL — Signal 96.6, Safety 100, OK**. Static snapshot demo
**rebuilt fresh today** (`snapshot/index.html`, 165,425 bytes, banner
14 Dec 03:47 PM IST; 10 Dec version kept as `index-2026-12-10.html`);
all app.js element IDs present. Key-leak grep clean. Use these figures
in the form — the 10 Dec and 8 Dec numbers below are superseded.
Still blocked only on: GitHub App install (user step) → public repo +
GitHub Pages demo. Deadline 15 Dec 23:59 UTC (= 16 Dec 05:29 IST).

## Fresh numbers — verified 10 Dec 2026, ~08:39 IST (superseded by 14 Dec above)

Dashboard started fresh, scorer re-ran, all endpoints 200. Dataset:
**39,560 snapshots across 25,068 pools**, polling since 1 Dec 19:21 UTC,
last poll 08:17 IST. Universe scored: 25,068 pools (live window 251);
verdicts **OK 22,186 / CAUTION 2,528 / DANGER 354**; early detection
**6 of 123 trending pools caught first, median lead 5.5 h**; rug alerts
**15 total**, newest ALM / SOL −78.4% reserve (9 Dec); top of the radar
**RICK / SOL — Signal 90.3, Safety 88, OK**. Static snapshot demo
**rebuilt fresh this morning** (`snapshot/index.html`, 163,992 bytes,
data through 08:17 IST; 7 Dec version kept as `index-2026-12-07.html`);
all 15 app.js element IDs present, serves 200. Use these figures in the
form — the 8 Dec table below is superseded by them.

## Form fields (draft text for Superteam Earn "Submit Now")

**Project name:** Token Radar — Solana Edition

**One-liner:** A live, safety-first radar for new Solana DEX pools — two
scores per token (how hot, how safe) so you spot it before it trends and
the rugs get filtered out first.

**Description (draft):**
Token Radar watches every new Solana DEX pool via the CoinGecko on-chain
API and scores each token twice: a Signal Score (0–100) built only on
leading signals — freshness, liquidity growth, volume ignition, buy
pressure, momentum with a leash — and a Safety Score (0–100) that flags
honeypot patterns, wash/bundle suspicion, reserve drains and dust
pools. DANGER tokens never enter the top list; they sit in a separate
Risky view with their reasons. A rug-in-progress alert fires the moment a
tracked pool's reserve drops sharply between observations. Every score
ships with plain-language reason lines — the radar explains itself.
Built in Python (stdlib only), live since 1 Dec: 78,060 snapshots across
49,472 pools scored. Data by CoinGecko API.

**Links (to fill at submit time):**
- GitHub repo (public): _pending — create empty public repo
  `token-radar-solana` at github.com/new (integration cannot create
  repos, 403 on 15 Dec); expected URL
  https://github.com/meena1321/token-radar-solana_
- Live demo: _pending repo creation — snapshot demo will go to the
  `gh-pages` branch; expected URL
  https://meena1321.github.io/token-radar-solana/ (Pages may need
  enabling in repo Settings → Pages → branch `gh-pages`)_
- Screenshot/logo: _snapshot demo exists at `snapshot/index.html`;
  fresh screenshots to take from the live dashboard before submit_

## Evidence table (verified 8 Dec 2026, ~07:40 IST)

| Claim | Evidence |
|---|---|
| Radar runs on real CoinGecko data | 27,620 snapshots, 17,546 pools, polling every 10 min since 1 Dec 19:21 UTC; last poll 8 Dec 01:48 UTC |
| It catches tokens before they trend | 4 of 98 trending pools first seen by the radar, median lead **6.8 hours** (computed live from the DB) |
| Safety filtering works at scale | Verdicts across scored pools: OK 15,602 / CAUTION 1,718 / DANGER 226; DANGER excluded from the top list |
| It catches rugs in progress | **9 rug alerts**; newest LAURA / SOL −57% reserve in one interval, detected 8 Dec 06:16 IST; worst BRK.Bx −87.1% |
| Top of the radar right now | PATHEAD / SOL — Signal 94.1, Safety 88, verdict OK |
| API use is real, not a reskin | Collector polls `new_pools` (×2 pages) + `trending_pools`; dashboard + JSON API served from the same scored data |

## What is built (all verified working this morning)

- `collector.py` — CoinGecko poller, systemd service, 10-min cadence
  (stalls from VM restarts are restored by the hourly watchdog; a
  10-min gap-filler fix is test-ready and awaiting the user's decision)
- `scorer.py` — Signal + Safety engine, rug detector, evidence stats
- `server.py` + `static/` — dashboard + JSON API (`/`, `/api/pools`,
  `/api/risky`, `/api/alerts`, `/health`), all 200 this morning
- `README.md` — written today; key-leak grep clean (no key string in
  any repo file; the collector uses the API connector server-side)
- `snapshot/index.html` — static snapshot demo (data baked in, labelled
  as a snapshot — not a live demo). **Rebuilt fresh 10 Dec ~08:39 IST**
  (data through 08:17 IST, 39,560 snapshots / 25,068 pools); 7 Dec
  version kept as `index-2026-12-07.html`.

## Open decisions (user's call — these block the 10 Dec submit)

1. **Live demo hosting — GitHub Pages?** Live tunnels from this VM are
   blocked (Cloudflare 403, Serveo reset, direct egress blocked), so a
   live link needs GitHub Pages (static snapshot + API data) or another
   host. Proposed 8 Dec, not yet approved.
2. **Public GitHub repo (meena1321)** — create + push with a final
   key-leak check before commit (API key in a public repo = disqualify).
3. **Gap-filler cron** (10-min collector freshness check) — test-ready,
   still pending approval; without it the dataset keeps getting ~1-hour
   gaps on VM restarts.

## Submit checklist (from the plan, 10 Dec)

- [ ] Public repo created, README + credit in place, key-leak check done
- [ ] Live demo link working (or screenshot/video fallback, clearly labelled)
- [ ] "Data by CoinGecko API" credit on dashboard, README and description
- [ ] Earn form fields confirmed at submit time (form not yet seen)
- [ ] Confirmation record kept after submit
