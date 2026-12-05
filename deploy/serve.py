"""Instance entry point, also used by the Windows startup task."""
import json
import os
from pathlib import Path
import sys
import threading

APP = Path(__file__).resolve().parent
ROOT = APP.parent
BACKEND = APP / "backend"
os.chdir(BACKEND)

# 加载实例级环境变量（例如 ISSUE_API_COOKIE / ISSUE_API_APPKEY / ISSUE_API_HWID / APP_CJK_FONT）。
env_file = ROOT / "env.json"
if env_file.is_file():
    extra_env = json.loads(env_file.read_text(encoding="utf-8"))
    if isinstance(extra_env, dict):
        for k, v in extra_env.items():
            if isinstance(k, str) and v is not None and k not in ("PYTHONPATH", "APP_SECRET_KEY"):
                os.environ[k] = str(v)

os.environ["PYTHONUTF8"] = "1"
sys.path[:0] = [str(APP / "packages"), str(BACKEND)]
os.environ["PYTHONPATH"] = str(APP / "packages")  # 问题单采集脚本子进程也使用本实例依赖。
settings = json.loads((ROOT / "instance.json").read_text(encoding="utf-8"))
os.environ["APP_SECRET_KEY"] = (ROOT / "secret").read_text(encoding="ascii").strip()


class _RotatingLog:
    """Windows 服务日志按大小自动轮转，避免长期持有单一文件导致磁盘涨满。"""
    encoding = "utf-8"

    def __init__(self, path: Path, max_bytes: int = 20 * 1024 * 1024, backups: int = 3):
        self._path = path
        self._max_bytes = max_bytes
        self._backups = backups
        self._lock = threading.Lock()
        self._stream = None
        self._open()

    def _open(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = self._path.open("a", encoding="utf-8", buffering=1)

    def _rotate_if_needed(self) -> None:
        try:
            if self._stream.tell() < self._max_bytes:
                return
        except OSError:
            return
        self._stream.close()
        for idx in range(self._backups, 0, -1):
            src = self._path if idx == 1 else self._path.with_name(f"{self._path.name}.{idx - 1}")
            dst = self._path.with_name(f"{self._path.name}.{idx}")
            if src.exists():
                try:
                    src.replace(dst)
                except OSError:
                    pass
        self._open()

    def write(self, data: str) -> int:
        if not data:
            return 0
        with self._lock:
            self._rotate_if_needed()
            written = self._stream.write(data)
            if "\n" in data:
                self._stream.flush()
            return written

    def flush(self) -> None:
        with self._lock:
            if self._stream and not self._stream.closed:
                self._stream.flush()

    def isatty(self) -> bool:
        return False


if os.name == "nt":
    import faulthandler
    logs_dir = ROOT / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    crash_path = logs_dir / "crash.log"
    if crash_path.exists() and crash_path.stat().st_size > 5 * 1024 * 1024:
        try:
            crash_path.replace(logs_dir / "crash.log.1")
        except OSError:
            pass
    _crash_file = crash_path.open("a", encoding="utf-8", buffering=1)
    faulthandler.enable(_crash_file)
    sys.stdout = sys.stderr = _RotatingLog(logs_dir / "service.log")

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
        try:
            import scheduler
            if getattr(scheduler, "_scheduler", None) is not None:
                scheduler._scheduler.shutdown(wait=False)
        except Exception:
            pass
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
