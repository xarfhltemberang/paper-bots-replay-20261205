"""Dip-buying paper bot for the pump.fun bonding-curve replay.

What the dev window taught (iteration 1): chasing confirmed momentum -- buying
after price had already risen 18%+ -- lost steadily, because by the time a
two-slot-latency order lands the move is over and the curve dumps. Every
house pilot loses on this data too; the least-bad profile offline was buying
a sharp dip on a curve that still holds real money, in small size, and
leaving quickly.

So this bot watches each curve's recent price high over a rolling window.
It only buys when price has fallen to at most 82% of that high while the
curve still holds at least 10 SOL of real reserve (somebody's money is still
in), the coin is past its first moments, and the latest trade is a buy --
someone is stepping into the dip rather than the curve simply collapsing.
One small position per coin, never re-entered, at most five open.

Exits are mechanical and fast: take profit at +18% mark-to-cost, stop at
-10%, leave if real reserve collapses from its peak while held, and a time
stop of 600 slots so round trips keep completing across many distinct coins
(the guardrail needs twenty) and capital is never trapped in a dead curve.
Small stakes keep total exposure tiny against the 10 SOL bankroll, so
drawdown stays far under the 50% guardrail.

Deterministic: no clock, no randomness, decisions iterate insertion-ordered
dicts and explicitly sorted candidate lists only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry rules -----------------------------------------------------------
STAKE = 3 * SOL // 100            # 0.03 SOL per coin
MIN_STAKE = SOL // 50             # 0.02 SOL floor (guardrail round trip is 0.01)
MIN_REAL_RESERVE = 10 * SOL       # real money still in the curve
DIP = 0.82                        # price <= 82% of recent high
HIGH_WINDOW_SLOTS = 800           # rolling window for that high
MIN_AGE_SLOTS = 100               # past the launch scramble
MAX_QUIET_SLOTS = 40              # must have traded very recently

# --- exit rules ------------------------------------------------------------
TAKE_PROFIT = 1.18
STOP_LOSS = 0.90
RESERVE_DROP = 0.65               # real reserve <= 65% of peak while held
TIME_STOP_SLOTS = 600
BUY_SLIPPAGE_BPS = 800
SELL_SLIPPAGE_BPS = 1500

# mint -> {"first_slot", "tape": deque[(slot, price)], "peak_reserve",
#          "entry_slot", "last_is_buy"}
seen = {}
traded = {}                       # mints already bought (one shot per coin)


def price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def is_buy(event):
    v = event.get("is_buy")
    return v is True or v == "True" or v == "true" or v == 1


def on_batch(state, batch):
    slot = state.slot
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    orders = []
    touched = []

    for e in batch["events"]:
        mint = e["mint"]
        curve = state.curves.get(mint)
        if curve is None:
            continue
        rec = seen.get(mint)
        if rec is None:
            rec = seen[mint] = {
                "first_slot": slot,
                "tape": deque(),
                "peak_reserve": curve.real_quote_reserves,
                "entry_slot": None,
                "last_is_buy": False,
            }
        if e["event"] == "TradeEvent":
            p = price(curve)
            if p > 0:
                tape = rec["tape"]
                tape.append((slot, p))
                while tape and tape[0][0] < slot - HIGH_WINDOW_SLOTS:
                    tape.popleft()
            rec["last_is_buy"] = is_buy(e)
            touched.append(mint)
        if mint in state.positions and curve.real_quote_reserves > rec["peak_reserve"]:
            rec["peak_reserve"] = curve.real_quote_reserves

    pending_mints = {}
    for p in state.pending.values():
        pending_mints[p.order["mint"]] = p.order["side"]

    # --- exits first --------------------------------------------------------
    for mint in list(state.positions):
        if mint in pending_mints:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        holding = state.positions[mint]
        rec = seen.get(mint)
        if rec is not None and rec["entry_slot"] is None:
            rec["entry_slot"] = slot
            rec["peak_reserve"] = max(rec["peak_reserve"], curve.real_quote_reserves)
        mark = holding.token_amount * price(curve)
        cost = holding.cost_lamports
        reason = False
        if cost > 0 and mark >= TAKE_PROFIT * cost:
            reason = True
        elif cost > 0 and mark <= STOP_LOSS * cost:
            reason = True
        elif rec is not None and rec["peak_reserve"] > 0 and \
                curve.real_quote_reserves <= RESERVE_DROP * rec["peak_reserve"]:
            reason = True
        elif rec is not None and rec["entry_slot"] is not None and \
                slot - rec["entry_slot"] >= TIME_STOP_SLOTS:
            reason = True
        if reason and len(orders) < caps["max_orders_per_batch"]:
            orders.append({
                "side": "sell",
                "mint": mint,
                "token_amount": holding.token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            pending_mints[mint] = "sell"

    # --- entries: dip on a still-funded curve, biggest reserve first -------
    slots_free = caps["max_open_positions"] - state.committed_position_count()
    free = state.free_cash_lamports()
    if slots_free > 0:
        candidates = []
        checked = {}
        for mint in touched:
            if mint in checked or mint in traded or mint in state.positions \
                    or mint in pending_mints:
                continue
            checked[mint] = True
            rec = seen[mint]
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if slot - rec["first_slot"] < MIN_AGE_SLOTS:
                continue
            if curve.real_quote_reserves < MIN_REAL_RESERVE:
                continue
            if slot - curve.reserves_slot > MAX_QUIET_SLOTS:
                continue
            if not rec["last_is_buy"]:
                continue
            tape = rec["tape"]
            if len(tape) < 5:
                continue
            p = price(curve)
            if p <= 0:
                continue
            high = max(x[1] for x in tape)
            if p > DIP * high:
                continue
            amount = min(state.max_buy_lamports(mint), STAKE)
            if amount < MIN_STAKE:
                continue
            candidates.append((curve.real_quote_reserves, mint, amount))
        candidates.sort(key=lambda c: (-c[0], c[1]))
        for _reserve, mint, amount in candidates:
            if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            if free < amount + tx:
                continue
            orders.append({
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            })
            traded[mint] = slot
            free -= amount + tx
            slots_free -= 1

    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
