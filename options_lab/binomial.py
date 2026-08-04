"""Cox-Ross-Rubinstein binomial tree pricer, European and American exercise (SPEC §14).

Own implementation of the CRR (1979) recombining tree, vectorized per layer
with numpy. delta/gamma/theta are read directly off one tree's early layers
(Hull's node technique, see ``_run_tree``); vega/rho are finite-difference
bumps across separate trees, since only those parameters change u/d/p.
"""
from __future__ import annotations

import numpy as np

from .types import ExerciseStyle, Greeks, OptionSpec, OptionType

DEFAULT_STEPS = 400


def _payoff(spot: np.ndarray, strike: float, option_type: OptionType) -> np.ndarray:
    if option_type is OptionType.CALL:
        return np.maximum(spot - strike, 0.0)
    return np.maximum(strike - spot, 0.0)


def _run_tree(
    spec: OptionSpec, steps: int, exercise: ExerciseStyle
) -> tuple[float, np.ndarray, np.ndarray, float, float, float]:
    """Backward-induct the CRR tree, keeping the layer-1 and layer-2 node values.

    Returns ``(price, layer1_values, layer2_values, dt, u, d)``. The saved
    layers let ``greeks()`` read delta/gamma/theta directly off the tree
    (Hull's node technique) instead of re-pricing with a spot/time bump —
    bumping spot on a *fixed* tree hits the terminal payoff's kink at S=K
    for whichever few nodes straddle it, which makes a naive central-difference
    gamma unstable (verified empirically: it scaled like 1/bump instead of
    converging as the bump shrank).
    """
    if steps < 2:
        raise ValueError(f"steps must be >= 2 (need layers 1 and 2 for greeks), got {steps}")

    S, K, T, r, sigma, q = (
        spec.spot,
        spec.strike,
        spec.maturity,
        spec.rate,
        spec.vol,
        spec.dividend_yield,
    )
    dt = T / steps
    u = np.exp(sigma * np.sqrt(dt))
    d = 1.0 / u
    growth = np.exp((r - q) * dt)
    p = (growth - d) / (u - d)
    if not (0.0 < p < 1.0):
        raise ValueError(
            f"risk-neutral probability {p:.6f} outside (0, 1) — steps too coarse "
            f"for this vol/rate/dt combination"
        )
    discount = np.exp(-r * dt)

    # Terminal spot prices at each of the steps+1 terminal nodes.
    j = np.arange(steps + 1)
    terminal_spot = S * (u ** j) * (d ** (steps - j))
    values = _payoff(terminal_spot, K, spec.option_type)

    layer1 = layer2 = None
    for step in range(steps - 1, -1, -1):
        values = discount * (p * values[1:] + (1.0 - p) * values[:-1])
        if exercise is ExerciseStyle.AMERICAN:
            j = np.arange(step + 1)
            spot_here = S * (u ** j) * (d ** (step - j))
            values = np.maximum(values, _payoff(spot_here, K, spec.option_type))
        if step == 2:
            layer2 = values.copy()
        elif step == 1:
            layer1 = values.copy()

    assert layer1 is not None and layer2 is not None
    return float(values[0]), layer1, layer2, dt, float(u), float(d)


def price(
    spec: OptionSpec,
    steps: int = DEFAULT_STEPS,
    exercise: ExerciseStyle = ExerciseStyle.EUROPEAN,
) -> float:
    """CRR binomial price. ``steps`` is the number of time steps in the tree."""
    return _run_tree(spec, steps, exercise)[0]


def greeks(
    spec: OptionSpec,
    steps: int = DEFAULT_STEPS,
    exercise: ExerciseStyle = ExerciseStyle.EUROPEAN,
    vol_bump: float = 1e-4,
    rate_bump: float = 1e-4,
) -> Greeks:
    """CRR tree greeks.

    delta/gamma/theta are read directly off one tree's layer-1 and layer-2
    nodes (Hull's technique — see ``_run_tree``); vega/rho need separate trees
    (bumping sigma or r changes u, d, and p) and use a central finite
    difference, which is stable here because those bumps move the whole tree
    smoothly rather than sliding a terminal-payoff kink across a fixed grid.
    """
    base, layer1, layer2, dt, u, d = _run_tree(spec, steps, exercise)
    S = spec.spot

    s_down, s_mid, s_up = S * d * d, S, S * u * u  # layer-2 spots (u*d == 1)
    f_down, f_mid, f_up = layer2[0], layer2[1], layer2[2]
    delta = (layer1[1] - layer1[0]) / (S * u - S * d)
    gamma = ((f_up - f_mid) / (s_up - s_mid) - (f_mid - f_down) / (s_mid - s_down)) / (0.5 * (s_up - s_down))
    # f_mid is the value 2 steps later at the SAME spot S: less time remaining,
    # so this is -d(price)/d(tau) by construction — already d(price)/dt.
    theta = (f_mid - base) / (2.0 * dt)

    def _price_at(**overrides: float) -> float:
        fields = dict(
            spot=spec.spot,
            strike=spec.strike,
            maturity=spec.maturity,
            rate=spec.rate,
            vol=spec.vol,
            option_type=spec.option_type,
            dividend_yield=spec.dividend_yield,
        )
        fields.update(overrides)
        return price(OptionSpec(**fields), steps=steps, exercise=exercise)

    v_up = _price_at(vol=spec.vol + vol_bump)
    v_down = _price_at(vol=spec.vol - vol_bump)
    vega = (v_up - v_down) / (2.0 * vol_bump)

    r_up = _price_at(rate=spec.rate + rate_bump)
    r_down = _price_at(rate=spec.rate - rate_bump)
    rho = (r_up - r_down) / (2.0 * rate_bump)

    return Greeks(delta=delta, gamma=gamma, vega=vega, theta=theta, rho=rho)
