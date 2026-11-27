from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class TimeWindow:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("invalid_interval")

    def subtract(self, block: "TimeWindow") -> list["TimeWindow"]:
        if block.end <= self.start or block.start >= self.end:
            return [self]
        pieces: list[TimeWindow] = []
        if self.start < block.start:
            pieces.append(TimeWindow(self.start, min(block.start, self.end)))
        if block.end < self.end:
            pieces.append(TimeWindow(max(block.end, self.start), self.end))
        return pieces


def merge_windows(windows: Sequence[TimeWindow]) -> list[TimeWindow]:
    merged: list[TimeWindow] = []
    for current in sorted(windows, key=lambda item: item.start):
        if merged and current.start <= merged[-1].end:
            merged[-1] = TimeWindow(merged[-1].start, max(merged[-1].end, current.end))
        else:
            merged.append(current)
    return merged


def subtract_windows(
    available: Sequence[TimeWindow], blocked: Sequence[TimeWindow]
) -> list[TimeWindow]:
    result = list(available)
    for block in merge_windows(blocked):
        result = [piece for source in result for piece in source.subtract(block)]
    return result
