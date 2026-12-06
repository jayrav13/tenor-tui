"""StatusBar with an injected clock: every market state, deterministically (#84)."""

from datetime import UTC, datetime, timedelta

import pytest
from textual.app import App
from textual.widgets import Static

from tenortui.market_hours import ET
from tenortui.widgets.status_bar import StatusBar

# 2026-12-07 is a Monday; 2026-12-11 a Friday; 2026-12-12 a Saturday.
MON = (2026, 12, 7)
FRI = (2026, 12, 11)
SAT = (2026, 12, 12)


def at(day, hour, minute=0):
    return datetime(*day, hour, minute, tzinfo=ET)


class BarApp(App):
    def __init__(self, clock):
        super().__init__()
        self._clock = clock

    def compose(self):
        yield StatusBar(provider_name="yahoo", clock=self._clock)


async def market_text(now):
    app = BarApp(clock=lambda: now)
    async with app.run_test():
        bar = app.query_one(StatusBar)
        bar.update_market_state()
        widget = bar.query_one("#status-market", Static)
        return widget.render().plain, set(widget.classes)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("now", "text", "css_class"),
    [
        (at(MON, 3, 59), "Market Closed", "status-market-closed"),
        (at(MON, 4, 0), "Pre-Market (opens in 5h 30m)", "status-market-pre"),
        (at(MON, 9, 0), "Pre-Market (opens in 30m)", "status-market-pre"),
        (at(MON, 9, 30), "Market Open (closes in 6h 30m)", "status-market-open"),
        (at(MON, 15, 59), "Market Open (closes in 1m)", "status-market-open"),
        (at(MON, 16, 0), "After-Hours (closes in 4h 0m)", "status-market-post"),
        (at(FRI, 19, 1), "After-Hours (closes in 59m)", "status-market-post"),
        (at(FRI, 20, 0), "Market Closed", "status-market-closed"),
        (at(SAT, 12, 0), "Market Closed", "status-market-closed"),
    ],
)
async def test_market_state_display(now, text, css_class):
    rendered, classes = await market_text(now)
    assert rendered == text
    market_classes = {c for c in classes if c.startswith("status-market-")}
    assert market_classes == {css_class}


@pytest.mark.asyncio
async def test_market_state_class_is_replaced_not_accumulated():
    times = iter([at(MON, 10, 0), at(MON, 17, 0)])
    app = BarApp(clock=lambda: next(times))
    async with app.run_test():
        bar = app.query_one(StatusBar)
        bar.update_market_state()
        bar.update_market_state()
        widget = bar.query_one("#status-market", Static)
        market_classes = {c for c in widget.classes if c.startswith("status-market-")}
        assert market_classes == {"status-market-post"}


@pytest.mark.asyncio
async def test_refresh_time_shows_clock_time_in_local_zone():
    now = datetime(2026, 12, 7, 15, 4, 5, tzinfo=UTC)
    app = BarApp(clock=lambda: now)
    async with app.run_test():
        bar = app.query_one(StatusBar)
        bar.update_refresh_time()
        shown = bar.query_one("#status-time", Static).render().plain
    assert shown == f"Last: {now.astimezone().strftime('%H:%M:%S')}"


def test_default_clock_is_current_eastern_time():
    bar = StatusBar(provider_name="yahoo")
    now = bar._clock()
    assert now.tzinfo is not None
    assert now.utcoffset() == datetime.now(ET).utcoffset()
    assert abs(now - datetime.now(ET)) < timedelta(seconds=5)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kwargs", "text"),
    [
        ({"paused": True}, "⏸ Paused"),
        ({"seconds_until": 42}, "↻ 42s"),
        ({}, ""),
    ],
)
async def test_refresh_status_display(kwargs, text):
    app = BarApp(clock=lambda: at(MON, 10))
    async with app.run_test():
        bar = app.query_one(StatusBar)
        bar.update_refresh_status(**kwargs)
        assert bar.query_one("#status-refresh", Static).render().plain == text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("is_live", "text", "css_class"),
    [
        (True, "RF: 4.25% (live)", "status-rate-live"),
        (False, "RF: 4.25% (config)", "status-rate-config"),
    ],
)
async def test_rate_display(is_live, text, css_class):
    app = BarApp(clock=lambda: at(MON, 10))
    async with app.run_test():
        bar = app.query_one(StatusBar)
        bar.update_rate_display(0.0425, is_live)
        widget = bar.query_one("#status-rate", Static)
        assert widget.render().plain == text
        rate_classes = {c for c in widget.classes if c.startswith("status-rate-")}
        assert rate_classes == {css_class}


@pytest.mark.asyncio
async def test_updates_before_mount_are_ignored():
    # Each update_* swallows a missing child widget; calling before compose
    # must not raise.
    bar = StatusBar(provider_name="yahoo", clock=lambda: at(MON, 10))
    bar.update_market_state()
    bar.update_refresh_status(seconds_until=5)
    bar.update_rate_display(0.05, True)
    bar.update_refresh_time()
