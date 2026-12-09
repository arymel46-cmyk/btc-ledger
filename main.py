#!/usr/bin/env python3
"""BTC Ledger bot — "Volatility-Trailing Trend Rider" (agent-fun/btc-ledger/v1).

Rebuilt from scratch (Dec 2026) from the reference research in
../rebuild-references.md — not from built-in skill defaults.

References used (all verified 9 Dec 2026, none from Indonesia):
  * AdaptiveTrend, arXiv:2602.11708 (Vietnam, Talyxion Research) — the
    core idea: a trailing stop whose width follows LOCAL VOLATILITY,
    not a fixed percent. Out-of-sample Sharpe 2.41, max DD -12.7%.
  * Gate Research, Turtle Rules & AdTurtle (Japan, Japanese) — ATR stop
    (2x ATR) plus an EXCLUSION ZONE after a stop-out: no re-entry until
    the price leaves the zone. Sharpe up, max drawdown down.
  * Keel, MA Crossover + Trailing Stop, real crypto backtest (USA) —
    MA 16/64 + trailing stop of 0.5x annualised volatility from the best
    price: Sharpe 1.40, worst drawdown only 4.8%, net of fees.
  * MarginPad, Trailing Stop Trend (international) — the warning: a
    trailing stop alone LOSES to buy-and-hold in a strongly bullish
    crypto market (+91.7% vs +622%); what wins is the TREND FILTER
    (when to enter, when to sit in BTC). So this bot is selective.
  * Freqtrade hyperopt docs (Germany, 57.7K stars) + vectorbt (10.1K
    stars) — tune by sweeping parameters over MANY regimes and picking
    the robust set, never the best on one window.
  * vnpy (China, 46.7K stars) — separate signal, sizing and exit into
    components that can be tested on their own.
  * backtesting.py (9.4K stars) + CCXT (45.1K stars) — no lookahead,
    exact fee/fill accounting; the local harness reproduces the house
    engine byte-for-byte before any backtest number is trusted.

Strategy (per asset, ETH/SOL/RAY quoted in BTC):
  * Signal: EMA cross on log closes (fast vs slow), confirmed by short
    momentum (close above its close N steps ago). Long only; when no
    signal the bot holds BTC — the score multiplies final BTC by
    (1 - worst drawdown), so not losing matters as much as gaining.
  * Entry: 25% of total holdings, one position per asset, only on a
    fresh signal, only after enough history, never in the last 12
    steps (an order then would fill and be force-sold at the end,
    paying two fees for no time to work).
  * Exit: (a) ATR trailing stop — stop = peak close - k * ATR(14) of
    the ratio, trailing the best close since entry; (b) trend
    reversal — fast EMA back under slow EMA. Both exits sell 100%.
  * Exclusion zone after an exit (AdTurtle): no re-entry for a
    cooldown of N steps AND until the close recovers above the exit
    close + 1 ATR. This stops whipsaw churn, which the 0.3% fee both
    ways punishes hardest.

The bot tracks its own fills exactly like the house engine (integer
pBTC math): an order decided on a line fills at the open of that
asset's next candle, so pending orders are settled when the asset's
next line arrives. That keeps its estimate of total holdings E (BTC
balance + positions at latest closes) identical to the engine's, so
buys are never rejected for insufficient BTC.

Protocol: one JSON candle line in on stdin, exactly one JSON decision
line out on stdout before the next line is read. Python 3 standard
library only, fully deterministic (no randomness, no time, no
network, no floats that depend on anything but the input lines).
"""

import json
import math
import sys

STEP_MS = 15 * 60_000
START_PBTC = 10 ** 12
QTY_PER_UNIT = 10 ** 12
FEE_KEEP = 9970  # after-fee multiplier: x * 9970 // 10000 (0.3% fee)
TOTAL_STEPS = 288  # the window is always 288 steps (rules: practice & final)

# --- Strategy parameters (tuned; see STRATEGY.md and tune.py) ---
PARAMS = {
    "EMA_FAST_SPAN": 6,
    "EMA_SLOW_SPAN": 24,
    "MOM_LOOKBACK": 4,        # steps back for the momentum confirmation
    "ATR_SPAN": 14,           # steps for the ATR average
    "ATR_MULT": 3.0,          # trailing stop = peak - ATR_MULT * ATR
    "ENTRY_PCT": 25,          # % of total holdings per entry
    "COOLDOWN_STEPS": 8,      # no re-entry for this many steps after an exit
    "RECOVERY_ATR": 1.0,      # re-entry needs close > exit close + this * ATR
    "WARMUP_LINES": 30,       # lines per asset before any entry
    "NO_ENTRY_LAST": 12,      # no new entries in the last steps
    "REV_EXIT": 0,            # reversal exit: 0 = disabled (stop-only),
                              # else consecutive sig-false lines to exit
    "SLOW_RISE": 8,           # trend filter: 0 = off, else the slow EMA
                              # must be rising over this many lines
}


def set_params(**kw):
    """Override strategy parameters (used by tune.py; the submitted bot
    runs on the module defaults above)."""
    PARAMS.update(kw)
    globals().update(kw)


# Backwards-compatible module-level names (tune.py uses set_params).
EMA_FAST_SPAN = PARAMS["EMA_FAST_SPAN"]
EMA_SLOW_SPAN = PARAMS["EMA_SLOW_SPAN"]
MOM_LOOKBACK = PARAMS["MOM_LOOKBACK"]
ATR_SPAN = PARAMS["ATR_SPAN"]
ATR_MULT = PARAMS["ATR_MULT"]
ENTRY_PCT = PARAMS["ENTRY_PCT"]
COOLDOWN_STEPS = PARAMS["COOLDOWN_STEPS"]
RECOVERY_ATR = PARAMS["RECOVERY_ATR"]
WARMUP_LINES = PARAMS["WARMUP_LINES"]
NO_ENTRY_LAST = PARAMS["NO_ENTRY_LAST"]
REV_EXIT = PARAMS["REV_EXIT"]
SLOW_RISE = PARAMS["SLOW_RISE"]

HOLD = {"action": "hold"}


def value(qty, price):
    """pBTC that qty units are worth at price (floor)."""
    return (qty * price) // QTY_PER_UNIT


def after_fee(x):
    return (x * FEE_KEEP) // 10000


class AssetState:
    """Per-asset signal state, position tracking and pending orders."""

    __slots__ = ("ema_fast", "ema_slow", "atr", "prev_close", "closes",
                 "qty", "pending", "peak", "cool_until", "exit_close",
                 "exit_atr", "n_lines", "false_run", "slow_hist")

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.atr = None
        self.prev_close = None
        self.closes = []
        self.qty = 0
        self.pending = None  # ("buy", spend, t) | ("sell", qty, t)
        self.peak = 0
        self.cool_until = -1
        self.exit_close = 0
        self.exit_atr = 0
        self.n_lines = 0
        self.false_run = 0  # consecutive sig-false lines while holding
        self.slow_hist = []  # slow EMA per line, for the trend filter

    def update_indicators(self, open_, high, low, close):
        """Update EMAs and ATR from one candle (floats; signals only)."""
        x = math.log(close)
        af = 2.0 / (EMA_FAST_SPAN + 1)
        asl = 2.0 / (EMA_SLOW_SPAN + 1)
        if self.ema_fast is None:
            self.ema_fast = x
            self.ema_slow = x
        else:
            self.ema_fast = af * x + (1.0 - af) * self.ema_fast
            self.ema_slow = asl * x + (1.0 - asl) * self.ema_slow
        if self.prev_close is None:
            tr = float(high - low)
        else:
            tr = float(max(high - low, abs(high - self.prev_close),
                           abs(low - self.prev_close)))
        aa = 2.0 / (ATR_SPAN + 1)
        self.atr = tr if self.atr is None else aa * tr + (1.0 - aa) * self.atr
        self.prev_close = close
        self.closes.append(close)
        self.slow_hist.append(self.ema_slow)
        self.n_lines += 1

    def signal(self):
        """Long signal: fast EMA above slow EMA + short momentum up.
        With SLOW_RISE set, the slow EMA itself must also be rising
        over that lookback (medium-term trend filter: keeps the bot out
        of dead-cat bounces inside a downtrend)."""
        if self.ema_fast is None or self.n_lines < WARMUP_LINES:
            return False
        if self.ema_fast <= self.ema_slow:
            return False
        if len(self.closes) <= MOM_LOOKBACK:
            return False
        if self.closes[-1] <= self.closes[-1 - MOM_LOOKBACK]:
            return False
        if SLOW_RISE > 0:
            if len(self.slow_hist) <= SLOW_RISE:
                return False
            if self.ema_slow <= self.slow_hist[-1 - SLOW_RISE]:
                return False
        return True


class Bot:
    def __init__(self):
        self.btc = START_PBTC
        self.latest = {}   # asset -> latest close (int pBTC)
        self.assets = {}   # asset -> AssetState
        self.step = -1     # current step index (0-based)
        self.last_t = None

    def equity(self):
        e = self.btc
        for asset, st in self.assets.items():
            if st.qty > 0:
                e += value(st.qty, self.latest[asset])
        return e

    def pending_buy_spend(self):
        return sum(st.pending[1] for st in self.assets.values()
                   if st.pending is not None and st.pending[0] == "buy")

    def settle(self, asset, st, t, open_):
        """Settle a pending order at this candle's open (the fill)."""
        p = st.pending
        if p is None:
            return
        st.pending = None
        if t != p[2] + STEP_MS:
            return  # no candle at the next step: rejected, nothing changed
        if p[0] == "buy":
            spend = p[1]
            qty = (after_fee(spend) * QTY_PER_UNIT) // open_
            if qty == 0:
                return  # zero-qty rejection at the fill
            self.btc -= spend
            st.qty += qty
            st.peak = self.latest[asset]
        else:  # sell
            qty = p[1]
            gross = value(qty, open_)
            self.btc += after_fee(gross)
            st.qty -= qty

    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset = c.get("asset")
        t = c.get("t")
        open_ = c.get("open")
        close = c.get("close")
        high = c.get("high")
        low = c.get("low")
        if not isinstance(asset, str):
            return HOLD
        if type(t) is not int:
            return HOLD
        for v in (open_, close, high, low):
            if not (isinstance(v, str) and v.isascii() and v.isdigit()
                    and len(v) <= 20):
                return HOLD
        o, h, l, k = int(open_), int(high), int(low), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        # Step tracking: a new t means a new step (lines arrive in order).
        if self.last_t is None or t != self.last_t:
            self.step += 1
            self.last_t = t

        st = self.assets.setdefault(asset, AssetState())
        self.latest[asset] = k
        self.settle(asset, st, t, o)
        st.update_indicators(o, h, l, k)
        sig = st.signal()

        # --- Exits (only while holding) ---
        if st.qty > 0:
            if k > st.peak:
                st.peak = k
            stop_price = st.peak - ATR_MULT * (st.atr or 0.0)
            if sig:
                st.false_run = 0
            else:
                st.false_run += 1
            rev_exit = REV_EXIT > 0 and st.false_run >= REV_EXIT
            if k < stop_price or rev_exit:
                # Trailing stop hit, or the trend reversal confirmed:
                # sell all.
                st.cool_until = self.step + COOLDOWN_STEPS
                st.exit_close = k
                st.exit_atr = st.atr or 0.0
                st.false_run = 0
                st.pending = ("sell", st.qty, t)
                return {"action": "sell", "pct": 100}
            return HOLD

        # --- Flat: the exclusion zone ends when the trend ends. ---
        if not sig:
            st.exit_close = 0
            st.exit_atr = 0
            return HOLD
        if st.pending is not None:
            return HOLD  # a fill is still settling; never stack orders
        if self.step >= TOTAL_STEPS - NO_ENTRY_LAST:
            return HOLD
        if self.step < st.cool_until:
            return HOLD
        if st.exit_close and k <= st.exit_close + RECOVERY_ATR * st.exit_atr:
            return HOLD  # still inside the exclusion zone
        e = self.equity()
        spend = (e * ENTRY_PCT) // 100
        avail = self.btc - self.pending_buy_spend()
        if spend > avail:
            pct = (avail * 100) // e if e > 0 else 0
            if pct < 20:
                return HOLD
            spend = (e * pct) // 100
        else:
            pct = ENTRY_PCT
        st.pending = ("buy", spend, t)
        return {"action": "buy", "pct": pct}


def main():
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
