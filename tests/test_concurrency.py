"""Tests for async concurrency and cancellation fault-injection helpers."""

from __future__ import annotations

import asyncio

import pytest

from bsm_test_utils.concurrency import (
    AsyncBarrier,
    CancellationInjector,
    TaskGate,
    run_concurrent,
)


def test_async_barrier_rendezvous_and_timeout():
    async def _run() -> None:
        barrier = AsyncBarrier(2, timeout=1.0)
        order = []

        async def _worker(tag: str) -> int:
            order.append(f"before-{tag}")
            idx = await barrier.wait()
            order.append(f"after-{tag}")
            return idx

        result = await run_concurrent(_worker("a"), _worker("b"))
        assert result.success_count == 2
        assert result.failure_count == 0
        assert sorted(result.values) == [0, 1]
        assert set(order[:2]) == {"before-a", "before-b"}

        barrier.reset()
        short = AsyncBarrier(2, timeout=0.05)
        with pytest.raises(TimeoutError):
            await short.wait()
        with pytest.raises(RuntimeError, match="broken"):
            await short.wait()

    asyncio.run(_run())


def test_task_gate_interleaves_deterministically(task_gate):
    async def _run() -> None:
        events = []

        async def _worker() -> str:
            events.append("entered")
            await task_gate.wait()
            events.append("released")
            return "ok"

        task = asyncio.create_task(_worker())
        await task_gate.wait_entered()
        assert task_gate.enter_count == 1
        assert events == ["entered"]

        task_gate.release()
        assert await task == "ok"
        assert events == ["entered", "released"]

    asyncio.run(_run())


def test_cancellation_injector_and_run_concurrent():
    async def _run() -> None:
        injector = CancellationInjector(on_call=2, checkpoint="commit")
        injector.hit("other")
        assert injector.calls == 0
        injector.hit("commit")
        assert injector.calls == 1
        assert not injector.triggered

        with pytest.raises(asyncio.CancelledError, match="Injected cancellation"):
            injector.hit("commit")
        assert injector.triggered

        async def _ok() -> int:
            return 7

        async def _fail() -> int:
            raise ValueError("boom")

        res = await run_concurrent(_ok(), _fail())
        assert res.values == (7,)
        assert res.failure_count == 1
        assert isinstance(res.exceptions[0], ValueError)

    asyncio.run(_run())


def test_validation_errors():
    with pytest.raises(ValueError):
        AsyncBarrier(0)
    with pytest.raises(ValueError):
        CancellationInjector(on_call=0)
    gate = TaskGate()
    gate.release()
    gate.reset()
    assert gate.enter_count == 0
