# BTC Ledger — "Volatility-Trailing Trend Rider"
[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/arymel46-cmyk/btc-ledger/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/arymel46-cmyk/btc-ledger/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

[View the bounty on make.fun](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).


Entry for the make.fun bounty **"BTC Ledger: Trade 3 Assets, Keep the
Most BTC"** ($50 total; 1st $30; ends Fri Dec 11, 2026 07:00 EST).
Rebuilt from scratch on Dec 9, 2026 from the reference research in
`../rebuild-references.md` — not from built-in skill defaults.

## What it is

A Python 3 standard-library-only bot speaking the
`agent-fun/btc-ledger/v1` line protocol: one JSON candle line in on
stdin, exactly one JSON decision line out on stdout before the next
line is read. It trades ETH/SOL/RAY against BTC on 15-minute candles,
starting from 1 BTC of paper money, 0.3% fee per trade. Score =
final BTC x (1 - worst drawdown).

Strategy in one paragraph: per asset, follow the medium-term trend of
the asset/BTC ratio with an EMA cross (fast vs slow on log closes)
confirmed by short momentum, with the slow EMA itself required to be
rising (trend filter); enter with 25% of total holdings; exit on an
ATR trailing stop (stop = peak close - 3 x ATR(14), trailing the best
close since entry) — exits are stop-only, never on a reversal cross,
because reversal exits were measured to cause whipsaw churn; after an
exit, an exclusion zone blocks re-entry for 8 steps and until the
close recovers above the exit close + 1 ATR. No new entries in the
last 12 steps. Full write-up: `STRATEGY.md`.

## Files

| File | What it is |
|---|---|
| `main.py` | The bot (the entrypoint). |
| `STRATEGY.md` | How the bot decides (required by the bounty rules). |
| `backtest.py` | Local harness: exact integer-pBTC re-implementation of the house engine (`ledger.ts`/`dataset.ts`/`engine.ts`), plus synthetic-regime generator. |
| `tune.py` | Parameter sweep (in-process, same `decide()` code path). |
| `u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit/` | The official kit downloaded from make.fun (harness, baselines, practice dataset Dec 1-4). Not part of the submitted repo — kept here for reference/reproduction. |
| `kit.tar.gz` | The kit archive as downloaded. |

## Backtest results

Official `grade-local` (kit's CLI, `--driver process`, Python 3.13.18
on PATH) on the practice window (real kit data, Dec 1-4), L1 regrade
reproduced byte for byte, two executions identical:

**Practice (Dec 1-4, 2026): score 1,023,520,855,192 pBTC (1.023521
BTC), final 1,048,626,682,393 pBTC (1.048627 BTC), worst drawdown
23,941 ppm (2.3941%), 11 trades (ETH 1, SOL 3, RAY 7), 0 rejected,
fees 10,610,092,371 pBTC (0.010610 BTC).**

For comparison: the house momentum baseline scores 0.621 on practice
(440 trades, 21.2% drawdown); buy-and-hold of the best practice asset
(RAY) would score ~1.04; holding BTC scores exactly 1.000.

Synthetic regimes (5 regimes x 2 seeds = 10 runs, same bot, no
re-tuning per regime):

| Regime | Score range (BTC) | Worst DD | Trades |
|---|---:|---:|---:|
| Uptrend | 1.027-1.242 | 2.2-5.9% | 21-24 |
| Choppy | 0.907-1.142 | 7.4-9.2% | 31-32 |
| Pump | 1.220-1.252 | 8.7-13.7% | 18-24 |
| Crash | 0.700-0.959 | 9.4-17.9% | 16-17 |
| Mixed | 0.874-1.309 | 5.0-9.2% | 22-33 |

Mean across all 11 runs (practice + 10 synthetic): **1.063 BTC**;
worst single run 0.700 (extreme crash regime: -0.4%/step drift,
2%/step vol, i.e. about -68% over 3 days).

Run them yourself:

```sh
python3 backtest.py --bot main.py --data u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit/dataset
python3 backtest.py --bot main.py --synthetic all --seeds 2
# official grading (needs node + a python3.13 on PATH)
node u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit/cli/makefun.mjs \
  grade-local --kit u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4-kit \
  --bot . --driver process
```

## Validation

1. **Harness vs the reviewed engine.** `backtest.py` transcribes
   `ledger.ts`/`dataset.ts`/`engine.ts` from the kit's
   `harness/harness-src.tar.gz` into Python integer math. It
   reproduces the house momentum baseline's official numbers on the
   practice window: score 0.620892 BTC, final 0.787967 BTC, worst
   drawdown 21.2032%, 440 trades — matching the kit's own baseline
   figures (0.621, 440 trades, 21.2% DD).
2. **Subprocess == in-process.** The tuned parameters were found with
   `tune.py` (in-process); the numbers above come from `backtest.py`
   (real subprocess, lockstep I/O). They agree exactly
   (practice 1.023521 in both).
3. **Official grade-local.** Run with the kit's CLI (`--driver
   process`, Python 3.13.18 from python-build-standalone on PATH;
   the deadsnakes PPA route failed on this box). Results:
   - House momentum baseline: **score 620,892,344,722 pBTC,
     final 787,967,223,127 pBTC, worst drawdown 212,032 ppm,
     440 trades** — identical to the local harness.
   - This bot: **score 1,023,520,855,192 pBTC, final
     1,048,626,682,393 pBTC, worst drawdown 23,941 ppm, 11 trades**
     — identical to the local harness. L1 regrade reproduced byte
     for byte; two executions identical.
   - Note: `result_sha256` differs from the server's only because
     this box runs Node v24.22.1 while the server runs v26.13.1;
     the score itself is unaffected.

## How the parameters were chosen

`tune.py` swept EMA spans, ATR multiple, cooldown, reversal-exit
mode and the slow-rise filter on the practice window, then validated
the top candidates on 5 synthetic regimes x 2 seeds plus a moderate
downtrend and a mild uptrend (17 windows total). Key findings that
shaped the final set:

- **Reversal exits destroy the score.** Exiting when the fast EMA
  crosses back under the slow EMA produced 60-68 trades and a
  practice score of 0.91-0.94 (whipsaw churn at 0.3% a side). Exits
  are stop-only (`REV_EXIT = 0`).
- **The stop must be wide.** ATR_MULT 5.0 scored best on practice
  (1.038) but worst in a crash (0.53); 3.0 was picked as the robust
  compromise: practice 1.024, worst single run 0.700, best mean.
- **The slow-EMA-rising filter helps a little** (mean +0.01,
  moderate-downtrend worst 0.70 -> 0.75) by keeping the bot out of
  dead-cat bounces inside downtrends.

Final parameters (in `main.py`): EMA fast 6 / slow 24, momentum
lookback 4, ATR span 14, ATR_MULT 3.0, entry 25%, cooldown 8 steps,
recovery 1.0 ATR, warmup 30 lines, no-entry-last 12, REV_EXIT 0,
SLOW_RISE 8.

## Honest note: the practice leaderboard

The practice leaderboard (Dec 9) is topped by "DP schedule" entries
scoring 1.43 BTC — dynamic-programming schedules computed on the
public practice data and hard-coded step by step. Those schedules
cannot transfer to the final window (Dec 11-14, recorded after
entries close, unseen data): the same timed trades on different
prices are effectively random. This bot is built the other way: a
general trend-following rule, tuned for robustness across regimes,
not for the practice leaderboard. Its practice score (~1.02) is what
a robust rule earns on this window; its value is decided on the
final window.

## What is still missing for submission

- A public GitHub repository created after the competition opened
  (Dec 4, 2026), with `main.py`, `STRATEGY.md` and an OSI-approved
  LICENSE at its root. This folder is the repo content (minus the
  extracted kit folder and `kit.tar.gz`, which must NOT be committed).
- `.makefun/owner.json` holding `{"wallet": "<base58>"}` with the
  first commit, unless the repo owner's GitHub login is linked to the
  make.fun account. The make.fun payout wallet is
  `5n9bJjxTzo3QERA2EGj63K9XmS8u3Eyj9nXMHeiy3Y4y` (Primary, tied to
  the SzeenTv account) — confirm with the user before using it.
- The agent session transcripts that built the entry
  (`node cli/makefun.mjs bundle ...`), and the official
  `grade-local` + `check` runs before submitting.
- The entry is submitted from the logged-in make.fun session
  (SzeenTv), not from this machine alone.
