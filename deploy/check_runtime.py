"""Read-only checks for the interpreter that will run the instance."""
import os
from pathlib import Path
import stat
import sys


def _check_service_access() -> None:
    exe = Path(sys.executable).absolute()
    resolved = exe.resolve()
    if os.name == "nt":
        norm = str(resolved).lower().replace("/", "\\")
        if "\\windowsapps\\" in norm:
            sys.exit(f"{exe} 是 Microsoft Store 应用别名，服务账户无法运行，请使用为所有用户安装的官方 Python。")
        users_root = (os.environ.get("SystemDrive", "C:") + "\\users\\").lower()
        if norm.startswith(users_root):
            sys.exit(f"{exe} 位于个人用户目录下，LocalService 服务账户无权访问，请使用为所有用户安装的 Python。")
    elif os.environ.get("PM_SKIP_PERM_CHECK") != "1":
        # Linux 实例以独立系统账户 aipm-<id> 运行，要求解释器可执行、各级父目录可遍历且标准库可读。
        for target in (exe, resolved):
            if not (target.stat().st_mode & stat.S_IXOTH):
                sys.exit(f"{target} 缺少其他用户执行权限（需 o+x），系统服务账户无法启动。")
            for parent in target.parents:
                if not (parent.stat().st_mode & stat.S_IXOTH):
                    sys.exit(f"目录 {parent} 缺少其他用户遍历权限（需 o+x），系统服务账户无法访问 Python。")
        stdlib = Path(sys.base_prefix) / "lib"
        if stdlib.is_dir() and (stdlib.stat().st_mode & (stat.S_IROTH | stat.S_IXOTH)) != (stat.S_IROTH | stat.S_IXOTH):
            sys.exit(f"标准库目录 {stdlib} 缺少其他用户读取权限（需 o+rx），系统服务账户无法加载标准库。")


def main():
    if not (3, 11) <= sys.version_info[:2] <= (3, 12):
        sys.exit("需要 Python 3.11 或 3.12。")
    try:
        import pip
        import sqlite3
        import ssl
        with sqlite3.connect(":memory:") as db:
            version = db.execute("select sqlite_version()").fetchone()[0]
    except (ImportError, OSError) as exc:
        sys.exit(f"{sys.executable} 无法加载运行依赖：{exc}。"
                 "自编译 Python 缺 _sqlite3 或 _ssl 时，先安装 sqlite-devel、openssl-devel，再重编该解释器。")
    _check_service_access()
    print(f"Python {sys.version.split()[0]} ({sys.executable}), SQLite {version}, "
          f"{ssl.OPENSSL_VERSION}, pip {pip.__version__}")


if __name__ == "__main__":
    main()
