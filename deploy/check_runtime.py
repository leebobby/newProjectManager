"""Read-only checks for the interpreter that will run the instance."""
import sys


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
    print(f"Python {sys.version.split()[0]} ({sys.executable}), SQLite {version}, "
          f"{ssl.OPENSSL_VERSION}, pip {pip.__version__}")


if __name__ == "__main__":
    main()
