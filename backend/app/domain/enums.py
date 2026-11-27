from enum import StrEnum


class BlockKind(StrEnum):
    BREAK = "break"
    HOLIDAY = "holiday"
    MAINTENANCE = "maintenance"
    FAILURE = "failure"
    ABSENCE = "absence"
