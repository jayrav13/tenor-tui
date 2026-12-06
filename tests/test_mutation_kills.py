"""Assertions added to kill surviving mutants from the mutmut baseline (#96).

Each test names the gap it closes. See docs/testing/mutation-baseline.md.
"""

import time
from datetime import datetime

import pytest

import tenortui.market_hours as mh
from tenortui.greeks import (
    calculate_american,
    calculate_european,
    calculate_greeks,
    calculate_intrinsic,
)
from tenortui.market_hours import ET, MarketState, get_market_state, time_to_next_state

# --- Greeks: every Greek must agree with the price it came from ---

BASE = dict(spot=100.0, strike=105.0, T=0.75, r=0.045, sigma=0.3, q=0.02)


def _price(side, args, **over):
    return calculate_european(option_type=side, **{**args, **over})["price"]


@pytest.mark.parametrize("side", ["call", "put"])
# Away from the money so N(d1) and N(-d1) differ: near K = S*exp((r-q)T),
# d1 ~ 0 and sign mutants in the dividend term are invisible.
@pytest.mark.parametrize("strike", [80.0, 125.0])
def test_european_greeks_match_finite_differences(side, strike):
    """Closes: theta/rho/vega/gamma formula mutants (no test checked them)."""
    args = {**BASE, "strike": strike}
    g = calculate_european(option_type=side, **args)
    S = args["spot"]
    P = lambda **over: _price(side, args, **over)  # noqa: E731

    h = 0.01
    delta = (P(spot=S + h) - P(spot=S - h)) / (2 * h)
    hs = 0.5
    gamma = (P(spot=S + hs) - 2 * P() + P(spot=S - hs)) / hs**2
    vega = (P(sigma=args["sigma"] + 0.01) - P(sigma=args["sigma"] - 0.01)) / 2
    rho = (P(r=args["r"] + 0.01) - P(r=args["r"] - 0.01)) / 2
    d = 1 / 365
    theta = (P(T=args["T"] - d) - P(T=args["T"] + d)) / 2

    # Central differences on 6-dp prices: errors are well under these bounds,
    # which are tight enough to catch e.g. /366 instead of /365 in theta.
    assert g["delta"] == pytest.approx(delta, abs=2e-4)
    assert g["gamma"] == pytest.approx(gamma, abs=2e-4)
    assert g["vega"] == pytest.approx(vega, rel=1e-3)
    assert g["rho"] == pytest.approx(rho, rel=2e-3)
    assert g["theta"] == pytest.approx(theta, rel=1e-3)
    assert g["model"] == "european"


def _rounded_to_6(g):
    return all(g[k] == round(g[k], 6) for k in g if k != "model")


@pytest.mark.parametrize("side", ["call", "put"])
def test_greeks_are_rounded_to_six_places(side):
    """Closes: round(x, 6) -> round(x, 7) mutants in every engine."""
    for engine in (calculate_european, calculate_american):
        g = engine(100.0, 103.3, 0.41, 0.0437, 0.317, 0.013, side)
        assert _rounded_to_6(g), (engine.__name__, g)
        # And not rounded coarser: some output keeps all 6 places.
        assert any(round(g[k], 5) != g[k] for k in g if k != "model")


def test_european_textbook_values():
    """Hull's standard example: S=K=100, T=1, r=5%, sigma=20%, no dividend."""
    c = calculate_european(100, 100, 1.0, 0.05, 0.2, 0.0, "call")
    p = calculate_european(100, 100, 1.0, 0.05, 0.2, 0.0, "put")
    assert c["price"] == pytest.approx(10.4506, abs=1e-4)
    assert p["price"] == pytest.approx(5.5735, abs=1e-4)
    assert c["delta"] == pytest.approx(0.6368, abs=1e-4)
    assert p["delta"] == pytest.approx(-0.3632, abs=1e-4)


def test_american_call_without_dividend_equals_european():
    """Closes: CRR tree mutants. With q=0 early exercise of a call is never
    optimal, so the 200-step tree must converge to Black-Scholes."""
    am = calculate_american(100, 105, 0.75, 0.045, 0.3, 0.0, "call")
    eu = calculate_european(100, 105, 0.75, 0.045, 0.3, 0.0, "call")
    assert am["model"] == "american"
    assert am["price"] == pytest.approx(eu["price"], rel=5e-3)
    assert am["delta"] == pytest.approx(eu["delta"], abs=5e-3)
    assert am["gamma"] == pytest.approx(eu["gamma"], rel=5e-2)
    assert am["vega"] == pytest.approx(eu["vega"], rel=3e-2)
    assert am["rho"] == pytest.approx(eu["rho"], rel=3e-2)
    assert am["theta"] == pytest.approx(eu["theta"], rel=5e-2)


def test_american_put_carries_early_exercise_premium():
    am = calculate_american(100, 110, 1.0, 0.08, 0.25, 0.0, "put")
    eu = calculate_european(100, 110, 1.0, 0.08, 0.25, 0.0, "put")
    assert am["price"] > eu["price"] + 0.05
    assert am["price"] >= 110 - 100  # never below immediate exercise


def test_american_theta_is_zero_inside_last_day():
    g = calculate_american(100, 100, 0.5 / 365, 0.05, 0.3, 0.0, "call")
    assert g["theta"] == 0.0


@pytest.mark.parametrize(
    ("kwargs", "model"),
    [
        (dict(T=0.0), "intrinsic"),
        (dict(T=-0.1), "intrinsic"),
        (dict(sigma=0.0), "intrinsic"),
        (dict(sigma=-0.2), "intrinsic"),
        (dict(), "american"),
        # CRR tree invalid (vol tiny vs carry): Black-Scholes fallback (#95).
        (dict(sigma=0.001, r=0.1, q=0.0, T=2.0), "european"),
    ],
)
def test_calculate_greeks_tier_selection(kwargs, model):
    """Closes: dispatcher boundary mutants (<= vs <, or vs and)."""
    args = {**BASE, **kwargs}
    assert calculate_greeks(option_type="call", **args)["model"] == model


def test_intrinsic_price_rounded_to_six_places():
    g = calculate_intrinsic(100.1234567, 100.0, "call")
    assert g["price"] == 0.123457
    assert calculate_intrinsic(99.0, 100.0, "put")["delta"] == -1.0
    assert calculate_intrinsic(100.0, 100.0, "put")["delta"] == 0.0
    assert calculate_intrinsic(100.0, 100.0, "call")["delta"] == 0.0


# --- Market hours: independent of the machine's time zone ---


@pytest.fixture
def machine_tz(monkeypatch):
    """Run with the process in a far-from-ET zone (CI runs in UTC; users may
    be anywhere). Closes: mutants that convert via local time instead of ET,
    which survive on a machine that happens to be set to Eastern."""

    def set_tz(name):
        monkeypatch.setenv("TZ", name)
        time.tzset()

    yield set_tz
    monkeypatch.undo()
    time.tzset()


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="tzset is POSIX-only")
@pytest.mark.parametrize("zone", ["Asia/Tokyo", "UTC", "America/Los_Angeles"])
def test_market_hours_ignore_machine_time_zone(machine_tz, zone):
    machine_tz(zone)
    # Aware input in another zone, and naive input meaning ET.
    aware = datetime(2026, 12, 7, 15, 0, tzinfo=datetime.now().astimezone().tzinfo)
    assert get_market_state(aware) == get_market_state(aware.astimezone(ET))
    naive = datetime(2026, 12, 7, 10, 0)  # 10:00 ET Monday
    assert get_market_state(naive) is MarketState.REGULAR
    assert time_to_next_state(naive) == 6 * 60
    # Naive ET across a DST weekend: Saturday noon, spring forward.
    assert time_to_next_state(datetime(2026, 3, 7, 12, 0)) == 39 * 60


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="tzset is POSIX-only")
def test_now_defaults_read_eastern_time(machine_tz, monkeypatch):
    """Closes: datetime.now(ET) -> datetime.now(None) mutants."""
    machine_tz("Asia/Tokyo")
    instant = datetime(2026, 12, 7, 10, 0, tzinfo=ET)  # Monday 10:00 ET

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:  # naive local wall time (Tokyo: Tuesday 00:00)
                return instant.astimezone().replace(tzinfo=None)
            return instant.astimezone(tz)

    monkeypatch.setattr(mh, "datetime", Frozen)
    assert get_market_state() is MarketState.REGULAR
    assert time_to_next_state() == 6 * 60


def test_countdown_truncates_seconds():
    """09:29:30 is still '1 minute to the open', not 0 or 0.5."""
    assert time_to_next_state(datetime(2026, 12, 7, 9, 29, 30, tzinfo=ET)) == 1
    assert time_to_next_state(datetime(2026, 12, 7, 9, 29, 59, 999, tzinfo=ET)) == 1


def test_one_minute_before_premarket_on_a_weekday():
    """3:59 AM counts down 1 minute to 4:00, not to the next day."""
    assert time_to_next_state(datetime(2026, 12, 8, 3, 59, tzinfo=ET)) == 1


@pytest.mark.parametrize("side", ["call", "put"])
@pytest.mark.parametrize(
    "kwargs",
    [
        dict(T=0.0),  # no time left
        dict(spot=0.0),  # both models fail (log 0, zero division): tier 3
        dict(T=None),  # the comparison itself fails: outer except
    ],
)
def test_every_intrinsic_fallback_respects_option_type(side, kwargs):
    """Closes: fallback calls that drop or swap option_type (a put silently
    priced as a call)."""
    args = {**BASE, "strike": 110.0, **kwargs}
    g = calculate_greeks(option_type=side, **args)
    assert g["model"] == "intrinsic"
    assert g == calculate_intrinsic(args["spot"], 110.0, side)
    if side == "put":
        assert g["delta"] == -1.0  # spot below strike


class _Chain:
    def __init__(self, contracts):
        self.calls = [c for c in contracts if c.option_type == "call"]
        self.puts = [c for c in contracts if c.option_type == "put"]


def _contract(side, strike, iv):
    from tenortui.models import OptionContract

    return OptionContract(
        contract_symbol="X",
        option_type=side,
        strike=strike,
        bid=1.0,
        ask=1.1,
        last_price=1.05,
        volume=1,
        open_interest=1,
        implied_volatility=iv,
        delta=None,
        gamma=None,
        theta=None,
        vega=None,
        rho=None,
    )


def test_chain_greeks_inputs(monkeypatch):
    """Closes: chain-level defaults (T in days/365, missing dividend = 0,
    missing IV = 0 -> intrinsic)."""
    import datetime as dt_mod

    import tenortui.greeks as greeks_mod
    from tenortui.greeks import calculate_chain_greeks

    class Today(dt_mod.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 7)

    monkeypatch.setattr(greeks_mod, "date", Today)
    call = _contract("call", 105.0, 0.3)
    put = _contract("put", 110.0, None)
    chain = _Chain([call, put])
    calculate_chain_greeks(
        chain,
        spot=100.0,
        expiration="2027-12-07",  # exactly 365 days later
        risk_free_rate=0.045,
        dividend_yield=None,
    )
    want = calculate_greeks(100.0, 105.0, 1.0, 0.045, 0.3, 0.0, "call")
    got = (call.delta, call.gamma, call.theta, call.vega, call.rho)
    assert got == tuple(want[k] for k in ("delta", "gamma", "theta", "vega", "rho"))
    assert put.delta == -1.0 and put.gamma == 0.0  # no IV: intrinsic
    assert chain.greeks_calculated is True


@pytest.mark.parametrize("side", ["call", "put"])
def test_american_bumped_greeks_are_exact_repricings(side):
    """Closes: scale-factor mutants in the American engine (/366, *101) that
    the loose tree-vs-Black-Scholes comparison can't see. Each Greek is
    defined as a specific repricing of the same 200-step tree."""
    from tenortui.greeks import _american_price

    S, K, T, r, sigma, q = 100.0, 104.0, 0.6, 0.04, 0.35, 0.015
    is_call = side == "call"
    g = calculate_american(S, K, T, r, sigma, q, side)
    base = _american_price(S, K, T, r, sigma, q, is_call, 200)

    theta = _american_price(S, K, T - 1 / 365, r, sigma, q, is_call, 200) - base
    vega = _american_price(S, K, T, r, sigma + 0.01, q, is_call, 200) - base
    rho = _american_price(S, K, T, r + 0.01, sigma, q, is_call, 200) - base

    assert g["price"] == round(base, 6)
    assert g["theta"] == round(theta, 6)
    assert g["vega"] == round(vega, 6)
    assert g["rho"] == round(rho, 6)
