import argparse
import asyncio
import sys

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.css.query import NoMatches

from tenortui import __version__
from tenortui.config import (
    AppConfig,
    GreeksConfig,
    RefreshConfig,
    SpreadThresholds,
    load_config,
    print_config_help,
)
from tenortui.exceptions import ConfigError, ProviderError, SymbolNotFoundError
from tenortui.market_hours import MarketState, get_market_state
from tenortui.providers import PROVIDERS
from tenortui.providers.yahoo import batch_quotes, fetch_fundamentals
from tenortui.risk_free_rate import get_risk_free_rate
from tenortui.watchlists import (
    Watchlist,
    WatchlistData,
    WatchlistItem,
    add_item,
    migrate_from_history,
    remove_item,
    save_watchlists,
)
from tenortui.widgets.chain_table import ChainTable
from tenortui.widgets.command_palette import CommandPalette
from tenortui.widgets.expiry_selector import ExpirySelector
from tenortui.widgets.fundamentals_bar import FundamentalsBar
from tenortui.widgets.help_overlay import HelpOverlay
from tenortui.widgets.settings_screen import SettingsScreen
from tenortui.widgets.status_bar import StatusBar
from tenortui.widgets.ticker_bar import TickerBar
from tenortui.widgets.watchlist_panel import WatchlistPanel
from tenortui.widgets.watchlist_picker import WatchlistManager, WatchlistPicker


class _DetachedStatusBar:
    """Stands in for ``StatusBar`` after it is unmounted: every update is a no-op.

    Mirrors ``StatusBar``'s update methods explicitly (rather than swallowing any
    attribute) so a misspelled call still fails loudly.
    """

    def update_market_state(self) -> None:
        pass

    def update_refresh_status(
        self, seconds_until: int | None = None, paused: bool = False
    ) -> None:
        pass

    def update_rate_display(self, rate: float, is_live: bool) -> None:
        pass

    def update_refresh_time(self) -> None:
        pass


class TenorTUI(App):
    CSS_PATH = "styles/app.tcss"
    TITLE = "TenorTUI"
    AUTO_FOCUS = None
    BINDINGS = [
        ("q", "quit", "Quit"),
        ("slash", "focus_search", "Search"),
        ("s", "focus_search", "Search"),
        ("ctrl+r", "refresh", "Refresh"),
        Binding("ctrl+p", "toggle_auto_refresh", "Pause Refresh", priority=True),
        Binding("comma", "open_settings", "Settings", show=False),
    ]

    def __init__(
        self,
        provider,
        spread_thresholds: SpreadThresholds | None = None,
        greeks_config: GreeksConfig | None = None,
        fred_api_key: str | None = None,
        refresh_config: RefreshConfig | None = None,
        app_config: AppConfig | None = None,
    ):
        super().__init__()
        self._provider = provider
        self._spread_thresholds = spread_thresholds or SpreadThresholds()
        self._greeks_config = greeks_config or GreeksConfig()
        self._refresh_config = refresh_config or RefreshConfig()
        self._current_symbol: str | None = None
        self._current_expiration: str | None = None
        self._current_price: float | None = None
        self._current_dividend_yield: float | None = None
        self._loading_ticker: bool = False
        self._offline = getattr(provider, "offline", False)
        self._watchlist_data = (
            WatchlistData(watchlists=[Watchlist(name="Default")])
            if self._offline
            else migrate_from_history()
        )
        self._current_earnings_date: str | None = None
        self._auto_refresh_enabled: bool = True
        self._auto_refresh_countdown: int = 0
        self._refresh_timer = None
        self._countdown_timer = None
        rate, is_live = get_risk_free_rate(
            fallback=self._greeks_config.risk_free_rate,
            fred_api_key=fred_api_key,
        )
        self._risk_free_rate = rate
        self._risk_free_rate_is_live = is_live
        self._app_config = app_config or AppConfig(
            provider_name=getattr(provider, "name", "yahoo"),
            spread_thresholds=self._spread_thresholds,
            greeks=self._greeks_config,
            fred_api_key=fred_api_key,
            refresh=self._refresh_config,
        )

    def _status_bar(self) -> StatusBar | _DetachedStatusBar:
        """The status bar, or a no-op stand-in once it has been removed.

        Timers and load workers can fire during shutdown, after Textual has
        removed the screen's widgets; a bare ``query_one`` then raises
        ``NoMatches`` (#94).
        """
        try:
            return self.query_one(StatusBar)
        except NoMatches:
            return _DetachedStatusBar()

    def _save_watchlists(self) -> None:
        if not self._offline:
            save_watchlists(self._watchlist_data)

    def compose(self) -> ComposeResult:
        yield TickerBar()
        with Vertical(id="main-content"):
            yield FundamentalsBar()
            yield ExpirySelector()
            yield WatchlistPanel()
            yield ChainTable()
        yield StatusBar(provider_name=self._provider.name)
        yield CommandPalette()

    def on_mount(self) -> None:
        chain_table = self.query_one(ChainTable)
        watchlist_panel = self.query_one(WatchlistPanel)
        watchlist_panel.set_watchlists(self._watchlist_data)
        has_items = bool(
            self._watchlist_data.watchlists
            and any(wl.items for wl in self._watchlist_data.watchlists)
        )
        if has_items:
            chain_table.display = False
            self._fetch_watchlist_quotes(focus=True)
        else:
            watchlist_panel.display = False
        self._update_market_display()
        self._status_bar().update_rate_display(
            self._risk_free_rate, self._risk_free_rate_is_live
        )
        self.set_interval(60, self._update_market_display)

    def on_ticker_bar_ticker_submitted(self, event: TickerBar.TickerSubmitted) -> None:
        self._current_symbol = event.symbol
        self._load_ticker(event.symbol)

    def on_expiry_selector_expiry_selected(
        self, event: ExpirySelector.ExpirySelected
    ) -> None:
        self._current_expiration = event.expiration
        if self._current_symbol and not self._loading_ticker:
            self._load_chain(self._current_symbol, event.expiration)

    def on_watchlist_panel_ticker_selected(
        self, event: WatchlistPanel.TickerSelected
    ) -> None:
        self._current_symbol = event.symbol
        self._load_ticker(event.symbol)

    def on_watchlist_panel_watchlist_changed(
        self, event: WatchlistPanel.WatchlistChanged
    ) -> None:
        self._watchlist_data.active_index = event.index
        self._save_watchlists()
        self._fetch_watchlist_quotes(focus=True)

    def action_show_watchlist(self) -> None:
        """Bring the watchlist panel back in place of the chain."""
        panel = self.query_one(WatchlistPanel)
        panel.display = True
        self.query_one(ChainTable).display = False
        # The panel shares self._watchlist_data, so only the list needs a
        # rebuild (items may have changed); tabs only change via the manager,
        # which already calls set_watchlists.
        panel._rebuild_list()
        # Focus now: a later refresh in the same worker group could cancel a
        # focus=True fetch and leave focus on the hidden chain.
        from textual.widgets import ListView

        panel.query_one(ListView).focus()
        self._fetch_watchlist_quotes(focus=True)

    def action_focus_search(self) -> None:
        self.query_one(TickerBar).focus_input()

    def action_refresh(self) -> None:
        if self._current_symbol:
            self._load_ticker(
                self._current_symbol, keep_expiration=self._current_expiration
            )

    def action_help(self) -> None:
        self.push_screen(HelpOverlay())

    def action_command_palette(self) -> None:
        self.query_one(CommandPalette).open()

    def action_open_settings(self) -> None:
        self._stop_auto_refresh()
        self.push_screen(
            SettingsScreen(self._app_config),
            callback=self._on_settings_closed,
        )

    def _on_settings_closed(self, result: AppConfig | None) -> None:
        if result is not None:
            old_config = self._app_config
            self._spread_thresholds = result.spread_thresholds
            self._refresh_config = result.refresh
            self._greeks_config = result.greeks
            self._app_config = result
            if result.fred_api_key != old_config.fred_api_key:
                rate, is_live = get_risk_free_rate(
                    fallback=result.greeks.risk_free_rate,
                    fred_api_key=result.fred_api_key,
                )
                self._risk_free_rate = rate
                self._risk_free_rate_is_live = is_live
                self._status_bar().update_rate_display(rate, is_live)
            if self._current_symbol and self._current_expiration:
                self._load_chain(self._current_symbol, self._current_expiration)
        if self._auto_refresh_enabled and self._current_symbol:
            self._start_auto_refresh()

    def action_toggle_auto_refresh(self) -> None:
        """Toggle auto-refresh on/off."""
        self._auto_refresh_enabled = not self._auto_refresh_enabled
        if self._auto_refresh_enabled:
            self._start_auto_refresh()
        else:
            self._stop_auto_refresh()
            self._status_bar().update_refresh_status(paused=True)

    def _get_refresh_interval(self) -> int:
        """Get refresh interval based on market state."""
        state = get_market_state()
        if state == MarketState.REGULAR:
            return self._refresh_config.regular
        elif state in (MarketState.PRE_MARKET, MarketState.AFTER_HOURS):
            return self._refresh_config.extended
        else:
            return self._refresh_config.closed

    def _start_auto_refresh(self) -> None:
        """Start the auto-refresh timer."""
        self._stop_auto_refresh()
        interval = self._get_refresh_interval()
        self._auto_refresh_countdown = interval
        self._refresh_timer = self.set_timer(interval, self._on_auto_refresh)
        self._countdown_timer = self.set_interval(1, self._on_countdown_tick)
        self._status_bar().update_refresh_status(seconds_until=interval)

    def _stop_auto_refresh(self) -> None:
        """Stop the auto-refresh timer."""
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
            self._refresh_timer = None
        if self._countdown_timer is not None:
            self._countdown_timer.stop()
            self._countdown_timer = None

    def _on_countdown_tick(self) -> None:
        """Update the countdown display every second."""
        if self._auto_refresh_countdown > 0:
            self._auto_refresh_countdown -= 1
        self._status_bar().update_refresh_status(
            seconds_until=self._auto_refresh_countdown
        )

    def _on_auto_refresh(self) -> None:
        """Fired when the auto-refresh timer expires."""
        if self._current_symbol and self._auto_refresh_enabled:
            if self._current_expiration:
                self._load_chain(self._current_symbol, self._current_expiration)
            else:
                self._load_ticker(self._current_symbol)
        # Restart with potentially different interval (market state may have changed)
        if self._auto_refresh_enabled:
            self._fetch_watchlist_quotes()
            self._start_auto_refresh()

    def _update_market_display(self) -> None:
        """Update the market state in the status bar."""
        self._status_bar().update_market_state()

    def _focus_first_table(self) -> None:
        """Focus the first (calls) DataTable so j/k navigation works immediately."""
        from textual.widgets import DataTable

        try:
            tables = self.query_one(ChainTable).query(DataTable)
            if tables:
                tables.first().focus()
        except Exception:
            pass

    def _input_has_focus(self) -> bool:
        """Check if any text input widget has focus."""
        focused = self.focused
        if focused is None:
            return False
        from textual.widgets import Input

        return isinstance(focused, Input)

    def on_key(self, event) -> None:
        """Handle vim-style navigation keys when no input is focused."""
        if isinstance(self.screen, SettingsScreen):
            return
        if self._input_has_focus():
            return

        from textual.widgets import DataTable, ListView

        key = event.key

        if key == "question_mark":
            self.action_help()
            event.prevent_default()
        elif key == "colon":
            self.action_command_palette()
            event.prevent_default()
        elif key == "j":
            if isinstance(self.focused, DataTable):
                self.focused.action_cursor_down()
                event.prevent_default()
            elif isinstance(self.focused, ListView):
                self.focused.action_cursor_down()
                event.prevent_default()
        elif key == "k":
            if isinstance(self.focused, DataTable):
                self.focused.action_cursor_up()
                event.prevent_default()
            elif isinstance(self.focused, ListView):
                self.focused.action_cursor_up()
                event.prevent_default()
        elif key == "g":
            if isinstance(self.focused, DataTable):
                self.focused.move_cursor(row=0)
                event.prevent_default()
            elif isinstance(self.focused, ListView):
                self.focused.index = 0
                event.prevent_default()
        elif key == "G":
            if isinstance(self.focused, DataTable):
                self.focused.move_cursor(row=self.focused.row_count - 1)
                event.prevent_default()
            elif isinstance(self.focused, ListView):
                count = len(self.focused.children)
                if count > 0:
                    self.focused.index = count - 1
                event.prevent_default()
        elif key == "l":
            self.action_focus_next()
            event.prevent_default()
        elif key == "h":
            self.action_focus_previous()
            event.prevent_default()
        elif key == "r":
            self.action_refresh()
            event.prevent_default()
        elif key == "w":
            self._action_add_to_watchlist()
            event.prevent_default()
        elif key == "W":
            self._action_open_watchlist_manager()
            event.prevent_default()
        elif key == "d":
            self._action_remove_from_watchlist()
            event.prevent_default()
        elif key == "b":
            self.action_show_watchlist()
            event.prevent_default()
        elif key == "S":
            panel = self.query_one(WatchlistPanel)
            panel.cycle_sort()
            event.prevent_default()

    def _action_add_to_watchlist(self) -> None:
        from textual.widgets import DataTable

        item: WatchlistItem | None = None

        if isinstance(self.focused, DataTable):
            item = self._get_contract_from_chain_table()
        elif self._current_symbol:
            item = WatchlistItem(type="equity", symbol=self._current_symbol)

        if item is None:
            return

        self._pending_watchlist_item = item
        self.push_screen(
            WatchlistPicker(self._watchlist_data),
            callback=self._on_watchlist_picked,
        )

    def _get_contract_from_chain_table(self) -> WatchlistItem | None:
        from textual.widgets import DataTable

        if not isinstance(self.focused, DataTable):
            return None
        table = self.focused
        if table.cursor_row is None or table.row_count == 0:
            return None

        row_idx = table.cursor_row
        row_data = table.get_row_at(row_idx)
        # Skip ATM marker rows
        if row_data and str(row_data[0]).startswith("──"):
            return None

        try:
            strike = float(str(row_data[0]))
        except (ValueError, IndexError):
            return None

        # Determine if this is a call or put table by checking parent labels
        chain_table = self.query_one(ChainTable)
        tables = chain_table.query(DataTable)
        table_list = list(tables)
        if len(table_list) >= 2:
            option_type = "call" if table is table_list[0] else "put"
        else:
            option_type = "call"

        if self._current_symbol and self._current_expiration:
            return WatchlistItem(
                type="option",
                symbol=self._current_symbol,
                strike=strike,
                option_type=option_type,
                expiration=self._current_expiration,
            )
        return None

    def _on_watchlist_picked(self, result: int | None) -> None:
        if result is None or not hasattr(self, "_pending_watchlist_item"):
            return
        item = self._pending_watchlist_item
        del self._pending_watchlist_item
        add_item(self._watchlist_data, result, item)
        self._save_watchlists()
        try:
            self.query_one(WatchlistPanel).set_watchlists(self._watchlist_data)
        except Exception:
            pass

    def _action_open_watchlist_manager(self) -> None:
        self.push_screen(
            WatchlistManager(self._watchlist_data),
            callback=self._on_watchlist_manager_closed,
        )

    def _on_watchlist_manager_closed(self, result) -> None:
        if result is not None:
            self._watchlist_data = result
            self._save_watchlists()
            try:
                self.query_one(WatchlistPanel).set_watchlists(self._watchlist_data)
            except Exception:
                pass
            self._fetch_watchlist_quotes(focus=True)

    def _action_remove_from_watchlist(self) -> None:
        from textual.widgets import ListView

        panel = self.query_one(WatchlistPanel)
        if not panel.display or not isinstance(self.focused, ListView):
            return
        # Check if the focused ListView belongs to the WatchlistPanel
        if self.focused not in panel.query(ListView):
            return
        # The ListView index is in display order (grouped/sorted), not insertion
        # order, so resolve the highlighted row to its item first.
        selected = panel.get_selected_item()
        if selected is None:
            return
        wl_index = self._watchlist_data.active_index
        items = self._watchlist_data.watchlists[wl_index].items
        item_index = next((i for i, item in enumerate(items) if item is selected), None)
        if item_index is None:
            return
        remove_item(self._watchlist_data, wl_index, item_index)
        self._save_watchlists()
        try:
            panel.set_watchlists(self._watchlist_data)
        except Exception:
            pass

    def on_command_palette_command_submitted(
        self, event: CommandPalette.CommandSubmitted
    ) -> None:
        """Handle commands from the command palette."""
        cmd = event.command.lower().strip()
        if cmd in ("q", "quit"):
            self.exit()
        elif cmd == "help":
            self.action_help()
        elif cmd == "settings":
            self.action_open_settings()
        elif cmd in ("watchlist", "wl"):
            self.action_show_watchlist()
        elif cmd.startswith("filter ") or cmd.startswith("f "):
            parts = cmd.split(None, 1)
            if len(parts) == 2:
                from tenortui.chain_filters import parse_filter_command

                filter_cmd = parts[1].strip()
                chain_table = self.query_one(ChainTable)
                if filter_cmd.lower() == "clear":
                    chain_table.clear_filters()
                else:
                    result = parse_filter_command(filter_cmd)
                    if result is None:
                        self.notify(f"Unknown filter: {filter_cmd}", severity="warning")
                        return
                    chain_table.set_filters(result)
                if self._current_symbol and self._current_expiration:
                    self._load_chain(self._current_symbol, self._current_expiration)
        elif cmd.startswith("search ") or cmd.startswith("s "):
            parts = cmd.split(None, 1)
            if len(parts) == 2:
                symbol = parts[1].strip().upper()
                self._current_symbol = symbol
                self._load_ticker(symbol)

    @work(exclusive=True, group="watchlist-quotes")
    async def _fetch_watchlist_quotes(self, focus: bool = False) -> None:
        wl = self._watchlist_data.watchlists[self._watchlist_data.active_index]
        panel = self.query_one(WatchlistPanel)

        # Fetch equity quotes
        equity_symbols = list(
            {item.symbol for item in wl.items if item.type == "equity"}
        )
        if equity_symbols:
            if self._offline:
                quotes = [
                    await asyncio.to_thread(self._provider.get_quote, sym)
                    for sym in equity_symbols
                ]
            else:
                quotes = await asyncio.to_thread(batch_quotes, equity_symbols)
            panel.update_equity_quotes(quotes)

        # Fetch contract quotes grouped by (symbol, expiration)
        contract_groups: dict[tuple[str, str], list[WatchlistItem]] = {}
        for item in wl.items:
            if item.type == "option" and item.expiration:
                key = (item.symbol, item.expiration)
                contract_groups.setdefault(key, []).append(item)

        if contract_groups:
            from tenortui.models import OptionContract

            all_contracts: dict[tuple[str, str], list[OptionContract]] = {}
            for symbol, expiration in contract_groups:
                try:
                    chain = await asyncio.to_thread(
                        self._provider.get_chain, symbol, expiration
                    )
                    all_contracts[(symbol, expiration)] = chain.calls + chain.puts
                except Exception:
                    continue
            panel.update_contract_quotes(all_contracts)

        # Focus the ListView only on explicit requests while the panel is shown,
        # never on background refreshes (they would steal focus from the chain).
        if not (focus and panel.display):
            return
        from textual.widgets import ListView

        try:
            panel.query_one(ListView).focus()
        except Exception:
            pass

    @work(exclusive=True, group="ticker")
    async def _load_ticker(
        self, symbol: str, keep_expiration: str | None = None
    ) -> None:
        ticker_bar = self.query_one(TickerBar)
        expiry_selector = self.query_one(ExpirySelector)
        chain_table = self.query_one(ChainTable)

        chain_table.loading = True
        self._loading_ticker = True
        self.query_one(FundamentalsBar).hide()

        self.query_one(WatchlistPanel).display = False
        chain_table.display = True

        try:
            quote = await asyncio.to_thread(self._provider.get_quote, symbol)
            self._current_price = quote.price
            ticker_bar.show_quote(quote)
            provider_dividend_yield = quote.dividend_yield
            self._current_earnings_date = quote.earnings_date
            if not self._offline:
                quote = await asyncio.to_thread(fetch_fundamentals, quote)
            # Update earnings_date and dividend yield after fundamentals fetch
            # (may populate them, e.g. Tradier quotes carry no yield)
            self._current_earnings_date = quote.earnings_date
            self._current_dividend_yield = (
                quote.dividend_yield
                if quote.dividend_yield is not None
                else provider_dividend_yield
            )
            self.query_one(FundamentalsBar).show_fundamentals(quote)
        except SymbolNotFoundError:
            ticker_bar.show_error(f"Symbol '{symbol}' not found")
            chain_table.loading = False
            self._loading_ticker = False
            return
        except ProviderError as e:
            ticker_bar.show_error(str(e))
            chain_table.loading = False
            self._loading_ticker = False
            return

        try:
            expirations = await asyncio.to_thread(
                self._provider.get_expirations, symbol
            )
            target = (
                keep_expiration
                if keep_expiration in expirations
                else (expirations[0] if expirations else None)
            )
            await expiry_selector.set_expirations(expirations, active=target)

            if target:
                self._current_expiration = target
                chain = await asyncio.to_thread(
                    self._provider.get_chain, symbol, target
                )
                if self._greeks_config.enabled and not any(
                    c.has_greeks for c in chain.calls + chain.puts
                ):
                    from tenortui.greeks import calculate_chain_greeks

                    await asyncio.to_thread(
                        calculate_chain_greeks,
                        chain=chain,
                        spot=self._current_price,
                        expiration=target,
                        risk_free_rate=self._risk_free_rate,
                        dividend_yield=self._current_dividend_yield,
                    )
                await chain_table.display_chain(
                    chain,
                    self._current_price,
                    self._spread_thresholds,
                    earnings_date=self._current_earnings_date,
                )
            else:
                await chain_table.show_message(f"No options available for {symbol}")
        except ProviderError as e:
            await chain_table.show_message(str(e))

        chain_table.loading = False
        self._loading_ticker = False
        self._status_bar().update_refresh_time()
        # The user may have switched back to the watchlist mid-load (b).
        if chain_table.display:
            self._focus_first_table()
        if self._auto_refresh_enabled:
            self._start_auto_refresh()

    @work(exclusive=True, group="chain")
    async def _load_chain(self, symbol: str, expiration: str) -> None:
        chain_table = self.query_one(ChainTable)

        chain_table.loading = True

        try:
            chain = await asyncio.to_thread(
                self._provider.get_chain, symbol, expiration
            )
            if self._greeks_config.enabled and not any(
                c.has_greeks for c in chain.calls + chain.puts
            ):
                from tenortui.greeks import calculate_chain_greeks

                await asyncio.to_thread(
                    calculate_chain_greeks,
                    chain=chain,
                    spot=self._current_price,
                    expiration=expiration,
                    risk_free_rate=self._risk_free_rate,
                    dividend_yield=self._current_dividend_yield,
                )
            await chain_table.display_chain(
                chain,
                self._current_price,
                self._spread_thresholds,
                earnings_date=self._current_earnings_date,
            )
        except ProviderError as e:
            await chain_table.show_message(str(e))

        chain_table.loading = False
        self._status_bar().update_refresh_time()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tenortui",
        description="Terminal UI for browsing stock options chains",
        epilog="Provider config in ~/.config/tenor/config.yaml:\n  yahoo: no config needed\n  tradier: requires 'api_key', optional 'sandbox' (default: false)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--provider",
        choices=list(PROVIDERS.keys()),
        default=None,
        help="Data provider to use (overrides the provider in ~/.config/tenor/config.yaml)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--config-help",
        action="store_true",
        help="Show all configuration options and exit",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    if args.config_help:
        print_config_help()
        sys.exit(0)

    try:
        config = load_config(provider_override=args.provider)
    except ConfigError as e:
        print(f"Configuration error: {e}", file=sys.stderr)
        sys.exit(1)

    provider_cls = PROVIDERS[config.provider_name]

    if config.provider_name == "tradier":
        provider = provider_cls(
            api_key=config.provider_config["api_key"],
            sandbox=config.provider_config.get("sandbox", False),
        )
    else:
        provider = provider_cls()

    app = TenorTUI(
        provider=provider,
        spread_thresholds=config.spread_thresholds,
        greeks_config=config.greeks,
        fred_api_key=config.fred_api_key,
        refresh_config=config.refresh,
        app_config=config,
    )
    app.run()
