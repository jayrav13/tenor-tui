"""Status-bar updates must survive the status bar being gone (#94).

During shutdown Textual removes the default screen's widgets while app-level
timers (countdown tick, market-state refresh) and in-flight load workers can
still fire. Each of those callbacks did ``self.query_one(StatusBar)`` and raised
``NoMatches``, which made ``tests/test_offline_fixture.py`` flaky in CI. These
tests remove the status bar first, so the race is deterministic.
"""

import pytest

from tenortui.app import TenorTUI
from tenortui.watchlists import Watchlist, WatchlistData
from tenortui.widgets.status_bar import StatusBar


@pytest.fixture
def app(fake_provider, monkeypatch):
    monkeypatch.setattr(
        "tenortui.app.migrate_from_history",
        lambda: WatchlistData(watchlists=[Watchlist(name="Default")]),
    )
    return TenorTUI(provider=fake_provider)


async def _remove_status_bar(app, pilot):
    await app.query_one(StatusBar).remove()
    await pilot.pause()
    assert not app.query(StatusBar)


@pytest.mark.asyncio
async def test_countdown_tick_without_status_bar(app):
    async with app.run_test() as pilot:
        await _remove_status_bar(app, pilot)
        app._on_countdown_tick()


@pytest.mark.asyncio
async def test_market_display_update_without_status_bar(app):
    async with app.run_test() as pilot:
        await _remove_status_bar(app, pilot)
        app._update_market_display()


@pytest.mark.asyncio
async def test_start_auto_refresh_without_status_bar(app):
    async with app.run_test() as pilot:
        await _remove_status_bar(app, pilot)
        app._start_auto_refresh()
        app._stop_auto_refresh()


def test_detached_status_bar_mirrors_status_bar_update_api():
    # The stand-in must expose exactly StatusBar's update_* methods with the
    # same parameters, so swapping one for the other can never TypeError.
    import inspect

    from tenortui.app import _DetachedStatusBar

    def update_methods(cls):
        # Only methods the class defines itself, not Textual's inherited ones.
        return {
            name: inspect.signature(fn)
            for name, fn in vars(cls).items()
            if name.startswith("update_") and inspect.isfunction(fn)
        }

    real, stand_in = update_methods(StatusBar), update_methods(_DetachedStatusBar)
    assert real.keys() == stand_in.keys()
    for name in real:
        assert list(real[name].parameters) == list(stand_in[name].parameters), name


@pytest.mark.asyncio
async def test_toggle_auto_refresh_off_without_status_bar(app):
    async with app.run_test() as pilot:
        await _remove_status_bar(app, pilot)
        app._auto_refresh_enabled = True
        app.action_toggle_auto_refresh()
