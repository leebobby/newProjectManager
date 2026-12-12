"""备份现有 SQLite 数据库并补建缺失的表，不跳过或执行 Alembic 迁移。

先停止后端；在 backend 目录、项目虚拟环境中执行：
    python scripts/prepare_database_upgrade.py
    python -m alembic upgrade head

现有表的列和数据不由本脚本修改；其升级仍由 Alembic 负责。
"""
import os
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]


def prepare() -> Path:
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from database import Base, engine
    import models  # noqa: F401  注册模型，不导入 main 或触发种子数据。
    from database_upgrade import prepare_upgrade

    if engine.url.get_backend_name() != "sqlite" or not engine.url.database:
        raise RuntimeError("此脚本仅支持项目现有的 SQLite 文件数据库。")
    database = Path(engine.url.database).resolve()
    print(f"数据库：{database}", flush=True)
    if not database.is_file():
        raise FileNotFoundError("数据库文件不存在，已停止；不会创建空库。")

    with engine.begin() as connection:
        backup = prepare_upgrade(connection, Base.metadata, force_backup=True)
    engine.dispose()
    print("准备完成。请继续执行：python -m alembic upgrade head", flush=True)
    return backup


if __name__ == "__main__":
    try:
        prepare()
    except Exception as exc:
        print(f"升级准备失败：{exc}", file=sys.stderr, flush=True)
        sys.exit(1)
