"""手工升级尚未创建 WBS 的老库；不导入 main，也不碰开发数据库。"""
import importlib.util
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

BACKEND = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("revision,table,column", [
    ("0017_issue_snapshot_stat_score", "issue_snapshot_stats", "score"),
    ("0018_wbs_predecessor_ids", "wbs_items", "predecessor_ids"),
])
@pytest.mark.parametrize("shape", ["missing_table", "missing_column", "current"])
def test_optional_table_migration(revision, table, column, shape):
    spec = importlib.util.spec_from_file_location(
        revision, BACKEND / "alembic" / "versions" / f"{revision}.py"
    )
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        if shape != "missing_table":
            extra = f", {column} TEXT" if shape == "current" else ""
            connection.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, note TEXT{extra})")
            connection.exec_driver_sql(f"INSERT INTO {table} (id, note) VALUES (1, '保留原始数据')")
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()  # 重跑不能重复加列或清理数据。
        if shape == "missing_table":
            assert not sa.inspect(connection).has_table(table)
        else:
            assert column in {c["name"] for c in sa.inspect(connection).get_columns(table)}
            assert connection.exec_driver_sql(f"SELECT note FROM {table}").scalar_one() == "保留原始数据"
    engine.dispose()


@pytest.fixture
def isolated_backend(tmp_path):
    root = tmp_path / "backend"
    root.mkdir()
    for name in ("database.py", "database_upgrade.py", "models.py", "requirement_identity.py", "license_algorithms.py", "alembic.ini"):
        shutil.copy2(BACKEND / name, root / name)
    shutil.copytree(BACKEND / "alembic", root / "alembic")
    (root / "scripts").mkdir()
    shutil.copy2(BACKEND / "scripts" / "prepare_database_upgrade.py", root / "scripts")
    return root


def run(root, *args, success=True):
    result = subprocess.run([sys.executable, *args], cwd=root, capture_output=True,
                            text=True, encoding="utf-8", timeout=40)
    if success:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


@pytest.mark.parametrize("revision", ["0016_special_overview_light", "0017_issue_snapshot_stat_score"])
@pytest.mark.parametrize("entry", ["cli", "python_api"])
def test_upgrade_head_prepares_old_database_without_data_loss(isolated_backend, revision, entry):
    root = isolated_backend
    run(root, "-c", """
from database import Base, engine
import models
tables = [t for t in Base.metadata.sorted_tables
          if t.name not in {'wbs_items', 'wbs_plans', 'issue_snapshot_stats',
                            'machine_licenses', 'machine_license_files'}]
Base.metadata.create_all(bind=engine, tables=tables)
with engine.begin() as c:
    c.execute(models.Customer.__table__.insert().values(id=91, code='保留客户'))
    c.execute(models.Special.__table__.insert().values(id=92, name='保留专项'))
    c.execute(models.AnnualIteration.__table__.insert().values(id=93, year=2026, month=12))
    c.execute(models.IterationRequirement.__table__.insert().values(id=94, iteration_id=93, title='保留需求'))
""")
    run(root, "-m", "alembic", "stamp", revision)
    if entry == "cli":
        result = run(root, "-m", "alembic", "upgrade", "head")
    else:
        result = run(root, "-c", "from alembic import command; from alembic.config import Config; command.upgrade(Config('alembic.ini'), 'head')")
    assert "完整备份" in result.stdout
    backups = list(root.glob("app.db.before-upgrade-*.bak"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("SELECT version_num FROM alembic_version").fetchone() == (revision,)
        assert backup.execute("SELECT name FROM sqlite_master WHERE name='wbs_items'").fetchall() == []
    run(root, "-m", "alembic", "upgrade", "head")
    assert list(root.glob("app.db.before-upgrade-*.bak")) == backups
    with sqlite3.connect(root / "app.db") as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0025_machine_version_history",)
        for table, column, value in (("customers", "code", "保留客户"),
                                     ("specials", "name", "保留专项"),
                                     ("iteration_requirements", "title", "保留需求")):
            assert conn.execute(f"SELECT {column} FROM {table}").fetchall() == [(value,)]
        assert conn.execute("SELECT COUNT(*) FROM annual_iterations").fetchone() == (1,)
        assert conn.execute("SELECT COUNT(*) FROM wbs_items").fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM machine_license_files").fetchone() == (0,)
        assert conn.execute("PRAGMA quick_check").fetchall() == [("ok",)]


def test_preparation_backs_up_committed_wal_and_does_not_alter_existing_tables(isolated_backend):
    root = isolated_backend
    with sqlite3.connect(root / "app.db") as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, code TEXT)")
        conn.execute("INSERT INTO customers VALUES (1, 'WAL中的客户')")
        conn.commit()
        assert (root / "app.db-wal").stat().st_size > 0
        result = run(root, "scripts/prepare_database_upgrade.py")
        assert "需要补建的表" in result.stdout
        assert conn.execute("SELECT code FROM customers").fetchall() == [("WAL中的客户",)]
        assert [r[1] for r in conn.execute("PRAGMA table_info(customers)")] == ["id", "code"]
    backups = list(root.glob("app.db.before-upgrade-*.bak"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert backup.execute("SELECT code FROM customers").fetchall() == [("WAL中的客户",)]
        assert backup.execute("SELECT name FROM sqlite_master WHERE name='wbs_items'").fetchall() == []


def test_preparation_refuses_to_create_empty_database(isolated_backend):
    result = run(isolated_backend, "scripts/prepare_database_upgrade.py", success=False)
    assert result.returncode != 0
    assert "不会创建空库" in result.stderr
    assert not (isolated_backend / "app.db").exists()
    assert not list(isolated_backend.glob("*.bak"))


def test_read_stamp_and_offline_commands_do_not_prepare_database(isolated_backend):
    root = isolated_backend
    run(root, "-m", "alembic", "stamp", "0017_issue_snapshot_stat_score")
    run(root, "-m", "alembic", "current")
    run(root, "-m", "alembic", "upgrade", "head:head", "--sql")
    run(root, "-m", "alembic", "stamp", "head")
    with sqlite3.connect(root / "app.db") as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [("alembic_version",)]
    assert not list(root.glob("*.bak"))


def test_downgrade_does_not_repair_missing_tables(isolated_backend):
    root = isolated_backend
    run(root, "-m", "alembic", "upgrade", "head")
    with sqlite3.connect(root / "app.db") as conn:
        conn.execute("DROP TABLE wbs_items")
    run(root, "-m", "alembic", "downgrade", "-1")
    with sqlite3.connect(root / "app.db") as conn:
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='wbs_items'").fetchall() == []
    assert not list(root.glob("*.bak"))


def test_backup_failure_blocks_schema_and_version_changes(isolated_backend):
    root = isolated_backend
    run(root, "-m", "alembic", "stamp", "0017_issue_snapshot_stat_score")
    result = run(root, "-c", """
from unittest.mock import patch
from alembic import command
from alembic.config import Config
with patch('database_upgrade.backup_sqlite_database', side_effect=OSError('backup failed')):
    command.upgrade(Config('alembic.ini'), 'head')
""", success=False)
    assert result.returncode != 0
    assert "backup failed" in result.stderr
    with sqlite3.connect(root / "app.db") as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone() == ("0017_issue_snapshot_stat_score",)
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [("alembic_version",)]
