# #100 Hermetic test suite

Part of the #81 testing campaign. Found while scoping #85.

## Finding
A socket-level block found nothing, but yfinance goes through `curl_cffi` (libcurl),
which bypasses Python sockets. Wrapping `curl_cffi.requests.Session.request` and
`requests.Session.request` showed **18 tests making 42 real Yahoo HTTP calls** per run.
The source is `TenorTUI._load_ticker` calling `fetch_fundamentals` for every non-offline
provider, unstubbed in most app tests. Separately, `risk_free_rate` keeps a
module-level cache that could leak between tests.

## Fix
- Autouse `_hermetic` fixture in `tests/conftest.py`:
  - patches both session `request` methods to record the attempt and raise
    `RealNetworkCallError`, then asserts at teardown that nothing was recorded (app code
    catches broad exceptions, so the raise alone could be swallowed);
  - stubs `tenortui.app.fetch_fundamentals` (identity) and `tenortui.app.batch_quotes`
    (`[]`);
  - resets the risk-free-rate cache.
- `network_attempts` fixture exposes the record. `tests/test_hermetic.py` proves the
  guard catches `requests`, `curl_cffi`, a swallowed request and a real yfinance lookup.
- The one test that needs the real `fetch_fundamentals` (#63 dividend units) now
  restores it explicitly; yfinance stays mocked beneath it.
- CLAUDE.md Testing section documents the rule.
