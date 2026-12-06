"""The last uncovered branches before fail_under = 100 (#87).

Each test covers real behaviour: guards, empty states and fallbacks that no
earlier test reached. Unreachable branches were simplified away instead.
"""

import math
from types import SimpleNamespace

import pytest
from textual.app import App, ComposeResult
from textual.widgets import DataTable, Input, ListView
from textual.widgets._data_table import ColumnKey

from tenortui.app import TenorTUI
from tenortui.chain_filters import ChainFilters, filter_contracts
from tenortui.config import ConfigError, ConfigOption, _read_config_file
from tenortui.models import OptionContract, OptionsChain
from tenortui.providers import tradier, yahoo
from tenortui.watchlists import Watchlist, WatchlistData, WatchlistItem
from tenortui.widgets.chain_table import ChainTable
from tenortui.widgets.command_palette import CommandPalette
from tenortui.widgets.watchlist_panel import WatchlistPanel
from tenortui.widgets.watchlist_picker import WatchlistManager, WatchlistPicker

# --- Providers ---


def test_tradier_safe_converters_default_on_none():
    assert tradier._safe_float(None) == 0.0
    assert tradier._safe_float(None, 1.5) == 1.5
    assert tradier._safe_int(None) == 0
    assert tradier._safe_int("7") == 7


@pytest.mark.parametrize("missing", [None, math.nan])
def test_yahoo_safe_converters_default_on_none_and_nan(missing):
    assert yahoo._safe_int(missing) == 0
    assert yahoo._safe_int(missing, 3) == 3
    assert yahoo._safe_float(missing) == 0.0
    assert yahoo._safe_float(missing, 2.5) == 2.5


def test_fetch_fundamentals_returns_quote_unchanged_when_yahoo_fails(
    sample_quote, monkeypatch
):
    def boom(symbol):
        raise RuntimeError("yahoo down")

    monkeypatch.setattr(yahoo.yf, "Ticker", boom)
    assert yahoo.fetch_fundamentals(sample_quote) is sample_quote
    assert sample_quote.pe_ratio is None


# --- Config ---


def test_invalid_yaml_raises_config_error(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("default: [unclosed\n")
    with pytest.raises(ConfigError, match="Failed to parse"):
        _read_config_file(path)


def test_config_help_prints_option_condition(monkeypatch, capsys):
    from tenortui import config

    # A top-level option with a condition prints it under the description.
    opt = ConfigOption(
        key="mode",
        type_name="str",
        default="live",
        description="Data mode.",
        condition="Only used with the tradier provider.",
    )
    monkeypatch.setattr(config, "CONFIG_OPTIONS", [opt])
    config.print_config_help()
    lines = capsys.readouterr().out.splitlines()
    i = lines.index('mode (str, default: "live")')
    assert lines[i + 1 : i + 3] == [
        "  Data mode.",
        "  Only used with the tradier provider.",
    ]


# --- Chain filters ---


def _contract(strike, side="call", volume=100, oi=500, delta=None):
    return OptionContract(
        contract_symbol=f"X{strike}{side[0]}",
        option_type=side,
        strike=strike,
        bid=1.0,
        ask=1.2,
        last_price=1.1,
        volume=volume,
        open_interest=oi,
        implied_volatility=0.3,
        delta=delta,
        gamma=None,
        theta=None,
        vega=None,
        rho=None,
    )


@pytest.mark.parametrize("side", [None, "both"])
def test_moneyness_filter_needs_a_known_side(side):
    # Without a call/put side, ITM/OTM is undefined, so moneyness doesn't filter.
    contracts = [_contract(90.0), _contract(110.0)]
    kept = filter_contracts(contracts, ChainFilters(moneyness="itm"), 100.0, side)
    assert kept == contracts


# --- Command palette ---


class PaletteApp(App):
    def __init__(self):
        super().__init__()
        self.commands = []

    def compose(self) -> ComposeResult:
        yield CommandPalette()

    def on_command_palette_command_submitted(self, event):
        self.commands.append(event.command)


@pytest.mark.asyncio
async def test_empty_palette_submit_closes_without_command():
    app = PaletteApp()
    async with app.run_test() as pilot:
        palette = app.query_one(CommandPalette)
        palette.open()
        await pilot.pause()
        palette.on_input_submitted(Input.Submitted(Input(), "   "))
        await pilot.pause()
        assert palette.display is False
    assert app.commands == []


# --- Chain table ---


class TableApp(App):
    def compose(self) -> ComposeResult:
        yield ChainTable()


@pytest.mark.asyncio
async def test_high_open_interest_and_missing_delta_cells():
    chain = OptionsChain(
        symbol="X",
        expiration="2026-04-17",
        calls=[
            _contract(95.0, oi=100, delta=0.6),
            _contract(100.0, oi=100, delta=None),  # Greek columns, no delta
            _contract(105.0, oi=5_000, delta=0.3),  # > 2x median OI
        ],
        puts=[],
    )
    app = TableApp()
    async with app.run_test():
        table_widget = app.query_one(ChainTable)
        await table_widget.display_chain(chain, current_price=100.0)
        calls = table_widget.query(DataTable).first()
        rows = [calls.get_row_at(i) for i in range(calls.row_count)]
        by_strike = {str(r[0]): r for r in rows if not str(r[0]).startswith("──")}
        oi_col = 7
        delta_col = 9
        assert getattr(by_strike["105.00"][oi_col], "style", None)  # highlighted
        assert isinstance(by_strike["95.00"][oi_col], str)  # plain
        assert by_strike["100.00"][delta_col] == ""


@pytest.mark.asyncio
async def test_header_click_before_any_chain_only_sets_sort():
    app = TableApp()
    async with app.run_test():
        widget = app.query_one(ChainTable)
        event = SimpleNamespace(column_key=ColumnKey("vol"))
        widget.on_data_table_header_selected(event)
        assert widget._sort_column == "vol"
        assert widget._last_chain is None


# --- Watchlist panel ---


class PanelApp(App):
    def __init__(self):
        super().__init__()
        self.changes = []

    def compose(self) -> ComposeResult:
        yield WatchlistPanel()

    def on_watchlist_panel_watchlist_changed(self, event):
        self.changes.append(event.index)


@pytest.mark.asyncio
async def test_panel_before_data_is_inert():
    app = PanelApp()
    async with app.run_test():
        panel = app.query_one(WatchlistPanel)
        panel._rebuild_tabs()
        panel._rebuild_list()
        assert panel.get_selected_item() is None
        # A tab click with no data still switches index and notifies.
        btn = SimpleNamespace(id="wl-tab-0")
        panel.on_button_pressed(SimpleNamespace(button=btn))
    assert app.changes == [0]


@pytest.mark.asyncio
async def test_panel_empty_list_has_no_selection():
    app = PanelApp()
    async with app.run_test() as pilot:
        panel = app.query_one(WatchlistPanel)
        panel.set_watchlists(WatchlistData(watchlists=[Watchlist(name="Empty")]))
        await pilot.pause()
        assert panel.query_one(ListView).index is None


@pytest.mark.parametrize("sort_key", [None, "symbol"])
def test_unmounted_panel_derives_items_from_data(sort_key):
    # Before mount, _flat_items is empty and lookups fall back to the data.
    panel = WatchlistPanel()
    panel._watchlist_data = WatchlistData(
        watchlists=[
            Watchlist(
                name="W",
                items=[WatchlistItem(type="equity", symbol=s) for s in ("B", "A")],
            )
        ]
    )
    panel._sort_key = sort_key
    first = panel._get_item_at_flat_index(0)
    assert first.symbol == ("A" if sort_key == "symbol" else "B")
    assert panel._get_item_at_flat_index(2) is None
    assert panel._get_item_at_flat_index(-1) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("sort_key", [None, "symbol"])
async def test_panel_index_past_end_is_none(sort_key):
    data = WatchlistData(
        watchlists=[
            Watchlist(
                name="W",
                items=[WatchlistItem(type="equity", symbol=s) for s in ("B", "A")],
            )
        ]
    )
    app = PanelApp()
    async with app.run_test() as pilot:
        panel = app.query_one(WatchlistPanel)
        panel.set_watchlists(data)
        panel._sort_key = sort_key
        await pilot.pause()
        assert panel._get_item_at_flat_index(0) is not None
        assert panel._get_item_at_flat_index(99) is None
        assert panel._get_item_at_flat_index(-1) is None


# --- Watchlist picker and manager: guards the focused Input normally hides ---


class ModalApp(App):
    def __init__(self, screen):
        super().__init__()
        self._modal = screen
        self.results = []

    def compose(self) -> ComposeResult:
        yield from ()

    def on_mount(self):
        self.push_screen(self._modal, callback=self.results.append)


def _data(*names):
    return WatchlistData(watchlists=[Watchlist(name=n) for n in names])


@pytest.mark.asyncio
async def test_picker_guards_while_creating():
    picker = WatchlistPicker(_data("A", "B"))
    app = ModalApp(picker)
    async with app.run_test() as pilot:
        await pilot.pause()
        picker.action_new_watchlist()
        await pilot.pause()
        inp = picker.query_one("#picker-new-input", Input)
        inp.value = "typed"
        picker.action_new_watchlist()  # already creating: input untouched
        assert inp.value == "typed"
        lv = picker.query_one(ListView)
        index = lv.index
        picker.action_cursor_down()
        picker.action_cursor_up()
        assert lv.index == index
        picker.on_list_view_selected(SimpleNamespace())  # ignored
        picker.on_input_submitted(Input.Submitted(inp, "  "))  # empty: ignored
        await pilot.pause()
    assert app.results == []


@pytest.mark.asyncio
async def test_manager_guards_while_editing():
    data = _data("A", "B")
    manager = WatchlistManager(data)
    app = ModalApp(manager)
    async with app.run_test() as pilot:
        await pilot.pause()
        manager.action_new_watchlist()
        await pilot.pause()
        inp = manager.query_one("#manager-input", Input)
        inp.value = "typed"
        manager.action_new_watchlist()
        manager.action_rename_watchlist()
        manager.action_delete_watchlist()
        lv = manager.query_one(ListView)
        index = lv.index
        manager.action_cursor_up()
        manager.action_cursor_down()
        assert lv.index == index
        assert inp.value == "typed"
        assert manager._editing == "new"
        assert [w.name for w in data.watchlists] == ["A", "B"]


@pytest.mark.asyncio
async def test_manager_rename_with_no_selection_is_noop():
    data = _data("A", "B")
    manager = WatchlistManager(data)
    app = ModalApp(manager)
    async with app.run_test() as pilot:
        await pilot.pause()
        manager._editing = "rename"
        manager.query_one(ListView).index = None
        manager.on_input_submitted(Input.Submitted(Input(), "Z"))
        await pilot.pause()
        assert manager._editing is None
    assert [w.name for w in data.watchlists] == ["A", "B"]


@pytest.mark.asyncio
async def test_manager_submit_in_unknown_mode_just_closes_input():
    data = _data("A")
    manager = WatchlistManager(data)
    app = ModalApp(manager)
    async with app.run_test() as pilot:
        await pilot.pause()
        manager._editing = None
        manager.on_input_submitted(Input.Submitted(Input(), "Z"))
        await pilot.pause()
        assert not manager.query_one("#manager-input", Input).display
    assert [w.name for w in data.watchlists] == ["A"]


# --- App ---


@pytest.fixture
def quiet_app(fake_provider, monkeypatch):
    monkeypatch.setattr(
        "tenortui.app.migrate_from_history",
        lambda: WatchlistData(watchlists=[Watchlist(name="Default")]),
    )
    monkeypatch.setattr("tenortui.app.save_watchlists", lambda data, **kw: None)
    return TenorTUI(provider=fake_provider)


@pytest.mark.asyncio
async def test_focus_helpers_survive_missing_widgets(quiet_app):
    """Both focus helpers tolerate their widget already being gone (#94)."""
    app = quiet_app
    async with app.run_test() as pilot:
        panel = app.query_one(WatchlistPanel)
        panel.display = True
        await panel.query_one(ListView).remove()
        await app.query_one(ChainTable).remove()
        await pilot.pause()
        app._focus_first_table()
        app._fetch_watchlist_quotes(focus=True)
        await app.workers.wait_for_complete()


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["j", "k", "g", "G"])
async def test_vim_keys_ignored_off_tables_and_lists(quiet_app, key):
    app = quiet_app
    async with app.run_test() as pilot:
        app.set_focus(None)
        await pilot.press(key)
        assert app.focused is None


@pytest.mark.asyncio
async def test_remove_ignored_when_focus_is_another_list(quiet_app):
    """A ListView outside the watchlist panel (e.g. the picker) can't remove
    panel items."""
    app = quiet_app
    data = app._watchlist_data
    data.watchlists[0].items.append(WatchlistItem(type="equity", symbol="AAPL"))
    async with app.run_test() as pilot:
        app.query_one(WatchlistPanel).display = True
        app.push_screen(WatchlistPicker(data))
        await pilot.pause()
        app.screen.query_one(ListView).focus()
        await pilot.pause()
        app._action_remove_from_watchlist()
    assert [i.symbol for i in data.watchlists[0].items] == ["AAPL"]
