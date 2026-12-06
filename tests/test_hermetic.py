"""The suite's network guard and default stubs (#100)."""

import curl_cffi.requests
import pytest
import requests
from conftest import RealNetworkCallError

import tenortui.app as app_mod
import tenortui.risk_free_rate as rfr


def test_requests_call_fails_the_test(network_attempts):
    with pytest.raises(RealNetworkCallError, match="example.invalid"):
        requests.get("https://example.invalid/")
    assert network_attempts == ["GET https://example.invalid/"]
    network_attempts.clear()  # expected here; don't fail teardown


def test_curl_cffi_call_fails_the_test(network_attempts):
    # yfinance goes through curl_cffi, which a socket-level block would miss.
    with pytest.raises(RealNetworkCallError, match="example.invalid"):
        curl_cffi.requests.Session().get("https://example.invalid/")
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
