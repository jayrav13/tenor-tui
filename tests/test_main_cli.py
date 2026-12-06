"""`main()`, the `tenortui` console entry point (#83)."""

import sys

import pytest

import tenortui.app as app_mod
from tenortui.config import AppConfig, ConfigError


class RecordingProvider:
    """Stands in for a provider class and records how main() built it."""

    built: list[dict] = []

    def __init__(self, **kwargs):
        RecordingProvider.built.append(kwargs)


@pytest.fixture
def run_main(monkeypatch):
    """Run main() with the given argv and config, never starting the TUI.

    Returns the TenorTUI instance main() would have run (or None if it exited).
    """
    launched = []
    monkeypatch.setattr(app_mod.TenorTUI, "run", lambda self: launched.append(self))
    RecordingProvider.built = []
    # TenorTUI.__init__ looks up the risk-free rate (a FRED network call).
    rate_calls = []

    def fake_rate(fallback, fred_api_key=None):
        rate_calls.append(fred_api_key)
        return fallback, False

    monkeypatch.setattr(app_mod, "get_risk_free_rate", fake_rate)

    def _run(argv, config=None, config_error=None):
        monkeypatch.setattr(sys, "argv", ["tenortui", *argv])

        def fake_load_config(provider_override=None):
            if config_error is not None:
                raise config_error
            return config

        monkeypatch.setattr(app_mod, "load_config", fake_load_config)
        app_mod.main()
        return launched[-1] if launched else None

    _run.rate_calls = rate_calls
    return _run


def test_config_help_prints_options_and_exits_zero(run_main, monkeypatch, capsys):
    called = []
    monkeypatch.setattr(app_mod, "print_config_help", lambda: called.append(True))

    with pytest.raises(SystemExit) as exc_info:
        run_main(["--config-help"])

    assert exc_info.value.code == 0
    assert called == [True]


def test_config_error_exits_one_with_message_on_stderr(run_main, capsys):
    with pytest.raises(SystemExit) as exc_info:
        run_main([], config_error=ConfigError("bad yaml on line 3"))

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == "Configuration error: bad yaml on line 3"
    assert captured.out == ""


def test_tradier_provider_is_built_from_config(run_main, monkeypatch):
    monkeypatch.setitem(app_mod.PROVIDERS, "tradier", RecordingProvider)
    config = AppConfig(
        provider_name="tradier",
        provider_config={"api_key": "k-123", "sandbox": True},
    )

    app = run_main([], config=config)

    assert RecordingProvider.built == [{"api_key": "k-123", "sandbox": True}]
    assert isinstance(app._provider, RecordingProvider)


def test_tradier_sandbox_defaults_to_false(run_main, monkeypatch):
    monkeypatch.setitem(app_mod.PROVIDERS, "tradier", RecordingProvider)
    config = AppConfig(provider_name="tradier", provider_config={"api_key": "k"})

    run_main([], config=config)

    assert RecordingProvider.built == [{"api_key": "k", "sandbox": False}]


def test_default_provider_is_built_without_arguments(run_main, monkeypatch):
    monkeypatch.setitem(app_mod.PROVIDERS, "yahoo", RecordingProvider)

    app = run_main([], config=AppConfig(provider_name="yahoo"))

    assert RecordingProvider.built == [{}]
    assert isinstance(app._provider, RecordingProvider)


def test_app_receives_settings_from_config(run_main, monkeypatch):
    monkeypatch.setitem(app_mod.PROVIDERS, "yahoo", RecordingProvider)
    config = AppConfig(provider_name="yahoo", fred_api_key="fred-xyz")

    app = run_main([], config=config)

    assert app._app_config is config
    assert run_main.rate_calls == ["fred-xyz"]
    assert app._spread_thresholds == config.spread_thresholds
    assert app._greeks_config == config.greeks
    assert app._refresh_config == config.refresh


def test_provider_flag_is_passed_to_load_config(monkeypatch):
    seen = {}

    def fake_load_config(provider_override=None):
        seen["override"] = provider_override
        raise ConfigError("stop here")

    monkeypatch.setattr(app_mod, "load_config", fake_load_config)
    monkeypatch.setattr(sys, "argv", ["tenortui", "--provider", "fixture"])

    with pytest.raises(SystemExit):
        app_mod.main()

    assert seen == {"override": "fixture"}
