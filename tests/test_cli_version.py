"""`tenortui --version` and the package version (#89)."""

import sys
from importlib.metadata import version

import pytest

import tenortui
from tenortui.app import _parse_args


def test_package_version_matches_installed_metadata():
    # __version__ used to be a hardcoded "0.1.0" that never moved with releases.
    assert tenortui.__version__ == version("tenor-tui")


def test_version_flag_prints_version_and_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["tenortui", "--version"])

    with pytest.raises(SystemExit) as exc_info:
        _parse_args()

    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"tenortui {version('tenor-tui')}"


def test_provider_help_names_the_primary_config_path(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["tenortui", "--help"])

    with pytest.raises(SystemExit):
        _parse_args()

    help_text = " ".join(capsys.readouterr().out.split())
    assert "overrides the provider in ~/.config/tenor/config.yaml" in help_text
