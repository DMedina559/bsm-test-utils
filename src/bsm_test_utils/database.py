"""Multi-database URL normalization and ephemeral schema/database helpers."""

from __future__ import annotations

import contextlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Mapping, Optional
from urllib.parse import urlsplit, urlunsplit

_SAFE_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


@dataclass(frozen=True)
class DatabaseTarget:
    """Normalized synchronous and asynchronous SQLAlchemy URLs for a database engine."""

    dialect: str
    sync_url: str
    async_url: str
    is_ephemeral: bool = True


def normalize_database_urls(url: str, *, is_ephemeral: bool = True) -> DatabaseTarget:
    """Normalize a SQLite, PostgreSQL, or MariaDB/MySQL URL into sync/async pairs.

    :param url: Raw SQLAlchemy or libpq/MySQL connection URL.
    :param is_ephemeral: Whether the target represents a disposable test database.
    :returns: A :class:`DatabaseTarget` with both ``sync_url`` and ``async_url``.
    :raises ValueError: If the URL scheme is unsupported.
    """
    raw = url.strip()
    if raw.startswith("sqlite+aiosqlite://"):
        sync_url = "sqlite://" + raw[len("sqlite+aiosqlite://") :]
        return DatabaseTarget("sqlite", sync_url, raw, is_ephemeral=is_ephemeral)
    if raw.startswith("sqlite://"):
        async_url = "sqlite+aiosqlite://" + raw[len("sqlite://") :]
        return DatabaseTarget("sqlite", raw, async_url, is_ephemeral=is_ephemeral)

    if raw.startswith(
        (
            "postgresql+asyncpg://",
            "postgresql+psycopg://",
            "postgresql://",
            "postgres://",
        )
    ):
        rest = raw.split("://", 1)[1]
        return DatabaseTarget(
            "postgresql",
            f"postgresql+psycopg://{rest}",
            f"postgresql+asyncpg://{rest}",
            is_ephemeral=is_ephemeral,
        )

    if raw.startswith(
        (
            "mysql+aiomysql://",
            "mysql+pymysql://",
            "mysql://",
            "mariadb+aiomysql://",
            "mariadb+pymysql://",
            "mariadb://",
        )
    ):
        rest = raw.split("://", 1)[1]
        dialect = "mariadb" if raw.startswith("mariadb") else "mysql"
        return DatabaseTarget(
            dialect,
            f"mysql+pymysql://{rest}",
            f"mysql+aiomysql://{rest}",
            is_ephemeral=is_ephemeral,
        )

    raise ValueError(f"Unsupported database URL scheme: {url!r}")


def get_ci_database_targets(
    env: Optional[Mapping[str, str]] = None,
    *,
    default_sqlite_path: Optional[Path] = None,
) -> List[DatabaseTarget]:
    """Collect configured database targets from standard CI environment variables.

    Inspects ``BSM_TEST_DB_URL``, ``BSM_TEST_POSTGRES_URL``, and
    ``BSM_TEST_MARIADB_URL``. Falls back to a local SQLite target when none are
    set.
    """
    source = os.environ if env is None else env
    targets: List[DatabaseTarget] = []
    seen_async: set[str] = set()

    for key in ("BSM_TEST_DB_URL", "BSM_TEST_POSTGRES_URL", "BSM_TEST_MARIADB_URL"):
        val = source.get(key, "").strip()
        if not val:
            continue
        target = normalize_database_urls(val)
        if target.async_url not in seen_async:
            seen_async.add(target.async_url)
            targets.append(target)

    if not targets:
        sqlite_url = (
            f"sqlite:///{default_sqlite_path}"
            if default_sqlite_path is not None
            else "sqlite:///:memory:"
        )
        targets.append(normalize_database_urls(sqlite_url))

    return targets


def _replace_url_database(url: str, db_name: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit(
        (parsed.scheme, parsed.netloc, f"/{db_name}", parsed.query, parsed.fragment)
    )


@contextlib.contextmanager
def isolated_database_url(
    base_url: str,
    tmp_path: Path,
    *,
    prefix: str = "bsm_test",
) -> Iterator[DatabaseTarget]:
    """Yield an isolated :class:`DatabaseTarget` and tear down ephemeral DBs on exit.

    - **SQLite**: allocates a unique ``.db`` file inside ``tmp_path``.
    - **PostgreSQL**: creates and drops a temporary database via ``psycopg``
      (lazily imported) so tests run in complete isolation against a shared
      service container.
    - **MariaDB / MySQL**: creates and drops a temporary database via ``pymysql``
      (lazily imported).
    """
    if not _SAFE_IDENT_RE.match(prefix):
        raise ValueError(f"prefix must be a valid SQL identifier: {prefix!r}")

    normalized = normalize_database_urls(base_url)
    suffix = uuid.uuid4().hex[:12]
    db_name = f"{prefix}_{suffix}"

    if normalized.dialect == "sqlite":
        if ":memory:" in normalized.sync_url:
            yield normalized
            return
        db_file = Path(tmp_path) / f"{db_name}.db"
        db_file.parent.mkdir(parents=True, exist_ok=True)
        yield normalize_database_urls(f"sqlite:///{db_file}")
        return

    if normalized.dialect == "postgresql":
        import psycopg  # type: ignore[import-not-found]

        admin_url = "postgresql://" + normalized.sync_url.split("://", 1)[1]
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(f'CREATE DATABASE "{db_name}"')
        try:
            yield normalize_database_urls(
                _replace_url_database(normalized.sync_url, db_name)
            )
        finally:
            with psycopg.connect(admin_url, autocommit=True) as conn:
                conn.execute(
                    "SELECT pg_terminate_backend(pid) "
                    "FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (db_name,),
                )
                conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
        return

    if normalized.dialect in ("mysql", "mariadb"):
        import pymysql  # type: ignore[import-not-found]

        parsed = urlsplit(normalized.sync_url)
        conn = pymysql.connect(
            host=parsed.hostname or "127.0.0.1",
            port=parsed.port or 3306,
            user=parsed.username or "root",
            password=parsed.password or "",
            autocommit=True,
        )
        try:
            with conn.cursor() as cur:
                cur.execute(f"CREATE DATABASE `{db_name}`")
        finally:
            conn.close()
        try:
            yield normalize_database_urls(
                _replace_url_database(normalized.sync_url, db_name)
            )
        finally:
            conn = pymysql.connect(
                host=parsed.hostname or "127.0.0.1",
                port=parsed.port or 3306,
                user=parsed.username or "root",
                password=parsed.password or "",
                autocommit=True,
            )
            try:
                with conn.cursor() as cur:
                    cur.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
            finally:
                conn.close()
        return

    raise ValueError(f"Unsupported database dialect: {normalized.dialect}")
