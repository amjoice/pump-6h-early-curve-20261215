"""Selective early-curve bot for the pump.fun 6H paper-trading replay.

What the dev window taught, after several graded iterations: chasing a coin
that has already printed a huge buy is negative expectancy once the two-slot
latency and the roughly 1.25% curve fee on each side are paid, and so is
buying every coin that crosses a reserve threshold. The entries that held up
across independent six-hour slices of the dev data were narrow ones: a very
young coin (under about 150 slots old) whose curve already holds 12-15 SOL
of real reserves, driven by at most two distinct buyers in the recent
window. That shape is one committed buyer pushing a fresh curve into
graduation territory before a crowd arrives. Those get the maximum stake
the harness allows (1% of real reserves), a wide take-profit, a trailing
stop once up 20%, and a hard stop-loss.

Everything else is breadth at minimum size: 0.01 SOL filler entries on
coins holding 10-30 SOL with buy flow dominating sell flow, at most two at
a time, and only until 28 distinct coins have been bought. That keeps the
20-coin round-trip guardrail comfortably met in a six-hour window without
letting filler losses compound for the whole run.

Every decision is a pure function of the batches seen: no clock, no random,
no environment, no network.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Tier A: the selective early-curve entry.
A_REAL_LO = 12 * SOL
A_REAL_HI = 15 * SOL
A_MAX_AGE_SLOTS = 150
A_MAX_BUYERS = 2
A_TAKE_PROFIT = 0.70
A_STOP_LOSS = -0.18
A_TRAIL_ARM = 0.20
A_TRAIL_DROP = -0.12
A_MAX_HOLD_SLOTS = 8000

# Tier B: minimum-size breadth until enough distinct coins are bought.
B_REAL_LO = 10 * SOL
B_REAL_HI = 30 * SOL
B_STAKE = SOL // 100  # 0.01 SOL, the round-trip guardrail minimum
B_MAX_AGE_SLOTS = 20000
B_MAX_SELL_RATIO = 0.6
B_TAKE_PROFIT = 0.10
B_STOP_LOSS = -0.18
B_MAX_HOLD_SLOTS = 750
B_MAX_CONCURRENT = 2
B_UNTIL_DISTINCT = 28

LOOKBACK_SLOTS = 750
SLIPPAGE_BPS = 2500

# Per-mint rolling trade history: (slot, quote_lamports, is_buy, user).
history = {}
# Mints we have already sent a buy for; never re-enter the same coin.
traded = set()
# Mints whose buy actually filled (distinct-coin guardrail counting).
filled = set()
# Entry bookkeeping by mint: dict(tier, entry_slot, peak_value_ratio).
entries = {}


def _price(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def _flow(mint, slot):
    """Buy/sell quote volume and distinct buyers over the lookback window."""
    buy_vol = 0
    sell_vol = 0
    buyers = set()
    for t_slot, quote, is_buy, user in history.get(mint, ()):
        if t_slot < slot - LOOKBACK_SLOTS:
            continue
        if is_buy:
            buy_vol += quote
            buyers.add(user)
        else:
            sell_vol += quote
    return buy_vol, sell_vol, len(buyers)


def _record(state, batch):
    slot = batch["slot"]
    for fill in batch["fills"]:
        if fill.get("side") == "buy" and fill.get("status") == "filled":
            filled.add(fill["mint"])
    for event in batch["events"]:
        mint = event["mint"]
        if event["event"] == "CreateEvent":
            history.setdefault(mint, deque())
        elif event["event"] == "TradeEvent":
            hist = history.setdefault(mint, deque())
            quote = int(event.get("quote_amount") or event.get("sol_amount") or 0)
            hist.append((slot, quote, bool(event.get("is_buy")), event.get("user")))
            while hist and hist[0][0] < slot - LOOKBACK_SLOTS:
                hist.popleft()


def _exit_orders(state, batch):
    slot = batch["slot"]
    orders = []
    pending_sells = {
        p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"
    }
    for mint, holding in list(state.positions.items()):
        if mint in pending_sells:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete or holding.cost_lamports <= 0:
            continue
        info = entries.setdefault(mint, {"tier": "A", "entry_slot": slot, "peak": 0.0})
        ratio = holding.token_amount * _price(curve) / holding.cost_lamports - 1.0
        info["peak"] = max(info["peak"], ratio)
        if info["tier"] == "A":
            take, stop, max_hold = A_TAKE_PROFIT, A_STOP_LOSS, A_MAX_HOLD_SLOTS
            trailing = info["peak"] >= A_TRAIL_ARM and ratio <= info["peak"] + A_TRAIL_DROP
        else:
            take, stop, max_hold = B_TAKE_PROFIT, B_STOP_LOSS, B_MAX_HOLD_SLOTS
            trailing = False
        if ratio >= take or ratio <= stop or trailing or slot - info["entry_slot"] >= max_hold:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": holding.token_amount,
                    "max_slippage_bps": SLIPPAGE_BPS,
                }
            )
    return orders


def _entry_orders(state, batch, already_ordered):
    slot = batch["slot"]
    caps = state.hello["caps"]
    orders = []
    committed = state.committed_position_count() + already_ordered
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    pending_buys = {
        p.order["mint"] for p in state.pending.values() if p.order["side"] == "buy"
    }
    filler_open = sum(1 for i in entries.values() if i["tier"] == "B")
    seen = []
    for event in batch["events"]:
        if event["event"] == "TradeEvent" and event.get("is_buy"):
            mint = event["mint"]
            if mint not in seen:
                seen.append(mint)
    candidates = []
    for mint in seen:
        curve = state.curves.get(mint)
        if curve is not None and not curve.complete:
            candidates.append((curve.real_quote_reserves, mint))
    candidates.sort(reverse=True)
    for real, mint in candidates:
        if committed >= caps["max_open_positions"]:
            break
        if len(orders) + already_ordered >= caps["max_orders_per_batch"]:
            break
        if mint in traded or mint in state.positions or mint in pending_buys:
            continue
        curve = state.curves[mint]
        age = slot - curve.created_slot if curve.created_slot is not None else 10**9
        buy_vol, sell_vol, buyers = _flow(mint, slot)
        if A_REAL_LO <= real <= A_REAL_HI and age <= A_MAX_AGE_SLOTS and buyers <= A_MAX_BUYERS:
            tier = "A"
            amount = state.max_buy_lamports(mint) * 95 // 100
        elif (
            B_REAL_LO <= real <= B_REAL_HI
            and age <= B_MAX_AGE_SLOTS
            and filler_open < B_MAX_CONCURRENT
            and len(filled) + len(pending_buys) < B_UNTIL_DISTINCT
            and buy_vol > 0
            and sell_vol <= buy_vol * B_MAX_SELL_RATIO
        ):
            tier = "B"
            amount = min(B_STAKE, state.max_buy_lamports(mint) * 95 // 100)
        else:
            continue
        if amount < SOL // 100 or free < amount + tx:
            continue
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": SLIPPAGE_BPS,
            }
        )
        traded.add(mint)
        entries[mint] = {"tier": tier, "entry_slot": slot, "peak": 0.0}
        if tier == "B":
            filler_open += 1
        committed += 1
        free -= amount + tx
    return orders


def on_batch(state, batch):
    _record(state, batch)
    pending_mints = {p.order["mint"] for p in state.pending.values()}
    for mint in list(entries):
        if mint not in state.positions and mint not in pending_mints:
            del entries[mint]
    exits = _exit_orders(state, batch)
    return exits + _entry_orders(state, batch, len(exits))


if __name__ == "__main__":
    makefun_bot.run(on_batch)
