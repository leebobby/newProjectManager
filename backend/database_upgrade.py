"""升级到 head 前的备份和缺表补齐；供 Alembic 与维护脚本共用。"""
from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

import sqlalchemy as sa


def backup_sqlite_database(database: Path) -> Path:
    backup = database.with_name(
        f"{database.name}.before-upgrade-{datetime.now():%Y%m%d-%H%M%S-%f}.bak"
    )
    # backup API 包含 WAL 中已提交的数据；只复制 app.db 会漏掉这些写入。
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
        check = source.execute("PRAGMA quick_check").fetchall()
        if check != [("ok",)]:
            raise RuntimeError(f"数据库检查未通过，已停止：{check}")
        with closing(sqlite3.connect(str(backup))) as target:
            source.backup(target)
    print(f"完整备份：{backup}", flush=True)
    return backup


def prepare_upgrade(connection, metadata, *, needs_migrations=False, force_backup=False):
    """任何建表前先备份；已追平且没有缺表时不重复备份，不改现有表或版本号。"""
    tables = set(sa.inspect(connection).get_table_names())
    missing = sorted(set(metadata.tables) - tables)
    if not (needs_migrations or missing or force_backup):
        return None

    backup = None
    if connection.dialect.name == "sqlite":
        filename = connection.engine.url.database
        if not filename or filename == ":memory:":
            raise RuntimeError("自动升级准备仅支持 SQLite 文件数据库。")
        database = Path(filename).resolve()
        print(f"数据库：{database}", flush=True)
        if tables or force_backup:
            backup = backup_sqlite_database(database)
        else:
            print("全新数据库，无需备份。", flush=True)
    print(f"需要补建的表：{', '.join(missing) or '无'}", flush=True)
    metadata.create_all(bind=connection, checkfirst=True)
    return backup
