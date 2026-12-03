"""Instance entry point, also used by the Windows startup task."""
import json
import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
ROOT = APP.parent
BACKEND = APP / "backend"
os.chdir(BACKEND)
sys.path[:0] = [str(APP / "packages"), str(BACKEND)]
os.environ["PYTHONPATH"] = str(APP / "packages")  # 问题单采集脚本子进程也使用本实例依赖。
settings = json.loads((ROOT / "instance.json").read_text(encoding="utf-8"))
os.environ["APP_SECRET_KEY"] = (ROOT / "secret").read_text(encoding="ascii").strip()
if os.name == "nt":
    import faulthandler
    log = open(ROOT / "logs" / "service.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log
    faulthandler.enable(log)

import uvicorn
from fastapi import HTTPException
from starlette.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StaticError
from sqlalchemy import inspect, text
from alembic.script import ScriptDirectory
from alembic.config import Config
from main import app, engine

with engine.connect() as conn:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    if not inspect(conn).has_table("alembic_version") or set(conn.execute(
        text("SELECT version_num FROM alembic_version")).scalars()) != set(ScriptDirectory.from_config(cfg).get_heads()):
        raise RuntimeError("数据库迁移未完成，请查看启动日志")

# 首次安装先设置管理员密码再开放监听。仅在新实例目录有这个一次性文件。
initial = BACKEND / ".initial-password"
if initial.exists():
    from auth import hash_password
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET password_hash=:password WHERE username='admin'"),
                     {"password": hash_password(initial.read_text(encoding="utf-8"))})
    initial.unlink()

class Frontend(StaticFiles):
    async def get_response(self, path, scope):
        if path.split("/", 1)[0] == "api":
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except StaticError as exc:
            headers = dict(scope.get("headers", []))
            if exc.status_code == 404 and b"text/html" in headers.get(b"accept", b"") and not path.startswith("assets/"):
                return await super().get_response("index.html", scope)
            raise

app.mount("/", Frontend(directory=APP / "dist", html=True))
uvicorn.run(app, host=settings["host"], port=settings["port"], workers=1)
