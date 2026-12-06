from datetime import UTC, date, datetime, time, timedelta
from enum import Enum
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")

# US market hours in minutes from midnight ET
PRE_MARKET_OPEN = 4 * 60  # 4:00 AM
REGULAR_OPEN = 9 * 60 + 30  # 9:30 AM
REGULAR_CLOSE = 16 * 60  # 4:00 PM
AFTER_HOURS_CLOSE = 20 * 60  # 8:00 PM


class MarketState(Enum):
    PRE_MARKET = "PRE_MARKET"
    REGULAR = "REGULAR"
    AFTER_HOURS = "AFTER_HOURS"
    CLOSED = "CLOSED"

    @property
    def display_name(self) -> str:
        return {
            MarketState.PRE_MARKET: "Pre-Market",
            MarketState.REGULAR: "Market Open",
            MarketState.AFTER_HOURS: "After-Hours",
            MarketState.CLOSED: "Market Closed",
        }[self]


def _to_et(dt: datetime) -> datetime:
    """Convert a datetime to ET. Treat naive datetimes as ET."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ET)
    return dt.astimezone(ET)


def get_market_state(dt: datetime | None = None) -> MarketState:
    """Determine US stock market state from time."""
    if dt is None:
        dt = datetime.now(ET)
    else:
        dt = _to_et(dt)

    if dt.weekday() >= 5:  # Saturday=5, Sunday=6
        return MarketState.CLOSED

    mins = dt.hour * 60 + dt.minute

    if mins < PRE_MARKET_OPEN:
        return MarketState.CLOSED
    elif mins < REGULAR_OPEN:
        return MarketState.PRE_MARKET
    elif mins < REGULAR_CLOSE:
        return MarketState.REGULAR
    elif mins < AFTER_HOURS_CLOSE:
        return MarketState.AFTER_HOURS
    else:
        return MarketState.CLOSED


def _at(day: date, minutes: int) -> datetime:
    """Wall-clock *minutes* after midnight on *day*, in ET."""
    return datetime.combine(day, time(minutes // 60, minutes % 60), tzinfo=ET)


def _next_transition(et: datetime) -> datetime:
    """The ET instant at which the market state next changes."""
    mins = et.hour * 60 + et.minute
    state = get_market_state(et)
    today = et.date()

    if state == MarketState.PRE_MARKET:
        return _at(today, REGULAR_OPEN)
    if state == MarketState.REGULAR:
        return _at(today, REGULAR_CLOSE)
    if state == MarketState.AFTER_HOURS:
        return _at(today, AFTER_HOURS_CLOSE)
    # Closed: next weekday's pre-market (4 AM).
    if et.weekday() < 5 and mins < PRE_MARKET_OPEN:
        return _at(today, PRE_MARKET_OPEN)
    day = today + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return _at(day, PRE_MARKET_OPEN)


def time_to_next_state(dt: datetime | None = None) -> int:
    """Return minutes until the next market state transition.

    Measured in elapsed time, so a countdown across a DST change (e.g. a
    weekend to Monday's pre-market) is exact rather than off by an hour.
    """
    if dt is None:
        dt = datetime.now(ET)
    et = _to_et(dt).replace(second=0, microsecond=0)
    # Subtract in UTC: aware datetimes sharing a tzinfo subtract wall-clock.
    elapsed = _next_transition(et).astimezone(UTC) - et.astimezone(UTC)
    return int(elapsed.total_seconds() // 60)
