"""SettingsScreen validation, guards and early exits (#86)."""

import pytest
import yaml
from textual.app import App, ComposeResult
from textual.widgets import Input, Static

from tenortui.config import AppConfig, GreeksConfig, RefreshConfig, SpreadThresholds
from tenortui.widgets.settings_screen import (
    SettingRow,
    SettingsScreen,
    _get_current_value,
    _safe_id,
)


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    monkeypatch.setattr(
        "tenortui.widgets.settings_screen.resolve_config_path", lambda: path
    )
    monkeypatch.setattr("tenortui.config.resolve_config_path", lambda: path)
    return path


class Host(App):
    def __init__(self, config):
        super().__init__()
        self._config = config
        self.dismissed = []

    def compose(self) -> ComposeResult:
        yield from ()

    def on_mount(self):
        self.push_screen(SettingsScreen(self._config), callback=self.dismissed.append)


async def open_settings(pilot):
    await pilot.pause()
    screen = pilot.app.screen
    assert isinstance(screen, SettingsScreen)
    return screen


def row(screen, key) -> SettingRow:
    return next(r for r in screen._rows if r.key == key)


def goto(screen, key):
    for r in screen._rows:
        r.remove_class("focused")
    screen._cursor_index = screen._rows.index(row(screen, key))
    screen._rows[screen._cursor_index].add_class("focused")


def status(screen) -> str:
    return screen.query_one("#settings-status", Static).render().plain


async def edit(pilot, screen, key, text):
    goto(screen, key)
    await pilot.press("enter")
    await pilot.pause()
    field = screen.query_one(f"#edit-{_safe_id(key)}", Input)
    field.value = text
    await pilot.press("enter")
    await pilot.pause()


# --- Validation ---


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("refresh.regular", "0"),
        ("refresh.regular", "-5"),
        ("refresh.regular", "1.5"),
        ("refresh.regular", "soon"),
        ("spread_thresholds.tight", "0"),
        ("spread_thresholds.tight", "-0.1"),
        ("spread_thresholds.tight", "wide"),
    ],
)
async def test_invalid_numbers_are_rejected(config_path, key, bad):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        before = row(screen, key).current_value
        await edit(pilot, screen, key, bad)
        r = row(screen, key)
        assert r.current_value == before
        assert not r.is_editing
        assert f"Invalid value for {key}" in status(screen)
        assert f"positive {r.type_name}" in status(screen)


@pytest.mark.asyncio
async def test_valid_float_is_accepted(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await edit(pilot, screen, "spread_thresholds.tight", "0.07")
        r = row(screen, "spread_thresholds.tight")
        assert r.current_value == "0.07"
        assert r.has_class("modified")


@pytest.mark.asyncio
async def test_editing_back_to_original_clears_modified(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        original = row(screen, "refresh.closed").current_value
        await edit(pilot, screen, "refresh.closed", "999")
        assert row(screen, "refresh.closed").has_class("modified")
        await edit(pilot, screen, "refresh.closed", original)
        assert not row(screen, "refresh.closed").has_class("modified")
        assert "modified" not in screen.query_one("#settings-title").render().plain


@pytest.mark.asyncio
async def test_text_field_accepts_any_value(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await edit(pilot, screen, "fred_api_key", "abc123")
        assert row(screen, "fred_api_key").current_value == "abc123"


# --- Display ---


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("api_key", "shown"),
    [("abcd1234", "****1234"), ("abc", "****"), ("", "(not set)")],
)
async def test_tradier_api_key_is_masked(config_path, api_key, shown):
    config_path.write_text(yaml.safe_dump({"tradier": {"api_key": api_key}}))
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        r = row(screen, "tradier.api_key")
        assert r.current_value == api_key
        assert r._display_value() == shown


def test_unknown_key_has_empty_value():
    assert _get_current_value(AppConfig(provider_name="yahoo"), "nope") == ""


@pytest.mark.asyncio
async def test_unknown_provider_cycles_to_first_known(config_path):
    app = Host(AppConfig(provider_name="legacy-provider"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        goto(screen, "default")
        await pilot.press("enter")
        await pilot.pause()
        from tenortui.config import KNOWN_PROVIDERS

        assert row(screen, "default").current_value == sorted(KNOWN_PROVIDERS)[0]


# --- Guards while editing or in command mode ---


@pytest.mark.asyncio
async def test_navigation_and_commands_blocked_while_editing(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        goto(screen, "refresh.regular")
        idx = screen._cursor_index
        await pilot.press("enter")
        await pilot.pause()
        assert row(screen, "refresh.regular").is_editing

        # Keys are swallowed by on_key; the actions also guard themselves.
        for key in ("j", "k", "colon", "comma"):
            await pilot.press(key)
        screen.action_cursor_down()
        screen.action_cursor_up()
        screen.action_open_command()
        screen.action_close()
        screen.action_edit()  # already editing: no second input
        await pilot.pause()

        assert screen._cursor_index == idx
        assert not screen._command_mode
        assert app.dismissed == []
        assert len(screen.query(f"#edit-{_safe_id('refresh.regular')}")) == 1


@pytest.mark.asyncio
async def test_navigation_and_edit_blocked_in_command_mode(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await pilot.press("colon")
        await pilot.pause()
        assert screen._command_mode
        idx = screen._cursor_index

        for key in ("j", "k", "comma"):
            await pilot.press(key)
        screen.action_cursor_down()
        screen.action_cursor_up()
        screen.action_edit()
        screen.action_close()
        await pilot.pause()

        assert screen._cursor_index == idx
        assert not any(r.is_editing for r in screen._rows)
        assert app.dismissed == []


@pytest.mark.asyncio
async def test_no_current_row_is_handled(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        screen._cursor_index = len(screen._rows)  # out of range
        assert screen._current_row is None
        screen.action_edit()
        screen.action_open_command()
        assert screen._command_mode


@pytest.mark.asyncio
async def test_row_edit_methods_are_safe_when_not_editing(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        r = row(screen, "refresh.regular")
        r.cancel_edit()  # no-op
        assert r.confirm_edit("123") is True  # not editing: accepted, unchanged
        assert r.current_value != "123"


@pytest.mark.asyncio
async def test_row_tolerates_edit_input_already_gone(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        r = row(screen, "refresh.regular")
        for finish in (r.cancel_edit, lambda: r.confirm_edit("45")):
            r.start_edit()
            await pilot.pause()
            await r.query_one(Input).remove()
            finish()
            assert not r.is_editing
            assert r.query_one(f"#val-{_safe_id(r.key)}").display
        assert r.current_value == "45"


# --- Commands and input routing ---


@pytest.mark.asyncio
async def test_unknown_and_empty_commands(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await pilot.press("colon")
        await pilot.pause()
        await pilot.press(*"zz", "enter")
        await pilot.pause()
        assert status(screen) == "Unknown command: :zz"
        assert not screen._command_mode

        await pilot.press("colon")
        await pilot.pause()
        await pilot.press("enter")  # empty: just closes the bar
        await pilot.pause()
        assert not screen._command_mode
        assert app.dismissed == []


@pytest.mark.asyncio
async def test_submits_from_unrelated_inputs_are_ignored(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        before = [r.current_value for r in screen._rows]
        for input_id in (None, "something-else", "edit-no_such_key"):
            screen.on_input_submitted(Input.Submitted(Input(id=input_id), "7"))
        assert [r.current_value for r in screen._rows] == before
        assert status(screen) == ""


@pytest.mark.asyncio
async def test_q_after_w_returns_saved_config(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await edit(pilot, screen, "refresh.regular", "15")
        screen._execute_command("w")
        assert "Settings saved." in status(screen)
        screen._execute_command("q")
        await pilot.pause()
    assert len(app.dismissed) == 1
    assert app.dismissed[0].refresh.regular == 15


@pytest.mark.asyncio
async def test_w_reports_provider_change(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        goto(screen, "default")
        await pilot.press("enter")
        await pilot.pause()
        screen._execute_command("w")
        new = row(screen, "default").current_value
        assert f"Provider changed to {new} — restart to apply." in status(screen)
    assert yaml.safe_load(config_path.read_text())["default"] == new


# --- Building the updated config ---


@pytest.mark.asyncio
async def test_wq_builds_tradier_config(config_path):
    config_path.write_text(
        yaml.safe_dump({"tradier": {"api_key": "key-9876", "sandbox": True}})
    )
    start = AppConfig(
        provider_name="tradier",
        provider_config={"api_key": "key-9876", "sandbox": True},
        spread_thresholds=SpreadThresholds(tight=0.04, moderate=0.12),
        greeks=GreeksConfig(enabled=True, risk_free_rate=0.03),
        fred_api_key=None,
        refresh=RefreshConfig(regular=20, extended=40, closed=600),
    )
    app = Host(start)
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        await edit(pilot, screen, "refresh.extended", "45")
        screen._execute_command("wq")
        await pilot.pause()

    (result,) = app.dismissed
    assert result.provider_name == "tradier"
    assert result.provider_config == {"api_key": "key-9876", "sandbox": True}
    assert result.spread_thresholds == SpreadThresholds(tight=0.04, moderate=0.12)
    assert result.greeks == GreeksConfig(enabled=True, risk_free_rate=0.03)
    assert result.fred_api_key is None
    assert result.refresh == RefreshConfig(regular=20, extended=45, closed=600)
    assert yaml.safe_load(config_path.read_text())["refresh"] == {"extended": 45}


def test_missing_row_value_is_empty(config_path):
    screen = SettingsScreen(AppConfig(provider_name="yahoo"))
    assert screen._get_row_value("no.such.key") == ""


@pytest.mark.parametrize(
    ("value", "type_name", "expected"),
    [
        ("true", "bool", True),
        ("false", "bool", False),
        ("30", "int", 30),
        ("0.05", "float", 0.05),
        ("abc", "str", "abc"),
    ],
)
def test_coerce_value(value, type_name, expected):
    assert SettingsScreen._coerce_value(value, type_name) == expected


class FakeKey:
    def __init__(self, key):
        self.key = key
        self.prevented = self.stopped = False

    def prevent_default(self):
        self.prevented = True

    def stop(self):
        self.stopped = True


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["command", "edit"])
async def test_on_key_swallows_bindings_when_input_lost_focus(config_path, mode):
    # The focused Input normally eats printable keys first; this guard covers
    # the case where focus has moved off the input mid-edit/command.
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        if mode == "command":
            screen.action_open_command()
        else:
            goto(screen, "refresh.regular")
            screen.action_edit()
        await pilot.pause()
        for key in ("j", "k", "colon", "comma"):
            ev = FakeKey(key)
            screen.on_key(ev)
            assert ev.prevented and ev.stopped, key
        ev = FakeKey("x")
        screen.on_key(ev)
        assert not ev.prevented


@pytest.mark.asyncio
async def test_cursor_down_stops_at_last_row(config_path):
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        last = len(screen._rows) - 1
        goto(screen, screen._rows[last].key)
        screen.action_cursor_down()
        assert screen._cursor_index == last


@pytest.mark.asyncio
async def test_screen_with_no_options_mounts(config_path, monkeypatch):
    monkeypatch.setattr("tenortui.widgets.settings_screen.CONFIG_OPTIONS", [])
    app = Host(AppConfig(provider_name="yahoo"))
    async with app.run_test() as pilot:
        screen = await open_settings(pilot)
        assert screen._rows == []
        assert screen._current_row is None
        assert screen.query_one("#settings-title").render().plain == "Settings"
