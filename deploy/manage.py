"""Install or upgrade a named instance. Run through the OS launchers."""
import ctypes
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.request
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
BASE = Path(os.environ["ProgramData"]) / "ProjectManagerInstances" if WINDOWS else Path("/opt/project-manager-instances")
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CODE_DIRS = ("alembic", "routers", "scripts")
CODE_FILES = ("requirements.txt", "config.example.json", "alembic.ini")


def run(*args, **kw):
    subprocess.run(list(map(str, args)), check=True, **kw)


def ps(command, **variables):
    run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "$ErrorActionPreference='Stop'; " + command, env={**os.environ, **variables})


def answer(label, default=""):
    value = input(f"{label}" + (f" [{default}]" if default else "") + "：").strip()
    return value or default


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def port_free(port):
    with socket.socket() as sock:
        if not WINDOWS:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("0.0.0.0", port))


def healthy(cfg):
    try:
        with HTTP.open(f"http://127.0.0.1:{cfg['port']}/api/health", timeout=2) as resp:
            return json.load(resp).get("status") == "ok"
    except (ValueError, OSError):
        return False


def wait_ready(cfg):
    for _ in range(60):
        if healthy(cfg):
            with HTTP.open(f"http://127.0.0.1:{cfg['port']}/", timeout=3) as resp:
                if b'id="app"' in resp.read(32768):
                    return
        time.sleep(1)
    raise RuntimeError("服务未就绪，请检查运行日志")


def stage(path, source_url):
    ca = os.environ.get("PM_CA_BUNDLE")
    if ca:
        ca = str(Path(ca).resolve(strict=True))
    backend = path / "backend"
    backend.mkdir(parents=True)
    src = SOURCE / "backend"
    for file in [*src.glob("*.py"), *(src / n for n in CODE_FILES)]:
        shutil.copyfile(file, backend / file.name)
    for name in CODE_DIRS:
        shutil.copytree(src / name, backend / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    dist = SOURCE / "frontend/dist"
    if not (dist / "index.html").is_file():
        npm = shutil.which("npm.cmd" if WINDOWS else "npm")
        if not npm:
            raise ValueError("源码包需要 Node.js 18+ 和 npm。请从内网安装，或使用已包含 dist 的部署包。")
        registry = answer("内网 npm registry 地址", os.environ.get("PM_NPM_REGISTRY", ""))
        if not registry.startswith(("http://", "https://")):
            raise ValueError("请输入内网 npm registry 地址")
        build = path / "build"
        shutil.copytree(SOURCE / "frontend", build, ignore=shutil.ignore_patterns(
            "node_modules", "dist", "test-results", "playwright-report", ".env*", ".npmrc"))
        # 通过环境传入 registry，Windows 不把输入拼进 cmd 命令行。
        env = {**os.environ, "npm_config_registry": registry, "npm_config_replace_registry_host": "always",
               "npm_config_audit": "false", "npm_config_fund": "false"}
        if ca:
            env["NODE_EXTRA_CA_CERTS"] = ca
        run(npm, "ci", "--omit=dev", cwd=build, env=env)
        run(npm, "run", "build", cwd=build, env=env)
        dist = build / "dist"
    shutil.copytree(dist, path / "dist")
    if (path / "build").exists():
        shutil.rmtree(path / "build")
    shutil.copyfile(SOURCE / "deploy/serve.py", path / "serve.py")
    # 只复制程序清单中的文件。现场数据在升级切换时从停服后的实例单独复制。
    files = sorted(p.relative_to(backend).as_posix() for p in backend.rglob("*") if p.is_file())
    write_json(path / "code.json", files)
    if Path(source_url).is_dir():
        options = ["--no-index", "--find-links", str(Path(source_url).resolve())]
    elif source_url.startswith(("https://", "http://")):
        options = ["--index-url", source_url]
        if ca:
            options.extend(["--cert", ca])
    else:
        raise ValueError("请填写内网 PyPI simple 地址，或已有 wheelhouse 目录。")
    run(sys.executable, "-m", "pip", "--isolated", "--disable-pip-version-check", "install",
        *options, "--target", path / "packages", "-r", backend / "requirements.txt",
        env={**os.environ, "REQUESTS_CA_BUNDLE": ca} if ca else None)


def copy_state(old, new):
    owned = set(json.loads((old / "code.json").read_text(encoding="utf-8")))
    backend = old / "backend"
    for directory, dirs, files in os.walk(backend):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for entry in [*dirs, *files]:
            item = Path(directory) / entry
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise RuntimeError(f"实例数据含外部链接，请先改为普通文件或目录：{item}")
        for name in files:
            src = Path(directory) / name
            rel = src.relative_to(backend)
            if rel.as_posix() not in owned and not name.endswith(".pyc"):
                dest = new / "backend" / rel
                if dest.exists():
                    raise RuntimeError(f"新版程序文件与现有数据重名：{rel}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)


def import_snapshot(source, backend):
    # 由操作者提供已停服备份；附件与数据库需属于同一批次。
    if not (source / "app.db").is_file():
        raise ValueError("备份目录缺少 app.db")
    cfg = json.loads((source / "config.json").read_text(encoding="utf-8"))
    cfg["issue_snapshot_enabled"] = False
    write_json(backend / "config.json", cfg)
    with sqlite3.connect((source / "app.db").as_uri() + "?mode=ro", uri=True) as old:
        with sqlite3.connect(backend / "app.db") as new:
            old.backup(new)
    for name in ("uploads", "data"):
        if (source / name).is_dir():
            shutil.copytree(source / name, backend / name)


def service(name, action):
    if WINDOWS:
        cmd = {"start": "Start-ScheduledTask", "stop": "Stop-ScheduledTask",
               "remove": "Unregister-ScheduledTask -Confirm:$false"}[action]
        ps(cmd + " -TaskName $env:PM_TASK", PM_TASK=name)
    elif action == "remove":
        run("systemctl", "disable", name)
        Path(f"/etc/systemd/system/{name}.service").unlink()
        run("systemctl", "daemon-reload")
    else:
        run("systemctl", action, name)


def register(root, name):
    if WINDOWS:
        ps("""
$a=New-ScheduledTaskAction -Execute $env:PM_PY -Argument ('-I "'+$env:PM_ENTRY+'"')
$t=New-ScheduledTaskTrigger -AtStartup
$p=New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount
$s=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $env:PM_TASK -Action $a -Trigger $t -Principal $p -Settings $s | Out-Null
""", PM_PY=sys.executable, PM_TASK=name, PM_ENTRY=str(root / "app/serve.py"))
    else:
        unit = Path(f"/etc/systemd/system/{name}.service")
        with unit.open("x") as f:
            f.write(f"""[Unit]
Description=Project Manager {name}
After=network.target
[Service]
User={name}
ExecStart="{sys.executable}" -I "{root}/app/serve.py"
Environment=PYTHONUTF8=1
Environment=TZ=Asia/Shanghai
Restart=on-failure
RestartSec=5
UMask=0077
[Install]
WantedBy=multi-user.target
""")
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", name)


def permissions(root, name, path):
    if WINDOWS:
        run("icacls", path, "/grant", "*S-1-5-19:(OI)(CI)RX", "/T", "/Q", stdout=subprocess.DEVNULL)
        for folder in (path / "backend", root / "logs"):
            run("icacls", folder, "/grant", "*S-1-5-19:(OI)(CI)M", "/T", "/Q", stdout=subprocess.DEVNULL)
    else:
        run("chgrp", "-R", name, path, root / "logs", root / "secret", root / "instance.json")
        run("chmod", "-R", "g+rX,o-rwx", path)
        run("chown", "-R", name, path / "backend", root / "logs")
        run("chmod", "640", root / "secret", root / "instance.json")


def configure(root, name):
    port = int(answer("访问端口", "8081"))
    if not 1024 <= port <= 65535:
        raise ValueError("请输入 1024 到 65535 的端口")
    port_free(port)
    host = answer("监听地址（内网直连用 0.0.0.0，接已有代理用 127.0.0.1）", "0.0.0.0")
    if host not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("监听地址无效")
    legacy = answer("迁入旧系统时填写已停服备份的 backend 目录，全新部署直接回车")
    if legacy:
        return {"host": host, "port": port}, "", "", Path(legacy).resolve()
    title = answer("项目显示名称", name)
    password = getpass.getpass("新实例 admin 密码（至少 8 位）：")
    if len(password) < 8 or len(password.encode()) > 72 or password != getpass.getpass("再次输入密码："):
        raise ValueError("密码长度无效或两次不一致（最多 72 个 UTF-8 字节）")
    return {"host": host, "port": port}, title, password, None


def stop_and_wait(name, cfg):
    service(name, "stop")
    for _ in range(30):
        try:
            port_free(cfg["port"])
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError("原服务端口尚未释放，请检查服务状态")


def deploy(mode):
    if mode not in ("install", "upgrade"):
        raise ValueError("请选择 install 或 upgrade")
    if not (ctypes.windll.shell32.IsUserAnAdmin() if WINDOWS else os.geteuid() == 0):
        raise ValueError("请使用管理员终端或 sudo")
    identifier = answer("实例标识（同机多实例使用不同标识）", "project-b")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,20}", identifier):
        raise ValueError("标识须为小写字母开头，最多 21 个小写字母、数字或短横线")
    name = "aipm-" + identifier
    root = BASE / identifier
    new = mode == "install"
    if new and root.exists():
        raise ValueError(f"实例目录已存在：{root}。升级请使用 upgrade 入口。")
    if not new and not (root / "app/code.json").is_file():
        raise ValueError("此标识下没有本脚本管理的实例。传统部署请按原升级指南操作。")
    if new:
        cfg, title, password, legacy = configure(root, identifier)
        cfg["python"] = sys.executable
    else:
        cfg = json.loads((root / "instance.json").read_text(encoding="utf-8"))
        if Path(cfg["python"]).resolve() != Path(sys.executable).resolve():
            raise ValueError(f"请使用此实例原有的 Python 解释器执行升级：{cfg['python']}")
    source_url = answer("内网 PyPI simple 地址或本机 wheelhouse 路径", os.environ.get("PM_PYPI_INDEX", ""))
    if not source_url:
        raise ValueError("依赖源不能为空")
    # 准备失败时可以直接重试，不触碰现有实例。
    BASE.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        run("icacls", BASE, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F", "*S-1-5-19:RX")
    else:
        BASE.chmod(0o711)
    run_id = uuid4().hex
    work = BASE / (".prepare-" + run_id)
    live = root / "app"
    saved = root / ("backup-" + run_id)
    lock = BASE / ("." + identifier + ".lock")
    lock.mkdir()
    try:
        if new and root.exists():
            raise ValueError("另一个安装已完成")
        work.mkdir(mode=0o700)
        if WINDOWS:
            run("icacls", work, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
                "*S-1-5-18:(OI)(CI)F")
        stage(work, source_url)
        if new:
            if legacy:
                import_snapshot(legacy, work / "backend")
            else:
                config = json.loads((work / "backend/config.example.json").read_text(encoding="utf-8"))
                config.update(project_name=title, issue_snapshot_enabled=False)
                write_json(work / "backend/config.json", config)
                (work / "backend/.initial-password").write_text(password, encoding="utf-8")
            root.mkdir()
            if WINDOWS:
                run("icacls", root, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
                    "*S-1-5-18:(OI)(CI)F", "*S-1-5-19:(OI)(CI)RX")
            else:
                run("useradd", "--system", "--user-group", "--no-create-home", "--shell", "/sbin/nologin", name)
                run("chgrp", name, root)
                run("chmod", "750", root)
            (root / "logs").mkdir()
            write_json(root / "instance.json", cfg)
            (root / "secret").write_text(secrets.token_hex(32), encoding="ascii")
        else:
            stop_and_wait(name, cfg)
        registered = False
        activated = False
        try:
            if not new:
                copy_state(live, work)
                live.rename(saved)
            work.rename(live)
            activated = True
            permissions(root, name, live)
            if new:
                register(root, name)
                registered = True
            service(name, "start")
            wait_ready(cfg)
        except BaseException:
            if activated and (not new or registered):
                stop_and_wait(name, cfg)
            if saved.exists():
                if live.exists():
                    live.rename(root / ("failed-" + run_id))
                saved.rename(live)
            if not new:
                service(name, "start")
                wait_ready(cfg)
                print("已恢复并验证升级前的服务。")
            raise
        addr = "127.0.0.1" if cfg["host"] == "127.0.0.1" else "服务器地址"
        print(f"部署完成。访问 http://{addr}:{cfg['port']}/")
        print(f"实例目录 {root}，系统服务或计划任务 {name}。")
        if not new:
            print(f"升级前完整副本：{saved}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        lock.rmdir()


if __name__ == "__main__":
    try:
        deploy(sys.argv[1])
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"部署失败：{exc}")
