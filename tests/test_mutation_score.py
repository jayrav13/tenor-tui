"""bin/mutation-score parses mutmut results into a per-module table (#96)."""

import importlib.machinery
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "mutation-score"

RESULTS = """\
    tenortui.greeks.x_calculate_european__mutmut_1: killed
    tenortui.greeks.x_calculate_european__mutmut_2: killed
    tenortui.greeks.x_calculate_european__mutmut_3: survived
    tenortui.providers.yahoo.xǁYahooProviderǁget_quote__mutmut_1: survived
    tenortui.providers.yahoo.x_batch_quotes__mutmut_4: killed
    tenortui.market_hours.x__to_et__mutmut_2: suspicious
    tenortui.config.x_load_config__mutmut_9: not checked
    some unrelated line
"""


def _load():
    loader = importlib.machinery.SourceFileLoader("mutation_score", str(SCRIPT))
    spec = importlib.util.spec_from_loader("mutation_score", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def score(monkeypatch):
    mod = _load()

    def fake_run(cmd, **kw):
        assert cmd == ["mutmut", "results", "--all", "true"]
        return subprocess.CompletedProcess(cmd, 0, stdout=RESULTS)

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    return mod


def test_table_per_module_sorted_weakest_first(score, capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["mutation-score"])
    assert score.main() == 0
    out = capsys.readouterr().out
    rows = [line for line in out.splitlines() if line.startswith("| `")]
    assert rows == [
        "| `tenortui.market_hours` | 0 | 1 | 0.0% |",
        "| `tenortui.providers.yahoo` | 1 | 2 | 50.0% |",
        "| `tenortui.greeks` | 2 | 3 | 66.7% |",
    ]
    assert "| **Total** | **3** | **6** | **50.0%** |" in out
    # "not checked" (partial run) is reported but excluded from the score.
    assert "`tenortui.config`" not in out
    assert "Statuses: killed 3, survived 2, suspicious 1, not checked 1" in out


def test_summary_written_to_github_step_summary(score, tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr("sys.argv", ["mutation-score", "--summary"])
    assert score.main() == 0
    assert "## Mutation score" in summary.read_text()


def test_no_results_is_an_error(score, monkeypatch, capsys):
    monkeypatch.setattr(
        score.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, stdout=""),
    )
    monkeypatch.setattr("sys.argv", ["mutation-score"])
    assert score.main() == 1
    assert "run `mutmut run` first" in capsys.readouterr().err
