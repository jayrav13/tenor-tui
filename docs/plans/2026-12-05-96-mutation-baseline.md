# #96 Mutation testing baseline

Part of the #81 testing campaign.

1. Add `mutmut` (dev). Configure `[tool.mutmut]`: copy the whole package (plus `tests`, and
   `bin` for the snapshot test), mutate only the pure-logic modules.
2. Make the suite run under mutmut. `test_hermetic.py` imported `conftest` directly; under
   mutmut's runner that gives a second copy of the class, so it now matches by name.
3. Record the baseline: 1763 / 2526 (69.8%).
4. Kill the cheap, valuable survivors in `greeks` and `market_hours`
   (`tests/test_mutation_kills.py`): European Greeks checked against finite differences,
   American Greeks pinned to exact repricings, put-side fallbacks, chain-level inputs,
   machine-timezone independence, seconds truncation. Result: 1878 / 2526 (74.3%).
5. `bin/mutation-score` (tested) gives the per-module table. `make mutation` runs both. The
   `Mutation testing` workflow runs weekly and on `workflow_dispatch`, never on PRs, and
   writes the table to the job summary.
6. `docs/testing/mutation-baseline.md` records the scores, equivalent mutants and
   prioritized follow-ups (provider field mapping first).
