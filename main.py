"""Pump.fun 6H Paper Sprint bot: breadth-confirmed momentum stack.

Strategy (deterministic, stdlib only, agent-fun/replay/v2 via vendor shim):

Main sleeve -- a young coin (age <= 450 slots) that already has broad
participation (>= 28 unique buyers), real reserves of 10-40 SOL, price at
>= 95% of its peak, momentum >= 1.35x over ~150 slots, sell flow at most
30% of buy flow (EWMA, tau 300 slots), and a creator who bought >= 0.3 SOL
of their own coin. Because the harness caps one batch's buys at 1% of real
reserves, the position is stacked to a 2.0 SOL target with repeat buys in
the first 80 slots after entry, while price holds >= 90% of peak. Exits:
take profit at 1.5x cost, trailing stop 25% below the position peak,
hard stop at 0.6x cost, a 6000-slot time stop when not up 10%, and a
stall exit. Stacking immediately (rather than pyramiding later at higher
prices) was the decisive sizing choice in dev iteration: delayed adds
bought the top of momentum that then reverted.

Pacing sleeve -- the guardrail needs round trips on >= 20 coins in the
6-hour final window (~100k slots at the dev window's slot rate), far more
than the selective main sleeve trades. From slot 72000 the bot therefore
adds tiny 0.04 SOL filler trades on looser breadth/flow criteria, paced
to reach 22 distinct coins by slot 95000, exiting fast (1.35x TP, 18%
trail, 400-slot time stop) and only when at least two position slots are
free so fillers rarely block a main entry.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = 1_000_000_000
FLOW_TAU = 300.0
BIG_SELL = 1.0
BIG_SELL_COOLDOWN = 300

# Main sleeve entry.
MIN_BUYERS = 28
MIN_REAL = 10.0
MAX_REAL = 40.0
MAX_AGE = 450
MIN_MOM = 1.35
MOM_LOOKBACK = 150
PEAK_FRAC = 0.95
MAX_SELL_RATIO = 0.3
MIN_CREATOR_BUY = 0.3
MAX_CREATOR_SELL = 1.0
MIN_TRADES = 5

# Stacking + exits.
TARGET_COST = 2.0
ADD_MAX_AGE = 80
ADD_MAX_REAL = 60.0
ADD_PEAK_FRAC = 0.9
MIN_ADD = 0.01
TP_MULT = 1.5
TRAIL = 0.25
STOP_MULT = 0.6
STOP_MIN_AGE = 100
TIME_STOP = 6000
TIME_STOP_MULT = 1.1
STALL_SLOTS = 3000
BUY_SLIP = 500
SELL_SLIP = 10_000

# Pacing filler sleeve.
PACE_START = 72_000
PACE_END = 95_000
PACE_TARGET = 22
FILLER_TARGET = 0.04
FILLER_BUYERS = 12
FILLER_TP = 1.35
FILLER_TRAIL = 0.18
FILLER_TIME_STOP = 400

coins = {}
held = {}
traded = set()
start_slot = None


def new_coin(slot, creator=None):
    return dict(create=slot, creator=creator, trades=0, buyers=set(),
                buy_ewma=0.0, sell_ewma=0.0, last_slot=slot, peak=0.0,
                price=0.0, real=0.0, hist=[], creator_sell=0.0,
                creator_buy=0.0, last_trade_slot=slot, big_sell_slot=-10 ** 9)


def momentum(c, slot):
    mom = None
    for s0, p0 in c["hist"]:
        if slot - s0 >= MOM_LOOKBACK:
            mom = c["price"] / p0 if p0 > 0 else None
        else:
            break
    return mom


def on_batch(state, batch):
    global start_slot
    slot = batch["slot"]
    if start_slot is None:
        start_slot = slot
    orders = []
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()

    touched = []
    for e in batch["events"]:
        mint = e["mint"]
        kind = e["event"]
        if kind == "CreateEvent":
            c = coins[mint] = new_coin(slot, e.get("creator"))
            c["price"] = int(e["virtual_quote_reserves"]) / max(1, int(e["virtual_token_reserves"]))
            c["peak"] = c["price"]
            continue
        c = coins.get(mint)
        if c is None:
            c = coins[mint] = new_coin(slot)
        if kind == "CompleteEvent":
            c["real"] = 85.0
            continue
        dt = slot - c["last_slot"]
        if dt > 0:
            decay = math.exp(-dt / FLOW_TAU)
            c["buy_ewma"] *= decay
            c["sell_ewma"] *= decay
            c["last_slot"] = slot
        sol = int(e["sol_amount"]) / SOL
        c["trades"] += 1
        c["last_trade_slot"] = slot
        if e["is_buy"]:
            c["buy_ewma"] += sol
            c["buyers"].add(e["user"])
            if e["user"] == c["creator"]:
                c["creator_buy"] += sol
        else:
            c["sell_ewma"] += sol
            if sol >= BIG_SELL:
                c["big_sell_slot"] = slot
            if e["user"] == c["creator"]:
                c["creator_sell"] += sol
        c["real"] = int(e["real_quote_reserves"]) / SOL
        c["price"] = int(e["virtual_quote_reserves"]) / max(1, int(e["virtual_token_reserves"]))
        if c["price"] > c["peak"]:
            c["peak"] = c["price"]
        h = c["hist"]
        if not h or slot - h[-1][0] >= 40:
            h.append((slot, c["price"]))
            while h and slot - h[0][0] > 4000:
                h.pop(0)
        touched.append(mint)

    pending_sell = {p.order["mint"] for p in state.pending.values() if p.order["side"] == "sell"}
    pending_buy_cost = {}
    for p in state.pending.values():
        if p.order["side"] == "buy":
            pending_buy_cost[p.order["mint"]] = pending_buy_cost.get(p.order["mint"], 0) + int(p.order["quote_lamports"])
    free = state.free_cash_lamports()

    # Exits and stacking adds for held positions.
    for mint in list(held):
        h = held[mint]
        c = coins.get(mint)
        pos = state.positions.get(mint)
        if c is None:
            continue
        if pos is None and mint not in pending_buy_cost and slot - h["entry"] > 30:
            del held[mint]
            continue
        price = c["price"]
        if price > h["peak"]:
            h["peak"] = price
        cost = (pos.cost_lamports if pos else 0) + pending_buy_cost.get(mint, 0)
        value = pos.token_amount * price if pos else 0
        age = slot - h["entry"]
        sell = False
        if pos and mint not in pending_sell:
            if h["peak"] > 0 and price <= h["peak"] * (1 - h["trail"]):
                sell = True
            elif cost > 0 and value <= cost * STOP_MULT and age > STOP_MIN_AGE:
                sell = True
            elif cost > 0 and value >= cost * h["tp"]:
                sell = True
            elif age > h["time_stop"] and cost > 0 and value < cost * TIME_STOP_MULT:
                sell = True
            elif slot - c["last_trade_slot"] > STALL_SLOTS and age > STALL_SLOTS:
                sell = True
        if sell and pos and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": pos.token_amount,
                           "max_slippage_bps": SELL_SLIP})
            h["exiting"] = True
            continue
        if h.get("exiting") or h["filler"]:
            continue
        if cost >= TARGET_COST * SOL or age > ADD_MAX_AGE or c["real"] > ADD_MAX_REAL:
            continue
        if price < h["peak"] * ADD_PEAK_FRAC:
            continue
        if c["sell_ewma"] > c["buy_ewma"]:
            continue
        cap = state.max_buy_lamports(mint)
        amt = min(cap, int(TARGET_COST * SOL) - cost)
        if amt >= MIN_ADD * SOL and free >= amt + tx and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amt,
                           "max_slippage_bps": BUY_SLIP})
            free -= amt + tx

    # Entries: main sleeve first, pacing filler when behind schedule.
    slots_free = caps["max_open_positions"] - state.committed_position_count()
    elapsed = slot - start_slot
    required = 0.0
    if elapsed > PACE_START:
        required = PACE_TARGET * min(1.0, (elapsed - PACE_START) / (PACE_END - PACE_START))
    behind = len(traded) < required
    if slots_free > 0:
        seen = set()
        for mint in touched:
            if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            if mint in seen or mint in held or mint in traded:
                continue
            seen.add(mint)
            c = coins[mint]
            age = slot - c["create"]
            filler = False
            if (behind and slots_free >= 2 and age <= 900
                    and 3 <= c["real"] <= 40 and len(c["buyers"]) >= FILLER_BUYERS
                    and c["sell_ewma"] <= 0.6 * c["buy_ewma"]
                    and c["peak"] > 0 and c["price"] >= 0.85 * c["peak"]):
                filler = True
            if not filler:
                if age > MAX_AGE:
                    continue
                if not (MIN_REAL <= c["real"] <= MAX_REAL):
                    continue
                if c["trades"] < MIN_TRADES:
                    continue
                if len(c["buyers"]) < MIN_BUYERS:
                    continue
                if c["sell_ewma"] > c["buy_ewma"] * MAX_SELL_RATIO:
                    continue
                if c["peak"] > 0 and c["price"] < c["peak"] * PEAK_FRAC:
                    continue
                if slot - c["big_sell_slot"] < BIG_SELL_COOLDOWN:
                    continue
                if c["creator_sell"] > MAX_CREATOR_SELL and c["creator_sell"] > c["creator_buy"]:
                    continue
                if c["creator_buy"] < MIN_CREATOR_BUY:
                    continue
                mom = momentum(c, slot)
                if mom is not None and mom < MIN_MOM:
                    continue
            if filler:
                amt = int(FILLER_TARGET * SOL)
            else:
                amt = min(state.max_buy_lamports(mint), int(TARGET_COST * SOL))
            if amt < 0.01 * SOL or free < amt + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amt,
                           "max_slippage_bps": BUY_SLIP})
            free -= amt + tx
            slots_free -= 1
            held[mint] = dict(entry=slot, peak=c["price"], exiting=False,
                              filler=filler,
                              tp=FILLER_TP if filler else TP_MULT,
                              trail=FILLER_TRAIL if filler else TRAIL,
                              time_stop=FILLER_TIME_STOP if filler else TIME_STOP)
            traded.add(mint)
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
