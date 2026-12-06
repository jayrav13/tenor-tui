# #85 app.py error and fallback paths

Part of the #81 testing campaign. Test-only: no behaviour change.

## Audit
Every provider wraps its failures in `ProviderError` (Tradier: `RequestException`; Yahoo: a broad
`except`). So `_load_ticker` and `_load_chain` catching only `ProviderError` is sound. The
fixture provider raises `ValueError` for an unknown expiration, but that is reachable only
through the watchlist worker, which catches `Exception`. No crash bug found.

## Tests (`tests/test_app_failure_paths.py`, `tests/test_fixture_provider.py`)
- Watchlist worker: one contract group's chain fails and the others are still shown.
- Watchlist switch: the active index is saved and quotes are refetched with focus.
- Closing settings:
  - cancel restarts auto-refresh only when it's enabled;
  - a new FRED key refetches the rate;
  - a symbol and expiration in place reload the chain;
  - an unchanged key does nothing.
- `_on_auto_refresh` dispatch, parametrized over symbol, expiration and enabled.
- Command palette: help, settings, wl, filter (set, clear, unknown, no argument), search, unknown, quit.
- Vim keys: j/k/g/G on the watchlist and the chain table; G on an empty list; h/l; S sort.
- Contract lookup: the put table, an unfocused table, the ATM row, no expiration, an empty table, a non-numeric strike.
- Removing from the watchlist: no selection, a stale item, the list not focused.
- `_load_chain`: Greeks are computed when missing; a `ProviderError` is shown as a message.
- Fixture provider: non-AAPL expirations and chain, and the unknown-expiration error.
- Countdown tick, driven directly. It had been covered only when slow networked tests
  outlived the 1 s timer, which #100 removed.

Left for #87: the defensive `except: pass` focus guards and the key handlers' fall-through exits.
