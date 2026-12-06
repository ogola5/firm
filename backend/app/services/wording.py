"""Counts in plain words: "1 fault", "3 faults", "once", "twice", "3 times" (never "fault(s)")."""


def plural(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")
