from collections.abc import Callable
from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widget import Widget
from textual.widgets import Static

from tenortui.market_hours import (
    ET,
    MarketState,
    get_market_state,
    time_to_next_state,
)


def _now_eastern() -> datetime:
    return datetime.now(ET)


class StatusBar(Widget):
    DEFAULT_CSS = """
    StatusBar {
        dock: bottom;
        height: 1;
        background: $surface;
        color: $text-muted;
    }
    StatusBar Horizontal {
        width: 1fr;
        height: 1;
    }
    StatusBar .status-provider {
        width: auto;
        padding: 0 1;
        color: $accent;
    }
    StatusBar .status-market {
        width: auto;
        padding: 0 1;
    }
    StatusBar .status-market-open {
        color: $success;
    }
    StatusBar .status-market-pre {
        color: $warning;
    }
    StatusBar .status-market-post {
        color: $warning;
    }
    StatusBar .status-market-closed {
        color: $text-muted;
    }
    StatusBar .status-keys {
        width: 1fr;
        padding: 0 1;
    }
    StatusBar .status-rate-live {
        width: auto;
        padding: 0 1;
        color: $success;
    }
    StatusBar .status-rate-config {
        width: auto;
        padding: 0 1;
        color: $warning;
    }
    StatusBar .status-refresh {
        width: auto;
        padding: 0 1;
    }
    StatusBar .status-time {
        width: auto;
        padding: 0 1;
    }
    """

    def __init__(
        self,
        provider_name: str = "",
        clock: Callable[[], datetime] = _now_eastern,
    ):
        super().__init__()
        self._provider_name = provider_name
        # Injectable so tests can pin every market state (#84). Must return an
        # aware datetime; the default is the current time in US/Eastern.
        self._clock = clock
        self._last_refresh: str = ""
        self._auto_refresh_paused: bool = False

    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Static(self._provider_name, classes="status-provider")
            yield Static("", classes="status-market", id="status-market")
            yield Static("", classes="status-rate-live", id="status-rate")
            yield Static("? Help", classes="status-keys")
            yield Static("", classes="status-refresh", id="status-refresh")
            yield Static(self._last_refresh, classes="status-time", id="status-time")

    def update_market_state(self) -> None:
        """Update the market state display."""
        now = self._clock()
        state = get_market_state(now)
        mins = time_to_next_state(now)

        if mins >= 60:
            hours = mins // 60
            remaining_mins = mins % 60
            countdown = f"{hours}h {remaining_mins}m"
        else:
            countdown = f"{mins}m"

        if state == MarketState.REGULAR:
            text = f"Market Open (closes in {countdown})"
            css_class = "status-market-open"
        elif state == MarketState.PRE_MARKET:
            text = f"Pre-Market (opens in {countdown})"
            css_class = "status-market-pre"
        elif state == MarketState.AFTER_HOURS:
            text = f"After-Hours (closes in {countdown})"
            css_class = "status-market-post"
        else:
            text = "Market Closed"
            css_class = "status-market-closed"

        try:
            market_widget = self.query_one("#status-market", Static)
            market_widget.update(text)
            for cls in (
                "status-market-open",
                "status-market-pre",
                "status-market-post",
                "status-market-closed",
            ):
                market_widget.remove_class(cls)
            market_widget.add_class(css_class)
        except Exception:
            pass

    def update_refresh_status(
        self, seconds_until: int | None = None, paused: bool = False
    ) -> None:
        """Update the auto-refresh status display."""
        self._auto_refresh_paused = paused
        try:
            widget = self.query_one("#status-refresh", Static)
            if paused:
                widget.update("⏸ Paused")
            elif seconds_until is not None:
                widget.update(f"↻ {seconds_until}s")
            else:
                widget.update("")
        except Exception:
            pass

    def update_rate_display(self, rate: float, is_live: bool) -> None:
        try:
            widget = self.query_one("#status-rate", Static)
            pct = f"{rate * 100:.2f}%"
            if is_live:
                widget.update(f"RF: {pct} (live)")
                widget.remove_class("status-rate-config")
                widget.add_class("status-rate-live")
            else:
                widget.update(f"RF: {pct} (config)")
                widget.remove_class("status-rate-live")
                widget.add_class("status-rate-config")
        except Exception:
            pass

    def update_refresh_time(self) -> None:
        # Shown in the user's local zone, as before the clock was injectable.
        now = self._clock().astimezone().strftime("%H:%M:%S")
        self._last_refresh = f"Last: {now}"
        try:
            self.query_one("#status-time", Static).update(self._last_refresh)
        except Exception:
            pass
