# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Documentation Sync

Any change that affects public behavior, configuration, dependencies, or the
release process **must** update every relevant doc surface **in the same PR**.
Docs that go stale silently are worse than docs that are missing — readers
learn not to trust them.

### Which doc owns which kind of change

| Change | Update |
|---|---|
| New or changed CLI flag (e.g. `tenortui --foo`) | `README.md`, `docs/site/docs/installation.md` or `quickstart.md`, `CHANGELOG.md` |
| New or changed config option (`config.yaml`) | `src/tenortui/config.py` `CONFIG_OPTIONS` registry, `docs/site/docs/configuration.md`, `CHANGELOG.md` |
| New keybinding | `docs/site/docs/features/keybindings.md`, the relevant feature page, `CHANGELOG.md` |
| New widget or visible UI flow | `docs/site/docs/features/<area>.md`, regenerate affected snapshots/tapes (`make snapshots && make demos`), `CHANGELOG.md` |
| New or changed provider capability | `docs/site/docs/features/providers.md` capability matrix, `CHANGELOG.md` |
| New or changed `DataProvider` protocol method | `CLAUDE.md` Architecture section, `docs/site/docs/features/providers.md`, `CHANGELOG.md` |
| New `bin/` script | `README.md` Develop section, `CLAUDE.md` Commands section, `CHANGELOG.md` |
| Dependency add / remove / version bump | `pyproject.toml`, `CHANGELOG.md` if user-visible |
| CI workflow change | `.github/workflows/ci.yml`, `README.md` if it changes the user-facing flow |
| Docs deploy workflow change | `.github/workflows/docs.yml`, this `CLAUDE.md` if the process changes |
| Docs site IA / theme change | `docs/site/mkdocs.yml`, this `CLAUDE.md` if the IA shifts |
| Git workflow change (issue / branch / commit conventions) | `CLAUDE.md` Git Workflow section |
| New or changed Claude Code agent definition (`.claude/agents/*.md`) | The agent file, `CLAUDE.md` Git Workflow "Agent-driven workflow" section if the process or hand-offs change, `CHANGELOG.md` |
| Refactor / internal cleanup with no behavior change | None — but call that out in the PR description so it's intentional |

If a change clearly touches multiple categories, all of them apply.

## Docs site

The MkDocs Material site renders at <https://jayravaliya.com/tenor-tui/> — not
the github.io URL. The shared-domain routing rules across sibling Pages-enabled
repos under `jayrav13/*` are documented at:
<https://github.com/jayrav13/jayrav13.github.io/blob/main/CLAUDE.md>.

When this repo enables a new top-level path or renames itself, that registry
must be updated.

The site sources live under `docs/site/`. Build locally with `make docs-serve`;
regenerate the SVG snapshots and VHS demo GIFs with `make snapshots` and
`make demos`. CI runs `mkdocs build --strict` on every PR (the `docs-build`
job in `ci.yml`) to catch broken links and missing assets.

### Pages source config

GitHub Pages **must** be configured to serve from `gh-pages` branch, root path
(`/`) — not `/docs`. The `docs.yml` workflow runs `mkdocs gh-deploy`, which
writes the built site (with `.nojekyll`) to the *root* of `gh-pages`. If the
Pages source path is `/docs`, the separate `pages-build-deployment` workflow
fails with `dir_chdir0 - /github/workspace/docs` and Pages silently keeps
serving the previously-published artifact — making the live site look merely
"stale" rather than broken.

If the live site doesn't reflect a recent merge:

```bash
# 1. Verify Pages source config
gh api repos/jayrav13/tenor-tui/pages --jq '{status, source}'
# Expected: source.branch == "gh-pages", source.path == "/"

# 2. Check the latest Pages build (separate from the docs.yml run)
gh api repos/jayrav13/tenor-tui/pages/builds/latest \
  --jq '{status, error, duration, commit}'

# 3. Compare gh-pages content vs what's served
git ls-tree -l origin/gh-pages <path-to-asset>     # what was deployed
curl -sI https://jayravaliya.com/tenor-tui/<path>   # what's live
```

To repair the source config:

```bash
gh api -X PUT repos/jayrav13/tenor-tui/pages \
  -f "source[branch]=gh-pages" -f "source[path]=/"
```

## Commands

```bash
# Install (with dev deps)
poetry install

# Run the app
poetry run tenortui
poetry run tenortui --provider tradier

# Run all tests
poetry run python -m pytest -v

# Run a single test file or test
poetry run python -m pytest tests/test_models.py -v
poetry run python -m pytest tests/test_models.py::test_mid_price -v

# Lint
poetry run ruff check src/ tests/

# Format check (add --fix to auto-format)
poetry run ruff format --check src/ tests/

# Mutation testing (mutmut, pure-logic modules; slow, run on demand)
make mutation                        # mutmut run + per-module score
bin/mutation-score                   # re-print the score from the last run

# Watch CI status for a PR
bin/ci-watch <pr-number>             # Single check
bin/ci-watch <pr-number> --poll      # Poll until pass/fail
bin/ci-watch <pr-number> --poll 15   # Custom interval (seconds)
```

## Git Hooks

This project uses [`pre-commit`](https://pre-commit.com/) for git hooks.

### Setup

```bash
pre-commit install && pre-commit install --hook-type pre-push
```

### What runs

- **Pre-commit:** `ruff check --fix` (lint with auto-fix) and `ruff format` (format in-place) on staged Python files
- **Pre-push:** `python -m pytest` (full test suite)

### Bypass

Use `--no-verify` to skip hooks when needed:

```bash
git commit --no-verify -m "WIP"
git push --no-verify
```

## Architecture

TenorTUI is a Textual-based terminal app for browsing stock options chains. Python 3.11+, packaged with Poetry (poetry-core build backend).

### Provider pattern

Data providers implement the `DataProvider` protocol (`providers/base.py`): `get_quote()`, `get_expirations()`, `get_chain()`. Providers are registered in `providers/__init__.py` via the `PROVIDERS` dict. Currently: Yahoo Finance (default, no auth) and Tradier (requires API key in config). A standalone `batch_quotes()` function in `yahoo.py` fetches multiple quotes in one API call for the Recently Viewed feature.

Provider methods are synchronous — the app wraps them with `asyncio.to_thread()` to keep the UI responsive.

### App flow

`TenorTUI` (app.py) orchestrates everything. On launch:
1. History is loaded from `~/.config/tenor/history.json`; if non-empty, `RecentlyViewed` is shown with live quotes fetched via `batch_quotes()`
2. On ticker submit (search bar or Recently Viewed selection), `_load_ticker` fetches quote + expirations, saves to history, populates `ExpirySelector` tabs
3. When an expiry tab is selected, `_load_chain` fetches and displays the options chain
4. Workers use `@work(exclusive=True, group=...)` — separate groups for ticker, chain, and recent quote loads
5. `_loading_ticker` flag prevents expiry tab events from firing during initial ticker load

### Widget hierarchy

- `TickerBar` — search input + quote display
- `RecentlyViewed` — `ListView` of recently viewed tickers with live prices; posts `TickerBar.TickerSubmitted` on selection
- `ExpirySelector` — `TabbedContent` with one tab per expiration date, posts `ExpirySelected` messages
- `ChainTable` — two `DataTable`s (calls/puts) inside a `VerticalScroll`, with ATM divider row and auto-scroll to ATM
- `StatusBar` — shows provider name, market state and last refresh time; takes an injectable `clock` (defaults to current US/Eastern time) so every market state is testable

### Data models

`models.py` defines `Quote`, `OptionContract` (with optional Greeks), and `OptionsChain`. Greek columns appear dynamically when the provider supplies them.

### Configuration

`config.py` loads YAML from `~/.config/tenor/config.yaml` (falls back to `~/.tenorrc`). Provider can be overridden via `--provider` CLI flag. Each provider declares required fields in `PROVIDER_REQUIRED_FIELDS`. All config options are registered in the `CONFIG_OPTIONS` list in `config.py` — when adding or modifying config options, update this registry to keep `--config-help` output in sync.

### History

`history.py` manages recently viewed tickers in `~/.config/tenor/history.json` — a JSON array of symbols, max 10, most recent first.

### Styling

Textual CSS lives in `src/tenortui/styles/app.tcss`. Widgets also define `DEFAULT_CSS` inline.

### Testing

Tests use `FakeProvider` from `conftest.py` to avoid real API calls. `pytest-asyncio` is used for async test support.

**The suite is hermetic (#100).** An autouse fixture in `conftest.py` fails any test that makes an HTTP request through `requests` or `curl_cffi`. That covers yfinance, which a socket-level block would miss. It records each attempt and checks after the test, so a request swallowed by app code's `except Exception` still fails. It also stubs `tenortui.app.fetch_fundamentals` (returns the quote unchanged) and `tenortui.app.batch_quotes` (returns `[]`), and clears the risk-free-rate cache. A test that needs the real helper sets it explicitly with `monkeypatch.setattr`, mocking the layer below it (e.g. `yf.Ticker`).

**Mutation testing (#96).** Coverage shows a line ran, not that a test would notice it being wrong. `mutmut` (configured in `pyproject.toml`, pure-logic modules only) mutates the code and checks some test fails. Baseline, equivalent mutants and follow-ups: `docs/testing/mutation-baseline.md`. The `Mutation testing` workflow runs weekly and on demand, reports the score to the job summary, and never blocks a merge.

**Every commit must include tests that cover the changes being made.** New features require tests for the new functionality. Bug fixes require a test that reproduces the bug. Refactors must not reduce coverage. CI enforces this — PRs without adequate test coverage should not be merged.

**Coverage policy (#87).** CI enforces both of these:
- **100% line and branch coverage** of `src/tenortui` (`fail_under = 100` in `pyproject.toml`, on every Python version).
- **100% diff coverage:** every line a PR adds or changes must be covered (`diff-cover` against the base branch, Python 3.13 job, report in the job summary). Check locally with `poetry run python -m pytest --cov --cov-report=xml && poetry run diff-cover coverage.xml --compare-branch=origin/main --fail-under=100`.

Reach 100% with tests that assert behaviour, not by excluding code. If a branch can't run, simplify it away. `# pragma: no cover` is for code that genuinely can't run under test (e.g. the uninstalled-package fallback in `__init__.py`), always with a comment saying why. Coverage shows a line ran, not that it's right; see the mutation testing note above.

## Planning

All design docs and implementation plans must be persisted to this repo (under `docs/`) and committed to the feature branch before creating a PR. Plans go in `docs/plans/<YYYY-MM-DD>-<slug>.md`; agent-driven work names them `docs/plans/<YYYY-MM-DD>-<issue#>-<slug>.md`. A plan written only in the PR body does not satisfy this rule: the software engineer agent always commits a plan file (writing a short one when the dispatch gives none), and the code reviewer flags a PR without one.

## Git Workflow

Every change follows this process: Issue -> Branch -> Commit -> PR -> Merge -> Cleanup.

### Agent-driven workflow

The main session coordinates four Claude Code subagents defined in
`.claude/agents/`. Each definition is the source of truth for its role's
commands and report format; the numbered steps below still describe the
conventions they follow.

| Agent | File | Model | Role |
|---|---|---|---|
| Project manager | `project-manager.md` | Sonnet | Files issues (de-duped; one domain, one priority, one size label; splits `size: L`), answers review threads, merges on green and closes out |
| Software engineer | `software-engineer-agent.md` | Opus | Implements one issue test-first in a fresh worktree on `fix/<n>-<slug>`, updates docs, pushes and opens the PR; also does review fixes and main syncs |
| Code reviewer | `code-review-agent.md` | Opus | Posts exactly one adversarial `COMMENT` review per PR, findings as inline `Reviewer:` comments |
| CI watcher | `ci-agent.md` | Haiku | Polls the PR's final head in the foreground and reports PASS / FAIL with failing logs |

Each issue goes through:

1. **PM files the issue** with its labels.
2. **Software engineer implements it** and opens the PR (adds the
   `in progress` label at the start).
3. **Code reviewer posts one review.** Pushes made to address it are never
   re-reviewed.
4. **One review-fix round:** the engineer fixes each finding test-first (or
   explains why not), and the PM answers every thread with the outcome.
5. **CI watcher watches the final head.** Any later push gets a new watcher.
6. **PM merges on green** only when the operator has authorized the merge,
   then closes out the issue (ticks Success Criteria, removes `in progress`).
   Without that authorization, the PR is reported to the operator and waits.

At most **3 issues are in flight** at once (filed and assigned to an engineer
but not yet merged or abandoned). Subagents never touch `main` in the primary
checkout; each engineer dispatch uses its own worktree and Poetry venv and
removes them when done.

### Task Selection & Coordination

When given free reign to pick a task, check GitHub issues for the `in progress` label before selecting. This label indicates another Claude instance is already working on that issue. When you start work on an issue, **add the `in progress` label** to signal to other instances. Remove it when the PR is merged or work is abandoned.

### 1. Create Issue

- Create a GitHub issue describing the work
- Add the `claude` label to issues created by Claude
- For human-created issues: add `claude:reviewed` label after reviewing (not both labels on same issue)
- Include a **Success Criteria** section with testable checkbox items:
  ```markdown
  ## Success Criteria
  - [ ] Feature X works as described
  - [ ] All existing tests pass
  - [ ] New tests added for feature X
  ```
- Note `*Co-authored by Claude*` if applicable

### 2. Create Worktree & Branch

**Always use git worktrees** for feature work. This enables multiple concurrent sessions without conflicts.

```bash
# Use EnterWorktree tool to create an isolated worktree
# This creates a worktree at .claude/worktrees/<name>/ with a dedicated branch
```

Branch naming convention:
```
fix/<issue-number>-<brief-description>
```

Examples:
- `fix/12-add-user-authentication`
- `fix/34-search-api-pagination`

### 3. Commit

Every commit must include:
- `Closes #<issue-number>` in the commit message body
- Co-authorship footer:
  ```
  Co-Authored-By: Claude <noreply@anthropic.com>
  ```

Example:
```
Add user authentication with Devise

Closes #12

Co-Authored-By: Claude <noreply@anthropic.com>
```

### 4. Push & Create PR

- Push branch to origin
- Create PR using `gh pr create`
- Include `*Co-authored by Claude*` in PR body
- Always use **merge commits** (not squash)

### 5. Monitor CI

After pushing a PR, monitor CI status:

```bash
gh pr checks <pr-number> --watch
```

- **All passed**: notify user, provide the local test command (see below), and await instruction to merge
- **Failed**: investigate the failure, propose a fix — do NOT merge

Do NOT merge the PR automatically. Wait for explicit user instruction to merge.

### 5a. Provide Local Test Command

After CI passes, give the user a command to test the feature locally in the worktree. Print the command and copy it to clipboard so they can paste it into a separate terminal:

```bash
# Print the command for the user
echo "cd <worktree-path> && poetry install && poetry run tenortui"

# Copy to clipboard (note: cd may be stripped by sandbox, so ask the user to run it themselves)
! echo -n "cd $(pwd) && poetry install && poetry run tenortui" | pbcopy
```

The `cd` prefix gets stripped by the Claude Code sandbox when using `pbcopy`, so ask the user to run the `!`-prefixed clipboard command themselves.

### 6. Merge PR

After CI passes and user gives explicit instruction:

```bash
gh pr merge <pr-number> --merge
```

### 7. Cleanup (after merge)

1. Delete the remote branch (while still in the worktree session):
   ```bash
   git push origin --delete <branch-name>
   ```

2. **Exit the worktree** using the `ExitWorktree` tool with `action: "remove"` to delete the worktree directory and local branch, then return the session to the main repository on the `main` branch.

3. **Pull latest main** to ensure the local `main` branch includes the merged changes:
   ```bash
   git pull
   ```

Do NOT delete the branch if CI failed — it may be needed for fixes.
