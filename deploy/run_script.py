"""Run maintenance scripts or alembic inside an installed instance context."""
import json
import os
from pathlib import Path
import runpy
import sys

APP = Path(__file__).resolve().parent
ROOT = APP.parent
BACKEND = APP / "backend"


def _drop_root_to_instance_user() -> None:
    if os.name == "nt" or os.geteuid() != 0:
        return
    import pwd
    user_name = f"aipm-{ROOT.name}"
    try:
        pw = pwd.getpwnam(user_name)
    except KeyError:
        return
    # 降权到实例专用账户，防止以 root 写 SQLite 生成 root 属主的 -wal/-shm 导致线上服务只读报错。
    os.initgroups(pw.pw_name, pw.pw_gid)
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(
            "用法：\n"
            f"  {sys.executable} -I {Path(__file__)} reset_password.py admin 新密码\n"
            f"  {sys.executable} -I {Path(__file__)} fetch_issues_api.py YLS3000 --peek\n"
            f"  {sys.executable} -I {Path(__file__)} alembic current"
        )
    _drop_root_to_instance_user()
    os.chdir(BACKEND)
    env_file = ROOT / "env.json"
    if env_file.is_file():
        extra_env = json.loads(env_file.read_text(encoding="utf-8"))
        if isinstance(extra_env, dict):
            for k, v in extra_env.items():
                if isinstance(k, str) and v is not None and k not in ("PYTHONPATH", "APP_SECRET_KEY"):
                    os.environ[k] = str(v)
    os.environ["PYTHONUTF8"] = "1"
    sys.path[:0] = [str(APP / "packages"), str(BACKEND)]
    os.environ["PYTHONPATH"] = str(APP / "packages")

    target = sys.argv[1]
    args = sys.argv[2:]
    if target == "alembic":
        from alembic.config import main as alembic_main
        alembic_main(argv=args)
        return

    candidate = Path(target)
    if not candidate.is_file():
        candidate = BACKEND / "scripts" / target
    if not candidate.is_file():
        sys.exit(f"未找到维护脚本：{target}")
    resolved = candidate.resolve()
    if BACKEND.resolve() not in resolved.parents:
        sys.exit("仅允许运行实例 backend 目录内的脚本。")

    sys.argv = [str(resolved), *args]
    runpy.run_path(str(resolved), run_name="__main__")


if __name__ == "__main__":
    main()
