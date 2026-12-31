"""Tests for FakeClock and patch_clock helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from bsm_test_utils.clock import FakeClock, patch_clock


def test_fake_clock_normalizes_utc_and_advances():
    naive = datetime(2026, 6, 15, 12, 0, 0)
    clock = FakeClock(naive, monotonic_start=10.0)
    assert clock.now() == datetime(2026, 6, 15, 12, 0, 0, tzinfo=timezone.utc)
    assert clock.monotonic() == 10.0

    clock.advance(seconds=30, minutes=2)
    assert clock.now() == datetime(2026, 6, 15, 12, 2, 30, tzinfo=timezone.utc)
    assert clock.monotonic() == 160.0
    assert clock.timestamp() == clock.now().timestamp()


def test_fake_clock_advance_rejects_negative_delta():
    clock = FakeClock()
    with pytest.raises(ValueError, match="non-negative"):
        clock.advance(seconds=-1)


def test_fake_clock_skew_and_set_do_not_change_monotonic():
    clock = FakeClock(
        datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc), monotonic_start=5.0
    )
    clock.skew(timedelta(minutes=-15))
    assert clock.now() == datetime(2026, 1, 1, 9, 45, tzinfo=timezone.utc)
    assert clock.monotonic() == 5.0

    clock.skew(60.0)
    assert clock.now() == datetime(2026, 1, 1, 9, 46, tzinfo=timezone.utc)
    assert clock.monotonic() == 5.0

    target = datetime(2027, 2, 3, 4, 5, tzinfo=timezone.utc)
    clock.set(target)
    assert clock.now() == target
    assert clock.monotonic() == 5.0


def test_patch_clock_binds_targets(monkeypatch, fake_clock):
    holder = SimpleNamespace(now=lambda: None, mono=lambda: -1.0)
    patch_clock(monkeypatch, [(holder, "now")], fake_clock, attribute="now")
    patch_clock(monkeypatch, [(holder, "mono")], fake_clock, attribute="monotonic")

    fake_clock.advance(seconds=42)
    assert holder.now() == fake_clock.now()
    assert holder.mono() == 42.0
