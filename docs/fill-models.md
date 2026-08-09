---
title: Fill models — queue position, latency, and the spread between the bounds
date: 2026-08-09
status: living
related: [D-095, SPEC-6, SPEC-12, Track-X]
---

# Fill models

## The problem in one paragraph

Until Track X the Arena's Engine answered "did my order fill?" with "yes" —
every order, every time, at the instant it was submitted. For a market order
that is defensible. For a passive limit order it is the most flattering
assumption a backtest can make, and worse, it is **invisible**: the equity
curve of a strategy that would never have been filled looks exactly like the
curve of one that would. D-095 named this the largest standing debt in the
project and pointed at `hftbacktest`'s answer — model the *queue*, and model
feed and order latency separately. This is that answer, implemented once in
`arena/` and shared with live execution, per SPEC §6.

## The three models

| Model | What it assumes | Use |
|---|---|---|
| `ImmediateFillModel` | Everything fills, in full, at submission. No latency, no book. | The **default**, and the legacy behavior. Every pre-Track-X Arena result was produced under it; keeping it is what makes those results still comparable. |
| `TouchFillModel` | Latency and book are real, but there is no queue: a resting limit order fills in full the first time a trade prints at or through its price. | The **optimistic bound** — what a naive backtester reports. |
| `QueueFillModel` | The same, plus: an order at price P joins behind the size already visible at P and fills only once that size is consumed. | The **conservative bound**. |

`TouchFillModel` and `QueueFillModel` differ in exactly two methods — how
much size sits in front of a joining order, and how much of a trade at our
level reaches us. Everything else (latency, admission, market orders,
marketable limits, trade-throughs) is shared code. That is deliberate: if
they differed in anything else, the gap between them would not isolate the
fill assumption.

## Read the spread, not either number

Neither bound is the truth. The optimistic one says what you get if you are
always first in the queue; the conservative one says what you get if you are
always last and nobody in front of you ever gives up. The real strategy is
somewhere between, and **the width of that interval is the output**: it
bounds how much of a backtest's P&L is a fill assumption rather than an edge.

```python
from arena.spread import run_fill_spread
from arena.latency import LatencyModel

spread = run_fill_spread(
    events,
    strategy_factory,          # a FACTORY: each run needs its own instance
    cost_model,
    latency=LatencyModel.from_millis(feed_ms=5, order_ms=15),
)
print(spread.summary())
mlflow.log_metrics(spread.as_dict())
```

* `pnl_spread` — P&L riding on the fill assumption alone.
* `pnl_retained` — share of the optimistic result that survives being
  pessimistic about fills. `None` when the optimistic run made nothing (the
  ratio is undefined, and reporting 0.0 there would read as a catastrophe on
  a run that simply did nothing).
* `fill_rate_spread` — how many of the naive model's fills the queue model
  refuses.

Two strategies with identical optimistic Sharpe are **not** equally
believable if one keeps its P&L under the queue model and the other loses all
of it. The second was never trading a signal; it was trading a queue position
it had assumed rather than earned. A narrow spread is information too — it
says the result is robust to the fill assumption.

This is a **bound, not an estimate**. Nothing here is calibrated against real
fills, because there are none yet (D-095: every cost parameter in this
project is still a documented guess). The spread reports the width of our
ignorance, which is the honest thing to publish while it stays unmeasured,
and the quantity that should shrink and be checked once live fills exist
(SPEC §12).

## Queue arithmetic

A resting BUY at P (a bid) starts with `queue_ahead` = the visible size at P.
Then:

* a trade at P (taker **sell**) first consumes `queue_ahead`; only the volume
  left over after the queue is exhausted fills us, up to our remaining size;
* a trade strictly *below* P means the market traded through our level —
  price-time priority says everything at P and better was consumed first, so
  we are filled in full;
* a trade above P does not touch us.

Sells mirror this exactly. The taker side is checked as well as the price
(only taker sells consume bids), which is both more correct and strictly more
conservative than matching on price alone.

Our own earlier orders at a level are added to `queue_ahead` by hand, because
the recorded feed never saw them. Without that, a strategy quoting one level
ten times would have all ten fill off a print that could only fill the first.

## The one real judgment call: cancellations

When the size at our level drops by more than the volume we watched trade
there, someone cancelled. Whether that helps us depends on whether they were
*in front of* us — and an L2 feed cannot tell us, because it never carried
per-order identity.

`cancel_ahead_fraction` names the assumption instead of burying it:

* **`0.0` (default)** — every cancellation is assumed to have been behind us.
  Only trades ever advance our queue. The strictest reading, and the default
  because an unjustified assumption should cost P&L in the backtest, not earn
  it.
* `1.0` — every cancellation was ahead of us.
* In between — interpolate.

Note what is deliberately **absent**: the queue is never clamped down to the
level's current visible size. Such a clamp looks like a harmless sanity check
and is in fact `cancel_ahead_fraction = 1.0` applied without being asked for.

## Latency: two delays, not one

* **Feed latency** — how long after `known_ts` the strategy actually sees the
  event. The recorded `known_ts` is when the *recorder* received it; a live
  strategy sits further downstream. Feed latency makes the strategy act on
  stale information.
* **Order latency** — how long after the decision the order reaches the
  matching engine. It makes the market move before the order lands.

They are configured separately because collapsing them loses the distinction
that matters when you go to *fix* a latency problem: a co-located strategy
with a slow feed handler and a remote one with a fast handler have the same
round trip and completely different remedies.

An order responding to an event stamped `known_ts` arrives at
`known_ts + feed + order`. It cannot fill against anything earlier, and a
passive order joins the queue behind the book **as it stood at arrival**, not
as it stood when the strategy decided. Latency only ever pushes an
interaction later — no setting lets an order touch an event it could not have
reached, which is why the two-timestamp rule is untouched by any of this.

## Book reconstruction and the one-tick lag

`arena.book.BookTracker` rebuilds L2 depth from the book channel. Rows sharing
a `known_ts` for one asset form one **tick**, and a tick replaces the previous
tick's levels wholesale — the same convention `arena.pricing` already uses,
because the recorded channel carries per-tick level snapshots rather than a
strictly incremental delta feed.

Consequence, stated so nobody mistakes it for a bug: the committed book lags
the stream by at most one open tick. `best_bid`/`best_ask`/`levels` report the
last *complete* tick, never a half-assembled one. Since the stream is globally
`known_ts`-sorted, any event at a later timestamp proves the open tick is
finished, so the lag closes on the very next timestamp. **Information is
recognised late, never early.**

The one exception is `size_at(..., include_open=True)`, used by the queue
model to size a joining order's queue. Asking about one specific price in the
open tick is not a peek at incomplete information — every row of that tick has
already been delivered at a `known_ts` no later than now. The default stays
`False` because a *partial* tick is a bad picture of the book as a whole.

## Do not evaluate the spread on `tools/synth_market_data`

Measured on 2026-08-09: a passive strategy joining the best bid over 400
periods of generated book + trades produces a spread of **exactly zero**, and
that is a fact about the fixture, not about the model.

The generator walks the book mid and the trade price as two *independent*
random walks, so they drift apart and the print is almost always outside the
current book rather than at its touch. 100% of fills there are
trade-throughs, which both models fill in full by construction — even though
the queue is genuinely non-trivial (a mean of 2.7 units in front of a
half-unit order).

Real recorded books, where trades cluster at the touch, are where the queue
binds. `tests/arena/test_fills.py` records this as an explicit test so a
future session that runs the spread on generated data, sees `0.00`, and
concludes the queue model does nothing has something to read first.

## Known limitations, stated rather than hidden

* **Maker fees are not charged on limit fills.** The SPEC §6 aggregate cost
  model bundles spread-crossing into its bps, and charging a maker for
  crossing a spread it just earned would double-count in the wrong direction.
  So the cost model's estimate is *recorded* on the fill (`bps_expected`) but
  not applied to the price; what the fill actually cost is measured instead
  (`bps_realized`, against the reference price at execution). Splitting a
  fee-only component out of the aggregate is a change to `costs/`, which
  Track X does not own. Passive P&L from these models is pre-fee, and the gap
  is a fixed per-notional haircut, not a fill-model artifact.
* **Marketable limit orders fill at their own limit price**, not at the better
  resting quote. Conservative, and simple. Depth-walking taker slippage is the
  `costs/` L2-walk model's job, reached through the injected cost model on
  MARKET orders.
* **Fill-notification latency is not modelled.** Within one event the Engine
  settles resting orders before calling the strategy, so the strategy sees a
  portfolio including fills caused by that very event. Standard backtest
  convention, mildly optimistic; `arena.latency` covers the two delays that
  change *whether* an order fills at all, which is the question this track was
  opened on.
* **A level falling out of the top-N publishes as a full cancellation.** With
  the default `cancel_ahead_fraction = 0.0` this has no effect at all; at
  higher settings it is optimistic. One more reason the default is the strict
  one.

## Placing a passive order

A passive strategy has to know where the touch is, so `EventContext` carries
a read-only `book` view (`arena.book.BookView`): `best_bid`, `best_ask`,
`size_at`, `levels`, `spread`, all as of the last complete tick.

```python
def strategy(ctx):
    bid = ctx.book.best_bid("BTC-USDT-PERP")
    if bid is None:
        return []
    return [Order(asset="BTC-USDT-PERP", side=Side.BUY, size=0.5,
                  known_ts=ctx.known_ts, order_type=OrderType.LIMIT,
                  limit_price=bid)]
```

It is a *view*, not the tracker: no `observe`, no `flush`, no
`include_open`. The first two would let a strategy desequence the book the
fill model is reading; the third is a fill-model concern. The sealed-surface
argument from D-069 is unchanged — every value reachable through it was
written by an already-delivered event, and
`tests/arena/test_lookahead_engine.py` asserts both the exact field set of
`EventContext` and the absence of mutators on the view.

## One shared implementation (SPEC §6)

There is no Arena-only shortcut here. The fill models take an order, a book, a
clock and a cost model, and hold no reference to the backtest loop, to
historical dataframes, or to anything a live execution path could not supply
tick-by-tick. `tests/arena/test_shared_execution_path.py` enforces this by
driving the models the way a live order router would — a loop that receives
one event at a time and holds nothing else — and asserting it reproduces the
Engine's fills exactly. A fill assumption that only exists in the backtest is
a fill assumption nobody ever reconciles against reality.
