"""Tests for BSM-agnostic synthetic host application harnesses."""

from __future__ import annotations

import asyncio

import pytest

from bsm_test_utils.host_apps import (
    SyntheticAppPaths,
    SyntheticCLIHost,
    SyntheticFastAPIHost,
)


def test_synthetic_app_paths_creates_all_directories(synthetic_app_paths):
    for directory in (
        synthetic_app_paths.root,
        synthetic_app_paths.config_dir,
        synthetic_app_paths.data_dir,
        synthetic_app_paths.logs_dir,
        synthetic_app_paths.plugins_dir,
        synthetic_app_paths.backups_dir,
        synthetic_app_paths.secrets_dir,
    ):
        assert directory.is_dir()


def test_synthetic_worker_host_lifecycle_and_task_cancellation(synthetic_worker_host):
    async def _run() -> None:
        events = []
        cancelled = False

        async def _bg() -> None:
            nonlocal cancelled
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled = True
                raise

        synthetic_worker_host.register_service("demo", {"ok": True})
        synthetic_worker_host.on_startup(lambda: events.append("start-1"))
        synthetic_worker_host.on_shutdown(lambda: events.append("stop-1"))
        synthetic_worker_host.on_shutdown(lambda: events.append("stop-2"))

        async with synthetic_worker_host as host:
            assert host.started
            assert host.services["demo"] == {"ok": True}
            host.spawn(_bg(), name="sleeper")
            await asyncio.sleep(0)

        assert not synthetic_worker_host.started
        assert cancelled
        assert events == ["start-1", "stop-2", "stop-1"]

    asyncio.run(_run())


def test_synthetic_cli_host_if_click_installed(tmp_path):
    click = pytest.importorskip("click")
    paths = SyntheticAppPaths.create(tmp_path, name="cli_host")
    host = SyntheticCLIHost(paths)

    @click.command("ping")
    @click.pass_obj
    def _ping(obj):
        click.echo(f"pong:{obj['paths'].data_dir.name}")

    host.add_command(_ping)
    result = host.invoke(["ping"])
    assert result.exit_code == 0
    assert result.output.strip() == "pong:data"


def test_synthetic_fastapi_host_if_fastapi_installed(tmp_path):
    fastapi = pytest.importorskip("fastapi")
    paths = SyntheticAppPaths.create(tmp_path, name="api_host")
    router = fastapi.APIRouter()

    @router.get("/health")
    async def _health():
        return {"status": "ok"}

    host = SyntheticFastAPIHost(paths, routers=[router])
    assert host.app.state.paths == paths
    assert "/health" in host.app.openapi()["paths"]
