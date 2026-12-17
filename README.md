# Breadth-Confirmed Momentum Stack — Pump.fun 6H Paper Sprint

[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/shincanx/pump17-1318a/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/shincanx/pump17-1318a/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

Entry for the [make.fun bounty](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
"Pump.fun 6H Paper Sprint (Dec 17)": a deterministic, stdlib-only Python bot
for the `pumpfun-replay/v2` harness (10 SOL paper, max 5 open positions,
orders capped at 1% of a coin's real reserves per batch).

## Strategy

**Main sleeve — breadth-confirmed momentum, stacked immediately.**
A coin qualifies when it is young (age ≤ 450 slots), already has broad
participation (≥ 28 unique buyers), real reserves of 10–40 SOL, price at
≥ 95% of its peak, momentum ≥ 1.35× over ~150 slots, sell flow at most 30%
of buy flow (EWMA), and a creator who bought ≥ 0.3 SOL of their own coin.
Because one batch's buys are capped at 1% of real reserves, the position is
stacked to a 2.0 SOL target with repeat buys in the first 80 slots after
entry while price holds ≥ 90% of peak. Dev iteration showed delayed
pyramiding (adding later at higher prices) consistently destroyed returns,
while immediate stacking at the entry price scaled the edge. Exits: take
profit at 1.5× cost, 25% trailing stop from the position peak, 0.6× hard
stop, 6000-slot time stop when not up 10%, and a stall exit. The 1.5× take
profit matters: in this market the dump often arrives in a single batch, so
harvesting at 1.5× beat holding for 1.6×+ by a wide margin on dev
(+5.54 vs +0.84 SOL), with 1.45×/1.55× also strongly positive
(+4.21 / +3.84 SOL), so the level is a plateau, not a knife edge.

**Pacing sleeve — guardrail round trips.**
Qualification needs round trips on ≥ 20 coins, far more than the selective
main sleeve trades in 6 hours. From slot 72000 the bot adds tiny 0.04 SOL
filler trades on looser breadth/flow criteria, paced to reach 22 distinct
coins by slot 95000, exiting fast (1.35× TP, 18% trail, 400-slot time stop)
and only when at least two position slots are free.

## Dev metrics (kit grade-local, process driver)

| Variant | Net PnL (SOL) | Max DD | Fills | Coins |
|---|---|---|---|---|
| Final (TP 1.5×, target 2.0) | **+5.539** | 14.7% | 160 | 33 |
| TP 1.45× | +4.209 | 14.8% | 160 | 33 |
| TP 1.55× | +3.840 | 34.3% | 160 | 33 |
| TP 1.6× | +0.844 | 46.6% | 160 | 33 |
| Target 1.5 SOL | +4.173 | 11.5% | 137 | 33 |
| Target 2.5 SOL | +3.898 | 41.5% | 178 | 33 |

Reference points given for this entry: our previous entry scored +1.037 SOL
on dev and the rank-10 (paid-zone) dev score was +4.283 SOL; the final
variant's +5.539 SOL dev score clears both, with drawdown well under the
50% guardrail. Dev is one window, so this is not a forecast for the final
6-hour window.

## Layout

- `main.py` — the bot (entrypoint, stdlib only)
- `vendor/makefun_bot.py` — the kit's Python protocol shim, unmodified
- `prompt.txt` — the task specification this entry was built from
- `LICENSE` — MIT
