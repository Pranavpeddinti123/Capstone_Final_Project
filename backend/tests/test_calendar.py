from datetime import UTC, datetime

from app.calendar.service import TimeWindow, merge_windows, subtract_windows


def dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 1, 5, hour, minute, tzinfo=UTC)


def test_merge_and_subtract_use_half_open_intervals() -> None:
    merged = merge_windows([TimeWindow(dt(8), dt(12)), TimeWindow(dt(12), dt(16))])
    assert merged == [TimeWindow(dt(8), dt(16))]
    available = subtract_windows(merged, [TimeWindow(dt(12), dt(13))])
    assert available == [TimeWindow(dt(8), dt(12)), TimeWindow(dt(13), dt(16))]


def test_invalid_window_is_rejected() -> None:
    try:
        TimeWindow(dt(12), dt(12))
    except ValueError as error:
        assert str(error) == "invalid_interval"
    else:
        raise AssertionError("zero-length interval was accepted")
