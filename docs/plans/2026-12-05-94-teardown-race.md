# #94 Status-bar teardown race

Part of the #81 testing campaign.

## Diagnosis
`test_bin_snapshot_does_not_leak_user_watchlists` failed once in CI (#93, py3.12) with
`NoMatches: No nodes match 'StatusBar' on Screen(id='_default')`; 25 local reruns
passed. Not a modal problem: a local repro kept `WatchlistPicker` open for 2.5 s past the
1 s countdown tick without error. The default screen naming in the error points at
shutdown: Textual removes the screen's widgets while app-level timers
(`_on_countdown_tick`, `_update_market_display`) and in-flight load workers can still
fire, and all eight status-bar updates in `app.py` did a bare `query_one(StatusBar)`.

## Fix
1. Tests first (`tests/test_teardown_race.py`): remove the `StatusBar`, then call each
   status-bar-touching path. That makes the race deterministic; all four failed with
   the CI error.
2. `TenorTUI._status_bar()` returns the bar, or `_DetachedStatusBar` (explicit no-op
   methods mirroring `StatusBar`'s `update_*` API) when it is gone. All eight call
   sites use it. A contract test keeps the stand-in's API identical to `StatusBar`'s.
3. `bin/snapshot._load_aapl` waits on `workers.wait_for_complete()` instead of
   `pause(2.0)`. The regenerated SVGs differ from the committed ones only in the
   refresh countdown (300 s vs 298 s), so the committed assets are left as they are.
