"""Async concurrency, rendezvous, and cancellation fault-injection helpers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Awaitable, Generic, List, Optional, Tuple, TypeVar

T = TypeVar("T")


class AsyncBarrier:
    """Deterministic ``n``-party async rendezvous barrier with timeout protection.

    All participating coroutines wait until ``parties`` callers arrive, then
    proceed together. A timeout prevents tests from hanging indefinitely if one
    branch fails before reaching the barrier.
    """

    def __init__(self, parties: int, *, timeout: float = 5.0) -> None:
        if parties < 1:
            raise ValueError("parties must be >= 1")
        self._parties = parties
        self._timeout = timeout
        self._arrived = 0
        self._event = asyncio.Event()
        self._broken = False

    @property
    def parties(self) -> int:
        """Total number of callers required to trip the barrier."""
        return self._parties

    @property
    def arrived(self) -> int:
        """Number of callers currently waiting at the barrier."""
        return self._arrived

    async def wait(self) -> int:
        """Wait until all parties arrive and return the 0-based arrival index.

        :raises RuntimeError: If the barrier was broken by a previous failure.
        :raises TimeoutError: If remaining parties do not arrive within ``timeout``.
        """
        if self._broken:
            raise RuntimeError("AsyncBarrier is broken")
        index = self._arrived
        self._arrived += 1
        if self._arrived >= self._parties:
            self._event.set()
            return index
        try:
            async with asyncio.timeout(self._timeout):
                await self._event.wait()
        except TimeoutError:
            self._broken = True
            self._event.set()
            raise
        if self._broken:
            raise RuntimeError("AsyncBarrier was broken while waiting")
        return index

    def reset(self) -> None:
        """Reset arrival count and state for reuse."""
        self._arrived = 0
        self._broken = False
        self._event.clear()


class TaskGate:
    """Pause/release gate for deterministic task interleaving and cancellation tests."""

    def __init__(self, *, timeout: float = 5.0) -> None:
        self._timeout = timeout
        self._entered = asyncio.Event()
        self._released = asyncio.Event()
        self._enter_count = 0

    @property
    def enter_count(self) -> int:
        """Number of times callers have reached :meth:`wait`."""
        return self._enter_count

    async def wait(self) -> None:
        """Signal entry and block until :meth:`release` is called."""
        self._enter_count += 1
        self._entered.set()
        async with asyncio.timeout(self._timeout):
            await self._released.wait()

    async def wait_entered(self) -> None:
        """Wait until at least one caller has entered :meth:`wait`."""
        async with asyncio.timeout(self._timeout):
            await self._entered.wait()

    def release(self) -> None:
        """Unblock all callers waiting on this gate."""
        self._released.set()

    def reset(self) -> None:
        """Reset both entered and released events."""
        self._enter_count = 0
        self._entered.clear()
        self._released.clear()


class CancellationInjector:
    """Raise :class:`asyncio.CancelledError` at a configured call count or checkpoint."""

    def __init__(
        self,
        *,
        on_call: int = 1,
        checkpoint: Optional[str] = None,
        message: str = "Injected cancellation",
    ) -> None:
        if on_call < 1:
            raise ValueError("on_call must be >= 1")
        self._on_call = on_call
        self._checkpoint = checkpoint
        self._message = message
        self._calls = 0
        self._triggered = False

    @property
    def calls(self) -> int:
        """Number of matching checkpoint hits observed so far."""
        return self._calls

    @property
    def triggered(self) -> bool:
        """Whether cancellation has been raised at least once."""
        return self._triggered

    def hit(self, checkpoint: Optional[str] = None) -> None:
        """Record a checkpoint hit and raise ``CancelledError`` when armed."""
        if self._checkpoint is not None and checkpoint != self._checkpoint:
            return
        self._calls += 1
        if self._calls == self._on_call:
            self._triggered = True
            raise asyncio.CancelledError(self._message)


@dataclass(frozen=True)
class RaceResult(Generic[T]):
    """Outcome summary of concurrent coroutines executed via :func:`run_concurrent`."""

    values: Tuple[T, ...]
    exceptions: Tuple[BaseException, ...]
    outcomes: Tuple[Any, ...]

    @property
    def success_count(self) -> int:
        """Number of tasks that completed without raising."""
        return len(self.values)

    @property
    def failure_count(self) -> int:
        """Number of tasks that raised an exception."""
        return len(self.exceptions)


async def run_concurrent(
    *coros: Awaitable[T],
    timeout: float = 10.0,
) -> RaceResult[T]:
    """Run coroutines concurrently under a timeout and partition results vs. exceptions."""
    async with asyncio.timeout(timeout):
        raw = await asyncio.gather(*coros, return_exceptions=True)
    values: List[T] = []
    exceptions: List[BaseException] = []
    for item in raw:
        if isinstance(item, BaseException):
            exceptions.append(item)
        else:
            values.append(item)
    return RaceResult(
        values=tuple(values),
        exceptions=tuple(exceptions),
        outcomes=tuple(raw),
    )
