# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Tests

- **100% line and branch coverage, enforced.** `fail_under` is raised from 90
  to 100. A `diff-cover` gate in CI fails any PR whose changed lines aren't
  fully covered. The last gaps were closed with tests:
  - provider converters and a failed fundamentals lookup;
  - invalid YAML and config-help conditions;
  - an empty command palette submit;
  - chain table high-OI and missing-delta cells;
  - watchlist panel and picker guards;
  - focus helpers during teardown.

  Unreachable branches were simplified away rather than excluded. Two broad
  `except Exception` focus guards in the app now catch only `NoMatches`. The
  policy is documented in `CLAUDE.md` (#87).

- Mutation testing with `mutmut` on the pure-logic modules. It runs with
  `make mutation`, and `bin/mutation-score` prints a per-module table. A
  `Mutation testing` workflow runs weekly and on demand; it never blocks a
  merge and reports the score to the job summary. The baseline and remaining
  survivors are in `docs/testing/mutation-baseline.md`.
- New assertions kill the cheap survivors in the Greeks and market hours:
  - every European Greek checked against finite differences of its price;
  - American Greeks pinned to exact repricings of the tree;
  - put-side intrinsic fallbacks;
  - chain-level Greek inputs;
  - market hours independent of the machine's time zone;
  - seconds truncation in the countdown.

  A test that imported `conftest` directly now matches the guard's error by
  name, so it also passes under mutmut's runner (#96).

- Property-based tests (Hypothesis) for Greeks (finite, delta bounds,
  gamma/vega ≥ 0, delta monotone in strike, put-call parity), market hours
  (total, weekends closed, countdown lands on a real transition, with
  DST-weekend sampling) and mid price. They found both bugs listed under Fixed, now
  pinned as explicit examples (#95).
- Settings screen tests:
  - validation that rejects zero, negative and non-numeric values;
  - Tradier API key masking;
  - an unknown provider cycling to a known one;
  - key and action guards while editing or in command mode;
  - unknown and empty `:` commands, `:w` then `:q`, and the provider-change notice;
  - the Tradier config built by `:wq`.

  `settings_screen.py` is at 100% branch coverage (was 86%) (#86).

- Tests for `app.py`'s error, fallback and dispatch paths:
  - watchlist chain fetches that partly fail;
  - closing settings, auto-refresh, command-palette commands and vim keys on the watchlist;
  - contract-lookup early exits;
  - Greeks computed on chain switch;
  - the fixture provider's error paths.

  `app.py` is at 98% branch coverage (was 83%). The overall total is 96%. The
  refresh-countdown tick is now tested directly, so its coverage no longer
  depends on test timing (#85).

- The test suite is now hermetic. 18 tests had been making 42 real HTTP
  requests to Yahoo on every run (through `fetch_fundamentals`), so results
  depended on Yahoo being up. A guard in `conftest.py` now fails any test that
  makes an HTTP request, even one swallowed by app code. Yahoo helpers default
  to stubs, and module caches are reset between tests (#100).

- `StatusBar` takes an injectable `clock` (default: current US/Eastern time),
  so pre-market, open, after-hours, closed and weekend states, countdown
  formatting and CSS classes are tested deterministically. `status_bar.py`
  and `market_hours.py` are at 100% branch coverage (#84).

- `main()` (the `tenortui` entry point) is now fully covered:
  `--config-help`, config errors, how each provider is built, and which
  settings reach the app. Pytest's asyncio fixture loop scope is set
  explicitly, which silences a deprecation warning on every run (#83).

### Fixed

- The market-state countdown is no longer off by an hour across
  daylight-saving changes. A countdown from a DST weekend (or the Friday
  night before) to Monday's 4 AM pre-market used to hit zero an hour late in
  spring and an hour early in fall. It's now measured in elapsed time (#95).
- Client-side Greeks no longer produce absurd values at very low implied
  volatility. When volatility is tiny relative to rates, the binomial tree's
  probability left (0, 1), producing call deltas around 10^28 and put deltas
  of -0.5 at zero price. Such trees are now rejected and the calculation
  falls back to Black-Scholes. This matters because Yahoo reports IVs as low
  as 0.00001 for illiquid strikes (#95).
- Quitting while a ticker or chain was still loading, or while the refresh
  countdown was ticking, could raise `NoMatches: No nodes match 'StatusBar'`
  during shutdown. Status-bar updates now no-op once the bar is gone, and
  `bin/snapshot` waits for loads to finish instead of sleeping a fixed 2 s
  (#94).

## [1.1.0] - 2026-12-05

### Documentation

- Added Claude Code subagent definitions under `.claude/agents/` (project
  manager, software engineer, code reviewer, CI watcher) and documented the
  agent-driven issue -> PR -> review -> CI -> merge workflow, including the
  3-issues-in-flight limit, in `CLAUDE.md`. The CLAUDE.md Planning rule now
  names the `docs/plans/<date>-<issue#>-<slug>.md` convention and states that
  a plan only in the PR body doesn't count (#65).

- `CLAUDE.md` now documents the GitHub Pages source-path requirement
  (`gh-pages` branch, root path `/`) and the diagnostic flow when the live
  site looks stale, after the silent-deploy trap surfaced during #53 (#55).

### Added

- `b` key and `:watchlist` / `:wl` command bring the watchlist panel back
  after a ticker is loaded, with fresh quotes and the list focused (#66).

- Python 3.14 and 3.15 are now supported and tested in CI (#88).

- `tenortui --version` prints the installed version (#89).

### Changed

- Dependencies refreshed to their latest compatible releases, including
  yfinance 1.8 and Textual 8.2 (#88).

- Development: the ruff rule set is now pinned in `pyproject.toml`, coverage
  is configured there with branch coverage on, GitHub Actions run on their
  current major versions, and Dependabot keeps pip and Actions current (#88).

### Fixed

- `tenortui.__version__` was a hardcoded `"0.1.0"` that never moved with
  releases; it now reads the installed package version (#89).

- `--provider` help said it overrides `~/.tenorrc`; it now names the primary
  config file, `~/.config/tenor/config.yaml` (#89).

- `--provider fixture` (used by `make snapshots` and the VHS tapes) is now
  truly offline and isolated: it no longer fetches Yahoo fundamentals or
  watchlist prices, and it no longer reads or writes
  `~/.config/tenor/watchlists.json`, so generating docs assets can't add AAPL
  to your real watchlist or bake your private watchlists into committed SVGs
  and GIFs (#62).

- `time_to_next_state()` on Friday at or after 8:00 PM ET now counts down to
  Monday 4:00 AM pre-market instead of Saturday 4:00 AM, when the market is
  still closed (#58).
- Deleting a watchlist that sits before the active one in the Watchlist
  Manager no longer switches the active watchlist to the list after it. The
  same list stays active and the correct `active_index` is saved (#57).
- Calculated Greeks (`yahoo.greeks.enabled: true`) used the wrong dividend
  yield. Yahoo reports `dividendYield` as a percent (`0.42` = 0.42%), but it
  went into Black-Scholes/CRR as a 42% continuous yield, skewing call deltas,
  rho and model prices. The Yahoo provider now converts it to a decimal
  fraction, which is what `Quote.dividend_yield` holds everywhere. On Tradier,
  the yield was read before fundamentals were fetched, so Greeks always used
  `q=0`; the fundamentals yield is now used. The fundamentals bar still shows
  `Div: 0.42%` (#63).
- Manual refresh (`r` / `Ctrl+R`) no longer jumps back to the first expiry
  tab. It refreshes the quote and reloads the chain for the expiry you had
  selected, matching auto-refresh. If that expiry is no longer listed, it
  falls back to the first one (#61).
- `tenortui --provider tradier` with no `tradier.api_key` in config crashed
  with an uncaught `KeyError: 'api_key'` traceback. The `--provider` override
  now runs the same required-field check as the config file, so it prints
  `Configuration error: Provider 'tradier' requires 'api_key' ...` and exits
  with code 1 (#59).
- Watchlist quote refreshes (every auto-refresh cycle) no longer move focus
  to the hidden watchlist list, and `d` no longer deletes a watchlist entry
  while the panel is hidden. `b` focuses the list right away, so a refresh
  or a ticker load still running when it is pressed no longer leaves focus
  on the hidden chain (#66).
- A malformed delta filter in the command palette (e.g.
  `:filter delta 1.2.3 0.5`) crashed the app with a `ValueError`. The delta
  parser now accepts only real numbers, and an unrecognised or malformed
  filter shows an "Unknown filter" warning instead of being silently ignored
  and refetching the chain (#60).
- Pressing `d` in the watchlist panel could delete a different item from the
  highlighted one (and save that deletion) whenever the display order differed
  from insertion order, i.e. when items were grouped by symbol or re-sorted
  with `S`. It now removes exactly the highlighted row's item (#64).
- `Esc` in the settings screen now closes it when nothing is being
  edited, matching the documented modal behavior. With unsaved changes it
  shows the `:q! / :wq` warning instead of closing; in an inline edit or the
  command bar it still only cancels that (#68).
- Viewing a ticker no longer adds it to the active watchlist. Browsing used
  to append every loaded symbol with no cap, so curated lists filled up with
  everything you had looked at. Watchlists now change only when you press
  `w` (#67).
- `--provider fixture` was accepted by argparse but rejected at runtime with
  "Unknown provider 'fixture'". `KNOWN_PROVIDERS` was hardcoded to
  `{"yahoo", "tradier"}` and drifted from the `PROVIDERS` registry. It now
  derives from `PROVIDERS.keys()` so the two stay in sync. Also re-recorded
  the demo GIFs that were broken by this bug (#53).
- README PyPI/Python badges showed "package or version not found" because
  shields.io's CDN cached a 404 from before 1.0.0 was published. Added
  `?v=1` query string to bust the cache.

## [1.0.0] - 2026-04-27

First public PyPI release. Marks TenorTUI as a stable shipped product.

### Added

- **PyPI distribution.** `pip install tenor-tui` (or `pipx install`) works
  from PyPI.
- **MkDocs Material documentation site** at `docs/site/`, deployed to GitHub
  Pages on every merge to `main` (`.github/workflows/docs.yml`). Live at
  <https://jayravaliya.com/tenor-tui/>.
- `FixtureProvider` (`--provider fixture`) returning deterministic data for
  screenshots and demos.
- `bin/snapshot` — regenerates SVG screenshots from the live Textual app via
  the `Pilot` API, with hash + timestamp normalization for byte-stable output.
- VHS `.tape` files under `docs/tapes/` and three demo GIFs under
  `docs/site/docs/assets/demos/`.
- `Makefile` with `snapshots`, `demos`, `docs`, `docs-strict`, `docs-serve`
  targets.
- Optional `[tool.poetry.group.docs]` for MkDocs Material — installed via
  `poetry install --with docs`.
- `docs-build` CI job runs `mkdocs build --strict` on every PR.
- `CLAUDE.md` Documentation Sync section: every change must update its
  relevant doc surface in the same PR.
- Full PyPI metadata in `pyproject.toml` (license, authors, URLs, classifiers,
  keywords) — wheel passes `twine check`.
- MIT `LICENSE` file at the repo root.
- `bin/check-version-bump` — CI gate that requires every PR to add a
  CHANGELOG `[Unreleased]` entry, or bump the version with a matching
  `[<version>]` section. Dependabot exempt.
- `.github/workflows/release.yml` — auto-publishes to PyPI via Trusted
  Publishing (OIDC) on merges that bump the version, then tags and creates
  a GitHub Release with the wheel + sdist attached.
- `bin/changelog-section` — extracts a `## [<version>]` section's body for
  use as GitHub Release notes.

### Changed

- README rewritten as a developer/install/contribute landing (under 80 lines,
  badges + install + dev workflow + contribute). Feature walkthroughs now
  live on the docs site.
