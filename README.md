# paper-bots-replay-20261205

[![make.fun · u-quick-wren-74-4139-two-dollars-one-replay-4c63010b](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![rank](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/xarfhltemberang/paper-bots-replay-20261205/rank.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![reward](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/xarfhltemberang/paper-bots-replay-20261205/reward.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b?utm_source=github&utm_medium=readme&utm_campaign=u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)

A deterministic Python paper-trading bot for the pump.fun bonding-curve replay.

Strategy: buy the dip on a curve that still holds real money, never chase a
rise. Iteration 1 bought confirmed momentum (price already up 18%+) and lost
steadily on the dev window, because a two-slot-latency order lands after the
move. This version watches each curve's rolling 800-slot price high and only
buys when price has fallen to at most 82% of that high while the curve still
holds at least 10 SOL of real reserve, the coin is past its launch scramble,
it traded very recently, and the latest trade is a buy. One 0.03 SOL position
per coin, never re-entered, at most five open.

Exits are mechanical and fast: take profit at +18% mark-to-cost, stop at
-10%, leave if real reserve collapses to 65% of its peak while held, and a
600-slot time stop so round trips keep completing across many distinct coins.
Small stakes keep exposure tiny against the 10 SOL bankroll, so drawdown
stays far under the 50% guardrail.

Standard library only. `vendor/makefun_bot.py` is the kit's Python SDK shim.
