# #95 Property-based tests

Part of the #81 testing campaign. Adds `hypothesis` (dev).

## Properties (`tests/test_properties.py`)
- **Greeks** (`calculate_greeks`, across IV from 1e-5, Yahoo's floor, to 2.0): every output is finite,
  call delta is in [0, 1] and put delta in [-1, 0], and price is ≥ 0.
- **European Greeks:** gamma and vega are ≥ 0; delta is monotone in strike; put-call parity holds
  within rounding.
- **Market hours:**
  - every instant maps to a state, and weekends are CLOSED;
  - `time_to_next_state` is > 0, the state is unchanged one minute before it and different
    exactly at it. That is measured in *elapsed* time, so random instants are mixed with
    instants concentrated on DST-change weekends.
- **Models:** mid is between bid and ask, and spread % is ≥ 0.

## Bugs found and fixed (each pinned with `@example`)
1. **DST countdown.** `time_to_next_state` counted wall-clock minutes. From a DST weekend (or the
   Friday night before) to Monday 4 AM, it was an hour late in spring and an hour early in fall,
   and the status bar shows it. Fix: compute the next transition as an ET datetime and subtract
   in UTC.
2. **CRR tree with no valid probability.** When σ√dt < |r−q|·dt, the probability p leaves (0, 1).
   That gave delta around 1e28 (call) or -0.5 at zero price (put), with no exception, so no
   fallback. It's reachable because Yahoo reports IVs as low as 1e-5. Fix: `_crr_params` raises,
   for the main tree and the bumped repricings alike, so `calculate_greeks` falls back to
   Black-Scholes.

Docs: the options-chain page now describes client-side Greeks and their fallbacks; CHANGELOG
lists both under Fixed.
