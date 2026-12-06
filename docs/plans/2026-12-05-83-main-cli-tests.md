# #83 Cover `main()`

Part of the #81 testing campaign. Test-only; no behavior change.

`tests/test_main_cli.py` drives `main()` through `sys.argv` with `load_config`,
`TenorTUI.run`, and `get_risk_free_rate` (a FRED network call in `TenorTUI.__init__`)
stubbed, and swaps provider classes for a recorder via `monkeypatch.setitem(PROVIDERS, …)`.

Covered:
- `--config-help` calls `print_config_help` and exits 0
- `ConfigError` → exit 1, exact message on stderr, nothing on stdout
- `tradier` is built with `api_key` and `sandbox` from config; `sandbox` defaults to False
- other providers are built with no arguments
- the app receives the config object, thresholds, greeks and refresh settings, and the
  FRED key reaches the risk-free-rate lookup
- `--provider` is passed through to `load_config`

Also sets `asyncio_default_fixture_loop_scope = "function"` to silence pytest-asyncio's
deprecation warning.
