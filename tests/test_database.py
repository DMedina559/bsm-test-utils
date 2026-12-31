"""Tests for multi-DB URL normalization and isolated database helpers."""

from __future__ import annotations

import pytest

from bsm_test_utils.database import (
    get_ci_database_targets,
    isolated_database_url,
    normalize_database_urls,
)


@pytest.mark.parametrize(
    ("raw", "dialect", "sync_prefix", "async_prefix"),
    [
        (
            "sqlite:///tmp/a.db",
            "sqlite",
            "sqlite:///tmp/a.db",
            "sqlite+aiosqlite:///tmp/a.db",
        ),
        (
            "sqlite+aiosqlite:///tmp/a.db",
            "sqlite",
            "sqlite:///tmp/a.db",
            "sqlite+aiosqlite:///tmp/a.db",
        ),
        (
            "postgresql://u:p@localhost:5432/app",
            "postgresql",
            "postgresql+psycopg://u:p@localhost:5432/app",
            "postgresql+asyncpg://u:p@localhost:5432/app",
        ),
        (
            "postgresql+asyncpg://u:p@localhost:5432/app",
            "postgresql",
            "postgresql+psycopg://u:p@localhost:5432/app",
            "postgresql+asyncpg://u:p@localhost:5432/app",
        ),
        (
            "mariadb://u:p@localhost:3306/app",
            "mariadb",
            "mysql+pymysql://u:p@localhost:3306/app",
            "mysql+aiomysql://u:p@localhost:3306/app",
        ),
        (
            "mysql+aiomysql://u:p@localhost:3306/app",
            "mysql",
            "mysql+pymysql://u:p@localhost:3306/app",
            "mysql+aiomysql://u:p@localhost:3306/app",
        ),
    ],
)
def test_normalize_database_urls(raw, dialect, sync_prefix, async_prefix):
    target = normalize_database_urls(raw)
    assert target.dialect == dialect
    assert target.sync_url == sync_prefix
    assert target.async_url == async_prefix


def test_normalize_database_urls_rejects_unknown_scheme():
    with pytest.raises(ValueError, match="Unsupported database URL scheme"):
        normalize_database_urls("oracle://localhost/xe")


def test_get_ci_database_targets_deduplicates_and_defaults(tmp_path):
    default_targets = get_ci_database_targets({}, default_sqlite_path=tmp_path / "d.db")
    assert len(default_targets) == 1
    assert default_targets[0].dialect == "sqlite"
    assert str(tmp_path / "d.db") in default_targets[0].sync_url

    env = {
        "BSM_TEST_DB_URL": "postgresql://u:p@localhost/db",
        "BSM_TEST_POSTGRES_URL": "postgresql+asyncpg://u:p@localhost/db",
        "BSM_TEST_MARIADB_URL": "mariadb://u:p@localhost/db",
    }
    targets = get_ci_database_targets(env)
    assert [t.dialect for t in targets] == ["postgresql", "mariadb"]


def test_isolated_database_url_sqlite(tmp_path, db_target):
    assert db_target.dialect == "sqlite"
    assert db_target.sync_url.startswith("sqlite:///")
    assert db_target.async_url.startswith("sqlite+aiosqlite:///")

    with isolated_database_url("sqlite:///:memory:", tmp_path) as mem:
        assert mem.sync_url == "sqlite:///:memory:"

    with pytest.raises(ValueError, match="SQL identifier"):
        with isolated_database_url("sqlite:///a.db", tmp_path, prefix="bad-prefix!"):
            pass
