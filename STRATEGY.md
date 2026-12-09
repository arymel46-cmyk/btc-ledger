# STRATEGY.md — BTC Ledger bot ("Volatility-Trailing Trend Rider")

## How the bot decides

The bot trades ETH, SOL and RAY against BTC on 15-minute candles.
It is long-only and selective: when it has no signal it holds BTC.
The score is final BTC x (1 - worst drawdown), so not losing matters
as much as gaining, and the 0.3% fee each way punishes over-trading.

### Per-asset state

For each asset the bot keeps, from the candle lines alone:

- Fast and slow EMAs of the log close (spans 6 and 24).
- ATR(14): an EMA of the true range of the ratio candle
  (high-low, |high-prev close|, |low-prev close|), in pBTC.
- The last closes (for the momentum check) and the slow-EMA history
  (for the trend filter).
- Its position: quantity held, the best close since entry (peak),
  any pending order, and the exclusion-zone data from its last exit.

### Signal (entry)

Long when all of these hold:

1. Fast EMA above slow EMA (trend up on the ratio).
2. Momentum: the close above its close 4 steps ago.
3. Trend filter: the slow EMA itself rising over the last 8 lines
   (keeps the bot out of dead-cat bounces inside a downtrend).
4. At least 30 lines of history for the asset.
5. Not in the last 12 steps of the window.
6. Not inside the post-exit cooldown (8 steps).
7. Not inside the exclusion zone (see below).

### Entry size

25% of total holdings E (BTC balance + positions at latest closes).
If the BTC balance cannot cover it after pending buys, the size is
cut to what is affordable (whole percent, minimum 20%); otherwise
the bot holds. At most three positions of 25% each, so at most ~75%
is ever invested.

### Exits (stop-only)

The bot sells 100% (the whole position) when the close falls below
the trailing stop:

    stop = peak close - 3.0 x ATR(14)

The peak is the best close since entry, so the stop only ever moves
up. There is deliberately NO exit on a trend reversal (fast EMA back
under slow EMA): measured over the practice window and five synthetic
regimes, reversal exits produced 60-68 trades and a practice score
of 0.91-0.94 — pure whipsaw churn at 0.3% a side. The trailing stop
is the only exit.

### Exclusion zone after an exit (AdTurtle)

After any exit the bot records the exit close and the ATR then. It
does not re-enter that asset for 8 steps, and not until the close
recovers above exit close + 1.0 x ATR. The zone clears when the
trend signal itself turns off (the old trend is over, so a new one
starts clean). This stops the bot from jumping straight back into
the same choppy move it was just stopped out of.

### Fill tracking

The bot mirrors the house engine exactly (integer pBTC math): an
order decided on a line fills at the open of that asset's next
candle. Pending orders are settled when the asset's next line
arrives (a line arriving later than t + 15 minutes means the order
was rejected and nothing changed). That keeps its estimate of total
holdings E identical to the engine's, so buys are never rejected
for insufficient BTC — the backtests show zero rejected orders.

## Parameters

| Parameter | Value | Why |
|---|---:|---|
| EMA fast / slow span | 6 / 24 | Fast enough to catch 3-day trends, slow enough to ignore 15-min noise |
| Momentum lookback | 4 steps | Confirms the cross with a 1-hour move |
| ATR span | 14 | Standard ATR window |
| ATR_MULT (trailing stop) | 3.0 | Swept 2.0-5.0; 5.0 best on practice but worst in a crash (0.53); 3.0 is the robust compromise |
| ENTRY_PCT | 25% | Moderate sizing; at most ~75% invested |
| COOLDOWN_STEPS | 8 | 2 hours out after an exit |
| RECOVERY_ATR | 1.0 | Re-entry needs the price out of the stop-out zone |
| WARMUP_LINES | 30 | No trading on unwarmed EMAs |
| NO_ENTRY_LAST | 12 | An order then would fill and be force-sold at the end, paying two fees for no time to work |
| REV_EXIT | 0 (disabled) | Reversal exits measured to destroy the score (see above) |
| SLOW_RISE | 8 lines | Slow EMA must be rising; filters dead-cat bounces |

## What it does not do

- No leverage, no shorting, no lookahead (every decision uses only
  candles already received), no randomness, no network, no floats in
  any fill accounting (signals use floats; fills use exact integers).
- No hard-coded schedule for the practice window. The practice
  leaderboard is topped by DP schedules computed on the public
  practice data (up to 1.43 BTC); those cannot transfer to the final
  window (Dec 11-14, unseen data). This bot is a general rule, tuned
  for robustness across regimes instead.
