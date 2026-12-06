# Mutation testing baseline

Recorded 2026-12-05 (#96), mutmut 3.10, on the pure-logic modules listed in
`[tool.mutmut]` in `pyproject.toml`.

**Why.** Coverage says a line *ran*. Mutation testing says whether a test
would *notice if it were wrong*. mutmut makes small changes to the code
(`<` becomes `<=`, `365` becomes `366`, an argument becomes `None`) and checks
that some test fails. A surviving mutant is a change no test can see. That
matters most when the same agent writes both the code and its tests.

**Run it.** `make mutation` runs mutmut, which takes about 5 minutes on 8
cores, then prints the table below via `bin/mutation-score`. To inspect one
survivor, use `poetry run mutmut show <name>`. The `Mutation testing` workflow
runs weekly and on demand, posts the table to the job summary and never
blocks a merge.

## Score

| Module | Baseline | After #96 kills |
|---|---:|---:|
| `greeks` | 595 / 729 (81.6%) | **701 / 729 (96.2%)** |
| `market_hours` | 81 / 95 (85.3%) | **90 / 95 (94.7%)** |
| `history` | 24 / 26 (92.3%) | 24 / 26 (92.3%) |
| `chain_filters` | 184 / 207 (88.9%) | 184 / 207 (88.9%) |
| `watchlists` | 140 / 169 (82.8%) | 140 / 169 (82.8%) |
| `config` | 255 / 364 (70.1%) | 255 / 364 (70.1%) |
| `providers.fixture` | 158 / 285 (55.4%) | 158 / 285 (55.4%) |
| `providers.yahoo` | 183 / 341 (53.7%) | 183 / 341 (53.7%) |
| `risk_free_rate` | 25 / 51 (49.0%) | 25 / 51 (49.0%) |
| `providers.tradier` | 118 / 259 (45.6%) | 118 / 259 (45.6%) |
| **Total** | **1763 / 2526 (69.8%)** | **1878 / 2526 (74.3%)** |

The score counts every mutant, including equivalent ones (below), so 100%
isn't reachable and isn't the goal. The workflow is for watching the trend
and for spotting new survivors in code a PR touched.

## What the #96 kills closed

These are in `tests/test_mutation_kills.py`; each test names its gap.

- **Theta, rho, vega and gamma were never checked.** Tests looked at price
  and delta only, so a sign flip in theta's dividend term or `/366` survived.
  Every European Greek is now checked against central finite differences of
  its own price, at strikes away from the money. Near the money d1 ≈ 0, so
  N(d1) ≈ N(−d1) and sign mutants hide.
- **American Greeks are pinned exactly** to repricings of the same tree
  (`T − 1/365`, `σ + 0.01`, `r + 0.01`). A comparison against Black-Scholes
  has to allow a few percent for tree error, which hides scale-factor
  mutants.
- **Put-side fallbacks.** The intrinsic fallbacks could drop `option_type`,
  pricing a put as a call, and no test used a put.
- **Market hours on a machine set to Eastern time.** Converting through the
  *local* zone instead of ET survived because the dev machine was in New
  York. CI runs in UTC, and users can be anywhere. Tests now run under
  Tokyo, UTC and Los Angeles `TZ`.
- **Seconds truncation** (09:29:30 is still "1 minute"), and 3:59 AM on a
  weekday.

## Equivalent mutants (cannot be killed; no action)

- `x * s` ↔ `x / s` where `s` is ±1, or `dsigma * 100` (= 1.0).
- `range(n + 1)` ↔ `range(n + 2)` in the CRR tree: the extra node is never read.
- Probability bounds `0 < p < 1` ↔ `0 <= p` / `p <= 1`, which differ only on a measure-zero set.
- `T <= 0` ↔ `T < 0` (and the same for sigma): at exactly 0 both models raise on division by
  zero, and the fallback lands on intrinsic anyway.
- Fallback calls given a `None` argument: the outer `except` recomputes the same intrinsic
  result.
- `astimezone(UTC)` ↔ `astimezone(None)` before subtracting: aware datetimes in different
  zones subtract exactly.
- `// 60` ↔ `/ 60` once seconds are truncated.

## Follow-ups (real gaps, by value)

1. **`providers.tradier` (46%) and `providers.yahoo` (54%).** Mapping provider JSON to
   `Quote` and `OptionContract` (`to_contract`, `row_to_contract`, `get_quote`,
   `batch_quotes`, `fetch_fundamentals`) is mostly asserted on a few fields. Field-by-field
   assertions on a recorded response for each provider would kill most of these, and this is
   where a silent unit or field mix-up (like #63) would come from.
2. **`risk_free_rate` (49%).** FRED parsing: series selection, skipping `"."` values,
   percent → decimal, and caching.
3. **`config` (70%).** About 75 of the survivors are in `print_config_help` text formatting.
   A golden-output test of `--config-help` would kill them. The remaining survivors are in
   `load_config` / `save_config` defaults.
4. **`providers.fixture` (55%).** Demo data (`_aapl_chain`). The values are arbitrary by
   design, so most survivors are harmless. A snapshot of the generated chain would pin them
   if that ever matters.
5. **`watchlists` / `chain_filters`:** a handful each in load/save defaults and sort keys.
