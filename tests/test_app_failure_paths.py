"""Error, fallback and dispatch branches in app.py (#85).

Covers the watchlist worker's partial failures, settings-close handling,
auto-refresh dispatch, command-palette commands, vim keys on the watchlist,
and the chain-table contract lookup's early exits.
"""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from textual.widgets import DataTable, ListView

import tenortui.app as app_mod
from tenortui.app import TenorTUI
from tenortui.config import AppConfig, GreeksConfig
from tenortui.exceptions import ProviderError
from tenortui.watchlists import Watchlist, WatchlistData, WatchlistItem
from tenortui.widgets.chain_table import ChainTable
from tenortui.widgets.help_overlay import HelpOverlay
from tenortui.widgets.settings_screen import SettingsScreen
from tenortui.widgets.watchlist_panel import WatchlistPanel


@pytest.fixture
def saves(monkeypatch):
    """Record watchlist saves instead of writing ~/.config."""
    calls = []
    monkeypatch.setattr(
        "tenortui.app.save_watchlists", lambda data, **kw: calls.append(data)
    )
    return calls


def _with_watchlists(monkeypatch, *watchlists):
    data = WatchlistData(watchlists=list(watchlists) or [Watchlist(name="Default")])
    monkeypatch.setattr("tenortui.app.migrate_from_history", lambda: data)
    return data


def _record(app, *names):
    """Replace worker/helper methods on *app* with call recorders."""
    calls = []
    for name in names:
        setattr(app, name, lambda *a, _n=name, **k: calls.append((_n, a, k)))
    return calls


# --- _fetch_watchlist_quotes: partial failures ---


class FlakyChainProvider:
    """Chain fetch fails for one symbol and succeeds for the others."""

    name = "flaky"

    def __init__(self, quote, chain):
        self._quote = quote
        self._chain = chain
        self.chain_requests = []

    def get_quote(self, symbol):
        return self._quote

    def get_expirations(self, symbol):
        return [self._chain.expiration]

    def get_chain(self, symbol, expiration):
        self.chain_requests.append((symbol, expiration))
        if symbol == "BAD":
            raise ProviderError("chain down")
        return self._chain


@pytest.mark.asyncio
async def test_watchlist_skips_contract_groups_whose_chain_fails(
    sample_quote, sample_chain, monkeypatch, saves
):
    exp = sample_chain.expiration
    _with_watchlists(
        monkeypatch,
        Watchlist(
            name="Default",
            items=[
                WatchlistItem(
                    type="option",
                    symbol="AAPL",
                    strike=200.0,
                    option_type="call",
                    expiration=exp,
                ),
                WatchlistItem(
                    type="option",
                    symbol="BAD",
                    strike=10.0,
                    option_type="put",
                    expiration=exp,
                ),
            ],
        ),
    )
    provider = FlakyChainProvider(sample_quote, sample_chain)
    received = []
    # Patch the class before mount: mounting starts the (exclusive) watchlist
    # worker, and calling it again would cancel that run mid-flight.
    monkeypatch.setattr(
        WatchlistPanel,
        "update_contract_quotes",
        lambda self, contracts: received.append(contracts),
    )
    app = TenorTUI(provider=provider)
    async with app.run_test():
        await app.workers.wait_for_complete()

    assert ("BAD", exp) in provider.chain_requests
    assert len(received) == 1
    assert set(received[0]) == {("AAPL", exp)}
    assert received[0][("AAPL", exp)] == sample_chain.calls + sample_chain.puts


@pytest.mark.asyncio
async def test_watchlist_changed_saves_index_and_refetches(
    fake_provider, monkeypatch, saves
):
    data = _with_watchlists(monkeypatch, Watchlist(name="One"), Watchlist(name="Two"))
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        await app.workers.wait_for_complete()
        calls = _record(app, "_fetch_watchlist_quotes")
        saves.clear()
        app.on_watchlist_panel_watchlist_changed(WatchlistPanel.WatchlistChanged(1))

    assert data.active_index == 1
    assert saves == [data]
    assert calls == [("_fetch_watchlist_quotes", (), {"focus": True})]


# --- _on_settings_closed ---


@pytest.mark.asyncio
async def test_settings_cancel_restarts_refresh_only_when_enabled(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        calls = _record(app, "_start_auto_refresh", "_load_chain")
        app._current_symbol = "AAPL"
        app._auto_refresh_enabled = True
        app._on_settings_closed(None)
        app._auto_refresh_enabled = False
        app._on_settings_closed(None)

    assert [c[0] for c in calls] == ["_start_auto_refresh"]


@pytest.mark.asyncio
async def test_settings_saved_applies_config_and_reloads_chain(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    rate_calls = []

    def fake_rate(fallback, fred_api_key=None):
        rate_calls.append(fred_api_key)
        return 0.0391, True

    monkeypatch.setattr(app_mod, "get_risk_free_rate", fake_rate)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        rate_calls.clear()  # ignore the constructor's lookup
        calls = _record(app, "_load_chain", "_start_auto_refresh")
        app._current_symbol = "AAPL"
        app._current_expiration = "2026-03-21"
        app._auto_refresh_enabled = False
        new = replace(app._app_config, fred_api_key="new-key")
        app._on_settings_closed(new)

        assert app._app_config is new
        assert app._risk_free_rate == 0.0391
        assert app._risk_free_rate_is_live is True

    assert rate_calls == ["new-key"]
    assert calls == [("_load_chain", ("AAPL", "2026-03-21"), {})]


@pytest.mark.asyncio
async def test_settings_saved_same_fred_key_skips_rate_lookup(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    rate_calls = []
    monkeypatch.setattr(
        app_mod,
        "get_risk_free_rate",
        lambda fallback, fred_api_key=None: rate_calls.append(1) or (0.05, False),
    )
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        rate_calls.clear()
        calls = _record(app, "_load_chain", "_start_auto_refresh")
        app._auto_refresh_enabled = False
        app._on_settings_closed(AppConfig(provider_name="fake"))

    # No symbol loaded, same (empty) FRED key: nothing to refetch or reload.
    assert rate_calls == []
    assert calls == []


# --- _on_auto_refresh ---


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("symbol", "expiration", "enabled", "expected"),
    [
        (
            "AAPL",
            "2026-03-21",
            True,
            ["_load_chain", "_fetch_watchlist_quotes", "_start_auto_refresh"],
        ),
        (
            "AAPL",
            None,
            True,
            ["_load_ticker", "_fetch_watchlist_quotes", "_start_auto_refresh"],
        ),
        (None, None, True, ["_fetch_watchlist_quotes", "_start_auto_refresh"]),
        ("AAPL", "2026-03-21", False, []),
    ],
)
async def test_auto_refresh_dispatch(
    fake_provider, monkeypatch, saves, symbol, expiration, enabled, expected
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        calls = _record(
            app,
            "_load_chain",
            "_load_ticker",
            "_fetch_watchlist_quotes",
            "_start_auto_refresh",
        )
        app._current_symbol = symbol
        app._current_expiration = expiration
        app._auto_refresh_enabled = enabled
        app._on_auto_refresh()

    assert [c[0] for c in calls] == expected


# --- Command palette ---


def _command(app, text):
    app.on_command_palette_command_submitted(SimpleNamespace(command=text))


@pytest.mark.asyncio
async def test_command_palette_help_settings_watchlist(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        _command(app, "help")
        await pilot.pause()
        assert isinstance(app.screen, HelpOverlay)
        app.pop_screen()

        _command(app, "  Settings ")
        await pilot.pause()
        assert isinstance(app.screen, SettingsScreen)
        app.pop_screen()
        await pilot.pause()

        app.query_one(WatchlistPanel).display = False
        _command(app, "wl")
        assert app.query_one(WatchlistPanel).display is True
        assert app.query_one(ChainTable).display is False


@pytest.mark.asyncio
async def test_command_palette_filters(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    notes = []
    monkeypatch.setattr(app, "notify", lambda msg, **kw: notes.append((msg, kw)))
    async with app.run_test():
        calls = _record(app, "_load_chain")
        table = app.query_one(ChainTable)

        _command(app, "filter itm")  # no symbol loaded: filter set, no reload
        assert table._filters.moneyness == "itm"
        assert calls == []

        app._current_symbol = "AAPL"
        app._current_expiration = "2026-03-21"
        _command(app, "f clear")
        assert not table._filters.is_active
        assert calls == [("_load_chain", ("AAPL", "2026-03-21"), {})]

        _command(app, "filter bogus")
        assert notes == [("Unknown filter: bogus", {"severity": "warning"})]
        assert len(calls) == 1  # unknown filter does not reload

        _command(app, "filter")  # no argument: ignored
        assert len(calls) == 1


@pytest.mark.asyncio
async def test_command_palette_search_and_unknown(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        calls = _record(app, "_load_ticker")
        _command(app, "s msft")
        assert app._current_symbol == "MSFT"
        _command(app, "search")  # no argument: ignored
        _command(app, "nonsense")  # unknown command: ignored
    assert calls == [("_load_ticker", ("MSFT",), {})]


@pytest.mark.asyncio
async def test_command_palette_quit(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        exits = _record(app, "exit")
        _command(app, "q")
    assert exits == [("exit", (), {})]


# --- Vim keys on the watchlist ListView ---


def _three_equities():
    return Watchlist(
        name="Default",
        items=[
            WatchlistItem(type="equity", symbol=s) for s in ("AAPL", "MSFT", "NVDA")
        ],
    )


@pytest.mark.asyncio
async def test_vim_keys_move_watchlist_cursor(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch, _three_equities())
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        await app.workers.wait_for_complete()
        lv = app.query_one(WatchlistPanel).query_one(ListView)
        lv.focus()
        await pilot.pause()
        last = len(lv.children) - 1

        await pilot.press("G")
        assert lv.index == last
        await pilot.press("k")
        assert lv.index == last - 1
        await pilot.press("g")
        assert lv.index == 0
        await pilot.press("j")
        assert lv.index == 1


@pytest.mark.asyncio
async def test_G_on_empty_watchlist_is_harmless(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        lv = app.query_one(WatchlistPanel).query_one(ListView)
        lv.clear()
        lv.focus()
        await pilot.pause()
        await pilot.press("G")
        assert lv.index is None


@pytest.mark.asyncio
async def test_h_and_l_move_focus(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        calls = _record(app, "action_focus_next", "action_focus_previous")
        app.set_focus(None)
        await pilot.press("l")
        await pilot.press("h")
    assert [c[0] for c in calls] == ["action_focus_next", "action_focus_previous"]


@pytest.mark.asyncio
async def test_S_cycles_watchlist_sort(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch, _three_equities())
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        panel = app.query_one(WatchlistPanel)
        app.set_focus(None)
        await pilot.press("S")
        assert panel._sort_key == "symbol"


# --- Chain-table contract lookup and removal early exits ---


async def _load_chain_view(app, pilot):
    app._current_symbol = "AAPL"
    app._load_ticker("AAPL")
    await app.workers.wait_for_complete()
    await pilot.pause()
    return list(app.query_one(ChainTable).query(DataTable))


@pytest.mark.asyncio
async def test_contract_lookup_reads_put_table(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        calls_table, puts_table = await _load_chain_view(app, pilot)
        puts_table.focus()
        puts_table.move_cursor(row=0)
        await pilot.pause()
        item = app._get_contract_from_chain_table()
    assert item is not None
    assert item.option_type == "put"
    assert item.strike == 200.0


@pytest.mark.asyncio
async def test_contract_lookup_returns_none_off_contract_rows(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        calls_table, _ = await _load_chain_view(app, pilot)

        # Focus elsewhere: not a table.
        app.set_focus(None)
        assert app._get_contract_from_chain_table() is None

        calls_table.focus()
        await pilot.pause()
        # The ATM divider row.
        atm_row = next(
            i
            for i in range(calls_table.row_count)
            if str(calls_table.get_row_at(i)[0]).startswith("──")
        )
        calls_table.move_cursor(row=atm_row)
        assert app._get_contract_from_chain_table() is None

        # A contract row, but no expiration selected.
        calls_table.move_cursor(row=0)
        app._current_expiration = None
        assert app._get_contract_from_chain_table() is None


@pytest.mark.asyncio
async def test_contract_lookup_non_numeric_strike_and_empty_table(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        table, _ = await _load_chain_view(app, pilot)
        table.clear(columns=True)
        table.focus()
        await pilot.pause()
        assert app._get_contract_from_chain_table() is None  # empty

        table.add_columns("Strike")
        table.add_row("n/a")
        table.move_cursor(row=0)
        assert app._get_contract_from_chain_table() is None  # not a number


@pytest.mark.asyncio
async def test_remove_from_watchlist_ignores_unknown_selection(
    fake_provider, monkeypatch, saves
):
    data = _with_watchlists(monkeypatch, _three_equities())
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        await app.workers.wait_for_complete()
        panel = app.query_one(WatchlistPanel)
        panel.query_one(ListView).focus()
        await pilot.pause()
        saves.clear()

        monkeypatch.setattr(panel, "get_selected_item", lambda: None)
        app._action_remove_from_watchlist()
        # An item that isn't in the active list (e.g. stale after a switch).
        stranger = WatchlistItem(type="equity", symbol="ZZZ")
        monkeypatch.setattr(panel, "get_selected_item", lambda: stranger)
        app._action_remove_from_watchlist()

    assert saves == []
    assert [i.symbol for i in data.watchlists[0].items] == ["AAPL", "MSFT", "NVDA"]


# --- _load_chain computes Greeks when the provider has none ---


@pytest.mark.asyncio
async def test_load_chain_computes_greeks_when_missing(
    fake_provider, sample_chain, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    seen = []
    import tenortui.greeks as greeks_mod

    monkeypatch.setattr(
        greeks_mod, "calculate_chain_greeks", lambda **kw: seen.append(kw)
    )
    app = TenorTUI(provider=fake_provider, greeks_config=GreeksConfig(enabled=True))
    async with app.run_test():
        app._current_price = 213.25
        app._current_dividend_yield = 0.004
        app._load_chain("AAPL", sample_chain.expiration)
        await app.workers.wait_for_complete()

    assert len(seen) == 1
    assert seen[0]["chain"] is sample_chain
    assert seen[0]["spot"] == 213.25
    assert seen[0]["expiration"] == sample_chain.expiration
    assert seen[0]["dividend_yield"] == 0.004


@pytest.mark.asyncio
async def test_load_chain_shows_provider_error(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)

    def boom(symbol, expiration):
        raise ProviderError("chain unavailable")

    monkeypatch.setattr(fake_provider, "get_chain", boom)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        shown = []
        table = app.query_one(ChainTable)

        async def show_message(msg):
            shown.append(msg)

        monkeypatch.setattr(table, "show_message", show_message)
        app._load_chain("AAPL", "2026-03-21")
        await app.workers.wait_for_complete()
        assert table.loading is False
    assert shown == ["chain unavailable"]


@pytest.mark.asyncio
async def test_g_and_G_jump_in_chain_table(fake_provider, monkeypatch, saves):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        calls_table, _ = await _load_chain_view(app, pilot)
        calls_table.focus()
        await pilot.pause()
        await pilot.press("G")
        assert calls_table.cursor_row == calls_table.row_count - 1
        await pilot.press("g")
        assert calls_table.cursor_row == 0


@pytest.mark.asyncio
async def test_add_to_watchlist_from_chain_row_opens_picker(
    fake_provider, monkeypatch, saves
):
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test() as pilot:
        calls_table, _ = await _load_chain_view(app, pilot)
        calls_table.focus()
        calls_table.move_cursor(row=0)
        await pilot.pause()
        app._action_add_to_watchlist()
        await pilot.pause()
        pending = app._pending_watchlist_item
    assert pending.type == "option"
    assert pending.option_type == "call"
    assert pending.strike == 200.0


@pytest.mark.asyncio
async def test_remove_from_watchlist_ignored_when_list_not_focused(
    fake_provider, monkeypatch, saves
):
    data = _with_watchlists(monkeypatch, _three_equities())
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        await app.workers.wait_for_complete()
        app.set_focus(None)
        saves.clear()
        app._action_remove_from_watchlist()
    assert saves == []
    assert len(data.watchlists[0].items) == 3


def test_detached_status_bar_accepts_every_update():
    bar = app_mod._DetachedStatusBar()
    bar.update_market_state()
    bar.update_refresh_status(seconds_until=3)
    bar.update_rate_display(0.05, True)
    bar.update_refresh_time()


@pytest.mark.asyncio
async def test_countdown_tick_decrements_and_stops_at_zero(
    fake_provider, monkeypatch, saves
):
    # Previously covered only when a slow (networked) test outlived the 1 s
    # timer; tick it directly so coverage doesn't depend on timing.
    _with_watchlists(monkeypatch)
    app = TenorTUI(provider=fake_provider)
    async with app.run_test():
        shown = []
        monkeypatch.setattr(
            app._status_bar(),
            "update_refresh_status",
            lambda seconds_until=None, paused=False: shown.append(seconds_until),
        )
        app._auto_refresh_countdown = 2
        for _ in range(3):
            app._on_countdown_tick()
    assert shown == [1, 0, 0]
