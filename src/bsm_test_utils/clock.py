"""Controllable wall-clock and monotonic clock helpers for deterministic tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Tuple

_DEFAULT_EPOCH = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


class FakeClock:
    """Deterministic wall-clock and monotonic clock with skew injection.

    Wall-clock timestamps are always normalized to UTC. Monotonic time advances
    independently of wall-clock skew so tests can simulate NTP backward/forward
    jumps without corrupting elapsed-duration checks.
    """

    def __init__(
        self,
        start: datetime | None = None,
        *,
        monotonic_start: float = 0.0,
    ) -> None:
        initial = _DEFAULT_EPOCH if start is None else start
        if initial.tzinfo is None:
            initial = initial.replace(tzinfo=timezone.utc)
        else:
            initial = initial.astimezone(timezone.utc)
        self._now: datetime = initial
        self._monotonic: float = float(monotonic_start)

    def now(self) -> datetime:
        """Return the current simulated UTC timestamp."""
        return self._now

    def timestamp(self) -> float:
        """Return the current simulated UNIX epoch timestamp in seconds."""
        return self._now.timestamp()

    def monotonic(self) -> float:
        """Return the current simulated monotonic clock reading in seconds."""
        return self._monotonic

    def advance(
        self,
        seconds: float = 0.0,
        *,
        days: float = 0.0,
        hours: float = 0.0,
        minutes: float = 0.0,
        milliseconds: float = 0.0,
        microseconds: float = 0.0,
    ) -> datetime:
        """Advance both wall-clock and monotonic time by a non-negative delta.

        :raises ValueError: If the total delta is negative. Use :meth:`skew`
            for backward wall-clock jumps.
        """
        delta = timedelta(
            days=days,
            hours=hours,
            minutes=minutes,
            seconds=seconds,
            milliseconds=milliseconds,
            microseconds=microseconds,
        )
        total_seconds = delta.total_seconds()
        if total_seconds < 0:
            raise ValueError(
                "advance() requires a non-negative delta; use skew() for backward jumps"
            )
        self._now = self._now + delta
        self._monotonic += total_seconds
        return self._now

    def set(self, moment: datetime) -> datetime:
        """Set the simulated wall-clock time without modifying monotonic time."""
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        else:
            moment = moment.astimezone(timezone.utc)
        self._now = moment
        return self._now

    def skew(self, delta: timedelta | float) -> datetime:
        """Shift wall-clock time forward or backward without changing monotonic time.

        :param delta: A :class:`datetime.timedelta` or signed number of seconds.
        """
        shift = delta if isinstance(delta, timedelta) else timedelta(seconds=delta)
        self._now = self._now + shift
        return self._now


def patch_clock(
    monkeypatch: Any,
    targets: Iterable[Tuple[Any, str] | str],
    clock: FakeClock,
    *,
    attribute: str = "now",
) -> FakeClock:
    """Bind a :class:`FakeClock` method onto one or more module/object attributes.

    :param monkeypatch: Pytest ``monkeypatch`` fixture (or compatible object).
    :param targets: Sequence of ``(obj, attr_name)`` tuples or dotted import
        paths accepted by ``monkeypatch.setattr``.
    :param clock: The :class:`FakeClock` instance to bind.
    :param attribute: Clock method name (``"now"``, ``"monotonic"``, or ``"timestamp"``).
    :returns: The bound :class:`FakeClock`.
    """
    callable_attr = getattr(clock, attribute)
    for target in targets:
        if isinstance(target, str):
            monkeypatch.setattr(target, callable_attr)
        else:
            obj, attr_name = target
            monkeypatch.setattr(obj, attr_name, callable_attr)
    return clock
