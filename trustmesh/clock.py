"""Time, written one way everywhere: UTC, to the second, as text."""

from datetime import UTC, datetime


def now() -> str:
    """Return the current time, for example 2026-12-27T15:00:00Z."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds_since(moment: str) -> float:
    """Return how long ago a moment was. A moment in the future gives a negative number."""
    then = datetime.strptime(moment, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (datetime.now(UTC) - then).total_seconds()
