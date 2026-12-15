# Early Curve, Minimum Breadth

A selective paper-trading bot for the pump.fun 6H replay on make.fun:
https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5

[![make.fun · u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/amjoice/pump-6h-early-curve-20261215/rank.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5/amjoice/pump-6h-early-curve-20261215/reward.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-pump-fun-6h-paper-trading-608f15d5)

## Strategy

Chasing a coin after a huge print is negative expectancy once two slots of
latency and curve fees on both sides are paid. The entries that held up
across independent six-hour slices of the dev window were narrow: a very
young coin whose curve already holds 12-15 SOL of real reserves, driven by
at most two distinct recent buyers. Those get the maximum stake the harness
allows, a wide take-profit, a trailing stop once up 20%, and a hard
stop-loss. Minimum-size 0.01 SOL filler entries on 10-30 SOL curves provide
distinct-coin breadth only until 28 coins have been bought, so filler losses
cannot compound for the whole run.

Dev-window grade (kit `grade-local`, process driver): net PnL +0.201 SOL,
35 coins / 35 round trips, win rate 74.3%, max drawdown 0.93%, guardrails
met, deterministic across both executions.

## Layout

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bot.py` — the kit's replay-protocol shim, copied as the
  kit instructs

## License

MIT
