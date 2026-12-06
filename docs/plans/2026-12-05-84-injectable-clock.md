# #84 Injectable clock for StatusBar

Part of the #81 testing campaign. No user-visible change.

`market_hours` already takes an optional `dt`; `StatusBar` always read the wall clock.

1. Tests first (`tests/test_status_bar_clock.py`, 18 cases): each market state at its
   boundaries (3:59/4:00, 9:00/9:30, 15:59/16:00, Friday 19:01/20:00, Saturday), the
   `Xh Ym` vs `Xm` countdown formats, exactly one `status-market-*` class at a time,
   refresh/rate displays, local-zone "Last:" stamp, and updates before mount.
2. `StatusBar(provider_name, clock=_now_eastern)`; `update_market_state` reads the clock
   once and passes the same instant to `get_market_state` and `time_to_next_state`
   (before, two separate `now()` calls could straddle a boundary).
   `update_refresh_time` uses `clock().astimezone()`, so it still shows local time.
3. `market_hours`: tests for the no-argument path (frozen `datetime`), Saturday, and
   before-4 AM countdowns.

Out of scope: market holidays aren't modelled at all (a missing feature, not a test gap).
