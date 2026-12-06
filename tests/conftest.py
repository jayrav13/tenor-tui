import pytest

from tenortui.models import OptionContract, OptionsChain, Quote
from tenortui.watchlists import Watchlist, WatchlistData, WatchlistItem


class RealNetworkCallError(AssertionError):
    """A test tried to reach the network. Stub the call instead (#100)."""


@pytest.fixture
def network_attempts():
    """HTTP requests the current test tried to make (see ``_hermetic``)."""
    return []


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch, network_attempts):
    """Keep every test offline and free of cross-test state (#100).

    - Any HTTP request through ``requests`` or ``curl_cffi`` (which yfinance
      uses, and which bypasses Python-level socket blocks) fails the test.
    - The app's Yahoo helpers default to harmless stubs; a test that exercises
      them sets its own with ``monkeypatch.setattr``, which overrides these.
    - The risk-free-rate module cache is cleared so one test's live rate can't
      leak into another.

    Attempts are also recorded and checked after the test, because app code
    often catches broad exceptions (``except Exception``) and would otherwise
    swallow the guard's error and let the test pass.
    """
    import curl_cffi.requests
    import requests

    import tenortui.risk_free_rate as rfr

    def _no_network(self, method, url, *args, **kwargs):
        method = str(method).upper()
        network_attempts.append(f"{method} {url}")
        raise RealNetworkCallError(
            f"Test made a real HTTP request: {method} {url}. Stub it instead."
        )

    monkeypatch.setattr(requests.Session, "request", _no_network)
    monkeypatch.setattr(curl_cffi.requests.Session, "request", _no_network)
    monkeypatch.setattr("tenortui.app.fetch_fundamentals", lambda quote: quote)
    monkeypatch.setattr("tenortui.app.batch_quotes", lambda symbols: [])
    monkeypatch.setattr(rfr, "_cached_rate", None)
    monkeypatch.setattr(rfr, "_cached_is_live", False)
    yield
    assert not network_attempts, (
        f"Test attempted real HTTP requests (possibly swallowed by app code): "
        f"{network_attempts}. Stub them instead."
    )


@pytest.fixture
def sample_quote():
    return Quote(
        symbol="AAPL",
        name="Apple Inc.",
        price=213.25,
        change=1.42,
        change_percent=0.67,
        volume=54_200_000,
        market_cap=3_200_000_000_000,
    )


@pytest.fixture
def sample_quote_with_fundamentals():
    return Quote(
        symbol="AAPL",
        name="Apple Inc.",
        price=213.25,
        change=1.42,
        change_percent=0.67,
        volume=54_200_000,
        market_cap=3_200_000_000_000,
        pe_ratio=31.35,
        eps=7.91,
        dividend_yield=0.0042,
        earnings_date="Feb 13",
        moving_avg_50d=261.13,
        moving_avg_200d=246.82,
    )


@pytest.fixture
def sample_chain():
    calls = [
        OptionContract(
            contract_symbol="AAPL260321C00200000",
            option_type="call",
            strike=200.0,
            bid=14.20,
            ask=14.50,
            last_price=14.35,
            volume=1234,
            open_interest=8901,
            implied_volatility=0.32,
            delta=None,
            gamma=None,
            theta=None,
            vega=None,
            rho=None,
        ),
        OptionContract(
            contract_symbol="AAPL260321C00210000",
            option_type="call",
            strike=210.0,
            bid=6.30,
            ask=6.55,
            last_price=6.43,
            volume=2341,
            open_interest=12034,
            implied_volatility=0.27,
            delta=None,
            gamma=None,
            theta=None,
            vega=None,
            rho=None,
        ),
        OptionContract(
            contract_symbol="AAPL260321C00220000",
            option_type="call",
            strike=220.0,
            bid=1.50,
            ask=1.65,
            last_price=1.58,
            volume=1876,
            open_interest=9012,
            implied_volatility=0.24,
            delta=None,
            gamma=None,
            theta=None,
            vega=None,
            rho=None,
        ),
    ]
    puts = [
        OptionContract(
            contract_symbol="AAPL260321P00200000",
            option_type="put",
            strike=200.0,
            bid=0.85,
            ask=0.95,
            last_price=0.90,
            volume=567,
            open_interest=3456,
            implied_volatility=0.28,
            delta=None,
            gamma=None,
            theta=None,
            vega=None,
            rho=None,
        ),
    ]
    return OptionsChain(symbol="AAPL", expiration="2026-03-21", calls=calls, puts=puts)


@pytest.fixture
def sample_expirations():
    return ["2026-03-21", "2026-03-28", "2026-04-04", "2026-04-17"]


class FakeProvider:
    name = "fake"

    def __init__(self, quote, expirations, chain):
        self._quote = quote
        self._expirations = expirations
        self._chain = chain

    def get_quote(self, symbol):
        return self._quote

    def get_expirations(self, symbol):
        return self._expirations

    def get_chain(self, symbol, expiration):
        return self._chain


@pytest.fixture
def fake_provider(sample_quote, sample_expirations, sample_chain):
    return FakeProvider(sample_quote, sample_expirations, sample_chain)


@pytest.fixture
def sample_watchlist_data():
    return WatchlistData(
        watchlists=[
            Watchlist(
                name="Default",
                items=[WatchlistItem(type="equity", symbol="AAPL")],
            )
        ],
        active_index=0,
    )
