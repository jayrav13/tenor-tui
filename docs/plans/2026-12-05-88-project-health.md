# #88 Project health

Toolchain refresh ahead of 1.1.0. No behavior change in the app.

1. `poetry update` within existing constraints; run the suite.
2. Ruff 0.17 widened its default rule set (91 new findings). Pin the rule set
   in `[tool.ruff.lint]` to the old pyflakes/pycodestyle core plus `I` and `UP`
   (both auto-fixable), apply the fixes, and bump the pre-commit ruff pin to match.
3. Add Python 3.14 and 3.15 to the CI matrix and classifiers (suite verified
   locally on both before the change).
4. Bump Actions: checkout v7, setup-python v7, cache v6.
5. Add `.github/dependabot.yml` (pip + github-actions, weekly, grouped).
6. Move coverage config into `pyproject.toml` with branch coverage; CI runs
   `pytest --cov`. Floor stays at 90 (branch total is ~91%); #81 ratchets it.
   Closes #82.
7. CLAUDE.md: the build backend is poetry-core, not hatchling.
