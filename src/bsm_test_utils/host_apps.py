"""BSM-agnostic synthetic host application harnesses for standalone subsystem tests."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

LifecycleHook = Callable[[], Awaitable[None] | None]


@dataclass(frozen=True)
class SyntheticAppPaths:
    """Isolated directory layout for a synthetic non-BSM host application."""

    root: Path
    config_dir: Path
    data_dir: Path
    logs_dir: Path
    plugins_dir: Path
    backups_dir: Path
    secrets_dir: Path

    @classmethod
    def create(
        cls, base_dir: Path | str, *, name: str = "synthetic_host"
    ) -> "SyntheticAppPaths":
        """Create and return an isolated host directory tree under ``base_dir``."""
        root = Path(base_dir) / name
        paths = cls(
            root=root,
            config_dir=root / "config",
            data_dir=root / "data",
            logs_dir=root / "logs",
            plugins_dir=root / "plugins",
            backups_dir=root / "backups",
            secrets_dir=root / "secrets",
        )
        for directory in (
            paths.root,
            paths.config_dir,
            paths.data_dir,
            paths.logs_dir,
            paths.plugins_dir,
            paths.backups_dir,
            paths.secrets_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        return paths


class SyntheticWorkerHost:
    """Lightweight async host container for embedding subsystems without BSM.

    Provides startup/shutdown lifecycle hooks, background task tracking, and a
    simple key/value service registry without any third-party dependencies.
    """

    def __init__(self, paths: SyntheticAppPaths) -> None:
        self.paths = paths
        self.services: Dict[str, Any] = {}
        self._startup_hooks: List[LifecycleHook] = []
        self._shutdown_hooks: List[LifecycleHook] = []
        self._tasks: List[asyncio.Task[Any]] = []
        self.started: bool = False

    def register_service(self, name: str, service: Any) -> Any:
        """Attach an arbitrary subsystem instance to this synthetic host."""
        self.services[name] = service
        return service

    def on_startup(self, hook: LifecycleHook) -> None:
        """Register a sync or async callable to run during :meth:`start`."""
        self._startup_hooks.append(hook)

    def on_shutdown(self, hook: LifecycleHook) -> None:
        """Register a sync or async callable to run in LIFO order during :meth:`stop`."""
        self._shutdown_hooks.append(hook)

    def spawn(
        self, coro: Awaitable[Any], *, name: Optional[str] = None
    ) -> asyncio.Task[Any]:
        """Schedule a managed background task that will be cancelled on :meth:`stop`."""
        task: asyncio.Task[Any] = asyncio.create_task(coro, name=name)  # type: ignore[arg-type]
        self._tasks.append(task)
        return task

    async def start(self) -> "SyntheticWorkerHost":
        """Execute all registered startup hooks in registration order."""
        if self.started:
            return self
        for hook in self._startup_hooks:
            result = hook()
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                await result
        self.started = True
        return self

    async def stop(self) -> None:
        """Cancel managed background tasks and run shutdown hooks in LIFO order."""
        for task in list(self._tasks):
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

        for hook in reversed(self._shutdown_hooks):
            result = hook()
            if asyncio.iscoroutine(result) or isinstance(result, Awaitable):
                await result
        self.started = False

    async def __aenter__(self) -> "SyntheticWorkerHost":
        return await self.start()

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.stop()


class SyntheticFastAPIHost:
    """Minimal non-BSM FastAPI host wrapper for subsystem integration tests.

    Lazily imports ``fastapi`` so ``bsm-test-utils`` remains zero-dependency.
    """

    def __init__(
        self,
        paths: SyntheticAppPaths,
        *,
        title: str = "Synthetic Subsystem Host",
        routers: Sequence[Any] = (),
        on_startup: Sequence[LifecycleHook] = (),
        on_shutdown: Sequence[LifecycleHook] = (),
    ) -> None:
        from fastapi import FastAPI  # type: ignore[import-not-found]

        self.paths = paths
        self.worker = SyntheticWorkerHost(paths)
        for hook in on_startup:
            self.worker.on_startup(hook)
        for hook in on_shutdown:
            self.worker.on_shutdown(hook)

        @contextlib.asynccontextmanager
        async def _lifespan(_app: Any) -> Any:
            await self.worker.start()
            try:
                yield
            finally:
                await self.worker.stop()

        self.app = FastAPI(title=title, lifespan=_lifespan)
        self.app.state.host = self.worker
        self.app.state.paths = paths
        for router in routers:
            self.app.include_router(router)


class SyntheticCLIHost:
    """Minimal non-BSM Click CLI host wrapper for subsystem command tests.

    Lazily imports ``click`` so ``bsm-test-utils`` remains zero-dependency.
    """

    def __init__(
        self,
        paths: SyntheticAppPaths,
        *,
        name: str = "synthetic-cli",
        context_obj: Optional[Dict[str, Any]] = None,
    ) -> None:
        import click  # type: ignore[import-not-found]
        from click.testing import CliRunner  # type: ignore[import-not-found]

        self.paths = paths
        self.context_obj: Dict[str, Any] = (
            dict(context_obj) if context_obj is not None else {"paths": paths}
        )
        self._runner = CliRunner()

        @click.group(name=name)
        @click.pass_context
        def _cli(ctx: Any) -> None:
            ctx.obj = self.context_obj

        self.cli = _cli

    def add_command(self, command: Any, *, name: Optional[str] = None) -> None:
        """Mount a Click command or subgroup onto the synthetic CLI root."""
        self.cli.add_command(command, name=name)

    def invoke(self, args: Sequence[str], **kwargs: Any) -> Any:
        """Invoke the synthetic CLI with ``args`` via :class:`click.testing.CliRunner`."""
        return self._runner.invoke(self.cli, list(args), **kwargs)
