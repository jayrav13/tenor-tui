"""The suite's network guard and default stubs (#100)."""

import curl_cffi.requests
import pytest
import requests

import tenortui.app as app_mod
import tenortui.risk_free_rate as rfr


def test_requests_call_fails_the_test(network_attempts):
    # Match by name: importing conftest directly can yield a second copy of the
    # module (and class) under some runners, e.g. mutmut.
    with pytest.raises(AssertionError, match="example.invalid") as exc_info:
        requests.get("https://example.invalid/")
    assert type(exc_info.value).__name__ == "RealNetworkCallError"
    assert network_attempts == ["GET https://example.invalid/"]
    network_attempts.clear()  # expected here; don't fail teardown


def test_curl_cffi_call_fails_the_test(network_attempts):
    # yfinance goes through curl_cffi, which a socket-level block would miss.
    # Match by name: importing conftest directly can yield a second copy of the
    # module (and class) under some runners, e.g. mutmut.
    with pytest.raises(AssertionError, match="example.invalid") as exc_info:
        curl_cffi.requests.Session().get("https://example.invalid/")
    assert type(exc_info.value).__name__ == "RealNetworkCallError"
    assert network_attempts == ["GET https://example.invalid/"]
    network_attempts.clear()


def test_swallowed_network_call_is_still_caught(network_attempts):
    # App code wraps Yahoo calls in `except Exception`; the guard must still see
    # the attempt even though no exception reaches the test.
    try:
        requests.get("https://example.invalid/swallowed")
    except Exception:
        pass
    assert network_attempts == ["GET https://example.invalid/swallowed"]
    network_attempts.clear()


def test_yfinance_lookup_is_blocked(network_attempts):
    import yfinance as yf

    try:
        yf.Ticker("AAPL").info  # noqa: B018 - attribute access triggers the fetch
    except Exception:
        pass  # yfinance may wrap or swallow the guard's error
    assert network_attempts, "yfinance reached the network without the guard noticing"
    assert all("yahoo" in a for a in network_attempts)
    network_attempts.clear()


def test_app_yahoo_helpers_are_stubbed_by_default(sample_quote):
    assert app_mod.fetch_fundamentals(sample_quote) is sample_quote
    assert app_mod.batch_quotes(["AAPL", "MSFT"]) == []


def test_risk_free_rate_cache_starts_empty():
    assert rfr._cached_rate is None
    assert rfr._cached_is_live is False
