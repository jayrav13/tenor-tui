"""Property-based tests: invariants over generated inputs (#95).

Example tests pin hand-picked cases; these assert rules that must hold for
every valid input, the class of check that would have caught unit mix-ups
(#63) and calendar edge cases (#58).
"""

import math
from datetime import UTC, datetime, timedelta

from hypothesis import example, given, settings
from hypothesis import strategies as st

from tenortui.greeks import calculate_european, calculate_greeks
from tenortui.market_hours import (
    ET,
    MarketState,
    get_market_state,
    time_to_next_state,
)
from tenortui.models import OptionContract

# --- Strategies ---

spots = st.floats(min_value=1.0, max_value=5_000.0)
moneyness = st.floats(min_value=0.5, max_value=2.0)  # strike / spot
years = st.floats(min_value=1 / 365, max_value=2.0)
# Yahoo reports IV as low as 1e-5 for illiquid strikes, so go that low.
vols = st.floats(min_value=1e-5, max_value=2.0)
rates = st.floats(min_value=0.0, max_value=0.10)
yields = st.floats(min_value=0.0, max_value=0.08)
sides = st.sampled_from(["call", "put"])

# Any instant over several years, so every weekday is hit...
any_instant = st.datetimes(
    min_value=datetime(2024, 1, 1),
    max_value=datetime(2030, 12, 31),
    timezones=st.just(UTC),
)
# ...plus instants concentrated on DST-change weekends (Fri 4 PM to Mon 6 AM),
# which uniform sampling almost never reaches.
_DST_SUNDAYS = [
    datetime(y, mo, d)
    for y, mo, d in [
        (2024, 3, 10),
        (2024, 11, 3),
        (2025, 3, 9),
        (2025, 11, 2),
        (2026, 3, 8),
        (2026, 11, 1),
        (2027, 3, 14),
        (2027, 11, 7),
    ]
]
dst_weekend_instant = st.builds(
    lambda sunday, offset: (
        (sunday - timedelta(days=2)).replace(hour=16, tzinfo=ET).astimezone(UTC)
        + timedelta(minutes=offset)
    ),
    st.sampled_from(_DST_SUNDAYS),
    st.integers(min_value=0, max_value=(2 * 24 + 14) * 60),
)
instants = st.one_of(any_instant, dst_weekend_instant)


def _finite(result):
    return all(
        math.isfinite(result[k])
        for k in ("delta", "gamma", "theta", "vega", "rho", "price")
    )


# --- Greeks ---


@settings(max_examples=150, deadline=None)
@given(spots, moneyness, years, vols, rates, yields, sides)
# Regression: CRR probability > 1 (vol tiny vs carry) gave delta ~1e28.
@example(100.0, 1.0, 2.0, 0.005, 0.10, 0.0, "call")
# Regression: same regime, ATM put showed delta -0.5 with price 0.
@example(100.0, 1.0, 2.0, 0.01, 0.10, 0.0, "put")
def test_greeks_are_finite_and_bounded(spot, m, T, sigma, r, q, side):
    g = calculate_greeks(spot, spot * m, T, r, sigma, q, side)
    assert _finite(g), g
    if side == "call":
        assert -1e-6 <= g["delta"] <= 1 + 1e-6, g
    else:
        assert -1 - 1e-6 <= g["delta"] <= 1e-6, g
    assert g["price"] >= -1e-6, g


@settings(max_examples=300)
@given(spots, moneyness, years, vols, rates, yields, sides)
def test_european_greeks_signs(spot, m, T, sigma, r, q, side):
    g = calculate_european(spot, spot * m, T, r, sigma, q, side)
    assert _finite(g)
    assert g["gamma"] >= 0
    assert g["vega"] >= 0
    if side == "call":
        assert 0 <= g["delta"] <= 1
    else:
        assert -1 <= g["delta"] <= 0


@settings(max_examples=300)
@given(spots, moneyness, moneyness, years, vols, rates, yields)
def test_european_delta_monotone_in_strike(spot, m1, m2, T, sigma, r, q):
    lo, hi = sorted((spot * m1, spot * m2))
    for side in ("call", "put"):
        d_lo = calculate_european(spot, lo, T, r, sigma, q, side)["delta"]
        d_hi = calculate_european(spot, hi, T, r, sigma, q, side)["delta"]
        # Higher strike: call delta can't rise, put delta can't fall
        # (both move toward -1). Rounding to 6 dp allows tiny ties.
        assert d_hi <= d_lo + 1e-6


@settings(max_examples=300)
@given(spots, moneyness, years, vols, rates, yields)
def test_european_put_call_parity(spot, m, T, sigma, r, q):
    K = spot * m
    c = calculate_european(spot, K, T, r, sigma, q, "call")["price"]
    p = calculate_european(spot, K, T, r, sigma, q, "put")["price"]
    parity = spot * math.exp(-q * T) - K * math.exp(-r * T)
    # Prices are rounded to 6 dp; allow relative float error at large spots.
    assert math.isclose(c - p, parity, abs_tol=1e-5, rel_tol=1e-9)


# --- Market hours ---


@given(instants)
def test_market_state_is_total_and_weekends_closed(t):
    state = get_market_state(t)
    assert isinstance(state, MarketState)
    if t.astimezone(ET).weekday() >= 5:
        assert state is MarketState.CLOSED


@settings(max_examples=300)
@given(instants)
# Regression: spring-forward Saturday counted to 05:00 EDT Monday (1 h late).
@example(datetime(2026, 3, 7, 17, 0, tzinfo=UTC))
# Regression: fall-back Friday night counted to 03:00 EST Monday (still closed).
@example(datetime(2026, 10, 31, 1, 0, tzinfo=UTC))
def test_countdown_lands_on_a_real_transition(t):
    """Elapsed real time, not wall-clock minutes: must hold across DST."""
    t = t.replace(second=0, microsecond=0)
    mins = time_to_next_state(t)
    assert mins > 0
    state = get_market_state(t)
    # Unchanged until the transition (state can only stay or move forward)...
    assert get_market_state(t + timedelta(minutes=mins - 1)) is state
    # ...and different exactly at it.
    assert get_market_state(t + timedelta(minutes=mins)) is not state


# --- Models ---

prices = st.floats(min_value=0.0, max_value=10_000.0)


@given(prices, prices)
def test_mid_lies_between_bid_and_ask(a, b):
    bid, ask = sorted((a, b))
    c = OptionContract(
        contract_symbol="X",
        option_type="call",
        strike=100.0,
        bid=bid,
        ask=ask,
        last_price=0.0,
        volume=0,
        open_interest=0,
        implied_volatility=0.3,
        delta=None,
        gamma=None,
        theta=None,
        vega=None,
        rho=None,
    )
    assert bid <= c.mid <= ask
    assert c.spread_percent >= 0
