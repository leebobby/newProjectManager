"""Install, upgrade, or uninstall a named instance. Run through the OS launchers."""
import contextlib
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
import urllib.parse
import urllib.request
from uuid import uuid4

SOURCE = Path(__file__).resolve().parents[1]
WINDOWS = os.name == "nt"
BASE = Path(os.environ["ProgramData"]) / "ProjectManagerInstances" if WINDOWS else Path("/opt/project-manager-instances")
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CODE_DIRS = ("alembic", "routers", "scripts")
CODE_FILES = ("requirements.txt", "config.example.json", "alembic.ini")
TEST_ONLY_PACKAGES = {"pytest", "httpx"}


def run(*args, **kw):
    subprocess.run(list(map(str, args)), check=True, **kw)


class Progress:
    """部署过程打印：[步骤 n/N] xxx start / success / failed（附耗时）。"""

    def __init__(self):
        self.total = 0
        self.index = 0

    def reset(self, total):
        self.total, self.index = total, 0

    @contextlib.contextmanager
    def step(self, title):
        self.index += 1
        tag = f"[步骤 {self.index}/{self.total}]" if self.total else f"[步骤 {self.index}]"
        print(f"\n{tag} {title} start", flush=True)
        began = time.monotonic()
        try:
            yield
        except BaseException:
            print(f"{tag} {title} failed（{time.monotonic() - began:.1f}s）", flush=True)
            raise
        print(f"{tag} {title} run success（{time.monotonic() - began:.1f}s）", flush=True)


progress = Progress()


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


def service_running(name):
    if WINDOWS:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             "$t = Get-ScheduledTask -TaskName $env:PM_TASK -ErrorAction SilentlyContinue; "
             "if ($t -and $t.State -eq 'Running') { exit 0 } else { exit 1 }"],
            env={**os.environ, "PM_TASK": name},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return res.returncode == 0
    return subprocess.run(
        ["systemctl", "is-active", "--quiet", name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode == 0


def healthy(cfg):
    try:
        with HTTP.open(f"http://127.0.0.1:{cfg['port']}/api/health", timeout=2) as resp:
            return json.load(resp).get("status") == "ok"
    except (ValueError, OSError):
        return False


def wait_ready(name, cfg, timeout_sec=120):
    for _ in range(timeout_sec):
        if service_running(name) and healthy(cfg):
            try:
                with HTTP.open(f"http://127.0.0.1:{cfg['port']}/", timeout=3) as resp:
                    if b'id="app"' in resp.read(32768) and service_running(name):
                        return
            except (ValueError, OSError):
                pass
        time.sleep(1)
    raise RuntimeError("服务未就绪，请检查运行日志")


def runtime_requirements(req_path):
    """生成生产运行期依赖列表：剔除仅测试用的包，并将 uvicorn[standard] 收窄为纯 Python uvicorn。"""
    lines = []
    for raw in req_path.read_text(encoding="utf-8").splitlines():
        spec = raw.split("#", 1)[0].strip()
        if not spec:
            continue
        pkg_name = re.split(r"[<>=!~\[\s]", spec, maxsplit=1)[0].lower()
        if pkg_name in TEST_ONLY_PACKAGES:
            continue
        if spec.lower().startswith("uvicorn[standard]"):
            spec = "uvicorn" + spec[len("uvicorn[standard]"):]
        lines.append(spec)
    return lines


def rewrite_npm_lock_registry(lock_path, registry):
    """去掉 lockfile 中的 resolved 地址，让 npm 从配置的 registry 元数据里取真实 tarball 地址。

    不同内网镜像的 tarball 路径规则不一（例如带 /npm/npm/ 前缀），直接替换主机名
    容易拼出 404 地址。integrity 保留，下载内容仍会被校验。
    """
    if not lock_path.is_file():
        return
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    for meta in data.get("packages", {}).values():
        if isinstance(meta, dict) and str(meta.get("resolved", "")).startswith("https://registry.npmjs.org/"):
            meta.pop("resolved")
    lock_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_pip_command(source_url, ca=None):
    if Path(source_url).is_dir():
        options = ["--no-index", "--find-links", str(Path(source_url).resolve())]
    elif source_url.startswith(("https://", "http://")):
        parsed = urllib.parse.urlsplit(source_url)
        if not parsed.hostname:
            raise ValueError("依赖源 URL 无效。")
        options = ["--index-url", source_url]
        if parsed.scheme == "http":
            options.extend(["--trusted-host", parsed.hostname])
        if ca:
            options.extend(["--cert", ca])
    else:
        raise ValueError("请填写内网 PyPI simple 地址，或已有 wheelhouse 目录。")

    # 清理与 --target 冲突的环境变量，同时保留全局 pip.conf / pip.ini 中的私有 CA 与 trusted-host 配置。
    env = dict(os.environ)
    for conflict_key in ("PIP_USER", "PIP_REQUIRE_VIRTUALENV", "PIP_TARGET", "PIP_PREFIX"):
        env.pop(conflict_key, None)
    env["PIP_NO_INPUT"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    if ca:
        env["PIP_CERT"] = ca
        env["REQUESTS_CA_BUNDLE"] = ca
        env["SSL_CERT_FILE"] = ca
    return options, env


def stage(path, source_url):
    ca = os.environ.get("PM_CA_BUNDLE")
    if ca:
        ca = str(Path(ca).resolve(strict=True))
    backend = path / "backend"
    with progress.step("复制后端程序文件"):
        backend.mkdir(parents=True)
        src = SOURCE / "backend"
        for file in [*src.glob("*.py"), *(src / n for n in CODE_FILES)]:
            shutil.copyfile(file, backend / file.name)
        for name in CODE_DIRS:
            shutil.copytree(src / name, backend / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    dist = SOURCE / "frontend/dist"
    prebuilt = (dist / "index.html").is_file()
    with progress.step("准备前端页面（使用包内已构建的 dist）" if prebuilt else "构建前端页面（npm 安装依赖并打包）"):
        if not prebuilt:
            npm = shutil.which("npm.cmd" if WINDOWS else "npm")
            if not npm:
                raise ValueError("源码包需要 Node.js 18+ 和 npm。请从内网安装，或使用已包含 dist 的部署包。")
            registry = answer("内网 npm registry 地址", os.environ.get("PM_NPM_REGISTRY", ""))
            if not registry.startswith(("http://", "https://")):
                raise ValueError("请输入内网 npm registry 地址")
            build = path / "build"
            shutil.copytree(SOURCE / "frontend", build, ignore=shutil.ignore_patterns(
                "node_modules", "dist", "test-results", "playwright-report", ".env*", ".npmrc"))
            # 去掉 lockfile 中的 resolved，让 npm 按 registry 元数据下载。
            # 不要设置 replace-registry-host=always：它会用完整 registry 地址（含 /npm/ 路径）
            # 替换 tarball 地址的主机部分，拼出 .../npm/npm/xxx.tgz 导致 404。
            rewrite_npm_lock_registry(build / "package-lock.json", registry)
            env = {k: v for k, v in os.environ.items() if k.lower() != "npm_config_replace_registry_host"}
            env.update({"npm_config_registry": registry, "npm_config_replace_registry_host": "never",
                        "npm_config_audit": "false", "npm_config_fund": "false"})
            if ca:
                env["NODE_EXTRA_CA_CERTS"] = ca
            print("  - npm ci --omit=dev", flush=True)
            try:
                run(npm, "ci", "--omit=dev", cwd=build, env=env)
            except subprocess.CalledProcessError:
                # package.json 与 package-lock.json 不同步时 npm ci 直接拒绝（EUSAGE）。
                # 构建目录是临时副本，退回 npm install：仍优先沿用 lockfile 中的版本，只补齐缺失项。
                print("  - npm ci 失败（可能是 package-lock.json 与 package.json 不同步），改用 npm install 重试……", flush=True)
                run(npm, "install", "--omit=dev", "--no-save", cwd=build, env=env)
            print("  - npm run build", flush=True)
            run(npm, "run", "build", cwd=build, env=env)
            dist = build / "dist"
        shutil.copytree(dist, path / "dist")
        if (path / "build").exists():
            shutil.rmtree(path / "build")
        shutil.copyfile(SOURCE / "deploy/serve.py", path / "serve.py")
        if (SOURCE / "deploy/run_script.py").is_file():
            shutil.copyfile(SOURCE / "deploy/run_script.py", path / "run_script.py")
        # 只复制程序清单中的文件。现场数据在升级切换时从停服后的实例单独复制。
        files = sorted(p.relative_to(backend).as_posix() for p in backend.rglob("*") if p.is_file())
        write_json(path / "code.json", files)

    with progress.step("安装 Python 运行依赖（pip）"):
        options, pip_env = build_pip_command(source_url, ca)
        req_runtime = path / ".runtime-requirements.txt"
        req_runtime.write_text("\n".join(runtime_requirements(backend / "requirements.txt")) + "\n", encoding="utf-8")
        try:
            run(sys.executable, "-m", "pip", "install", "--no-input", "--disable-pip-version-check",
                *options, "--target", path / "packages", "-r", req_runtime, env=pip_env)
        finally:
            req_runtime.unlink(missing_ok=True)


def check_no_links(folder):
    if not folder.exists():
        return
    info_root = folder.lstat()
    if stat.S_ISLNK(info_root.st_mode) or getattr(info_root, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise RuntimeError(f"实例数据含外部链接，请先改为普通文件或目录：{folder}")
    for directory, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for entry in [*dirs, *files]:
            item = Path(directory) / entry
            info = item.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise RuntimeError(f"实例数据含外部链接，请先改为普通文件或目录：{item}")


def copy_state(old, new):
    owned = set(json.loads((old / "code.json").read_text(encoding="utf-8")))
    backend = old / "backend"
    check_no_links(backend)
    for directory, dirs, files in os.walk(backend):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in files:
            src = Path(directory) / name
            rel = src.relative_to(backend)
            if rel.as_posix() not in owned and not name.endswith(".pyc"):
                dest = new / "backend" / rel
                if dest.exists():
                    raise RuntimeError(f"新版程序文件与现有数据重名：{rel}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)


def _open_readonly_sqlite(db_path):
    try:
        return sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    except (ValueError, sqlite3.OperationalError):
        return sqlite3.connect(db_path)


def import_snapshot(source, backend):
    # 由操作者提供已停服备份；附件与数据库需属于同一批次。
    if not source.is_dir():
        raise ValueError(f"备份目录不存在：{source}")
    if not (source / "app.db").is_file():
        raise ValueError("备份目录缺少 app.db")
    # 兼容未在页面保存过 config.json（一直沿用 config.example.json）的旧实例。
    cfg_src = source / "config.json"
    if not cfg_src.is_file():
        cfg_src = backend / "config.example.json"
    cfg = json.loads(cfg_src.read_text(encoding="utf-8"))
    cfg["issue_snapshot_enabled"] = False
    write_json(backend / "config.json", cfg)
    with _open_readonly_sqlite(source / "app.db") as old:
        with sqlite3.connect(backend / "app.db") as new:
            old.backup(new)
    for name in ("uploads", "data"):
        sub = source / name
        if sub.exists():
            check_no_links(sub)
            if sub.is_dir():
                shutil.copytree(sub, backend / name)


def service(name, action):
    if WINDOWS:
        cmd = {"start": "Start-ScheduledTask", "stop": "Stop-ScheduledTask",
               "remove": "Unregister-ScheduledTask -Confirm:$false"}[action]
        ps(cmd + " -TaskName $env:PM_TASK", PM_TASK=name)
    elif action == "remove":
        subprocess.run(["systemctl", "disable", name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        Path(f"/etc/systemd/system/{name}.service").unlink(missing_ok=True)
        run("systemctl", "daemon-reload")
    else:
        run("systemctl", action, name)


def ensure_system_user(name):
    import grp
    import pwd
    try:
        pwd.getpwnam(name)
        return False
    except KeyError:
        pass
    try:
        grp.getgrnam(name)
        group_args = ["-g", name]
    except KeyError:
        group_args = ["--user-group"]
    run("useradd", "--system", *group_args, "--no-create-home", "--shell", "/sbin/nologin", name)
    return True


def register(root, name):
    if WINDOWS:
        ps("""
$a=New-ScheduledTaskAction -Execute $env:PM_PY -Argument ('-I "'+$env:PM_ENTRY+'"')
$t=New-ScheduledTaskTrigger -AtStartup
$p=New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount
$s=New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $env:PM_TASK -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null
""", PM_PY=sys.executable, PM_TASK=name, PM_ENTRY=str(root / "app/serve.py"))
    else:
        unit = Path(f"/etc/systemd/system/{name}.service")
        unit.write_text(f"""[Unit]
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
""", encoding="utf-8")
        unit.chmod(0o644)
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", name)


def permissions(root, name, path):
    if WINDOWS:
        run("icacls", path, "/grant", "*S-1-5-19:(OI)(CI)RX", "/T", "/Q", stdout=subprocess.DEVNULL)
        for folder in (path / "backend", root / "logs"):
            run("icacls", folder, "/grant", "*S-1-5-19:(OI)(CI)M", "/T", "/Q", stdout=subprocess.DEVNULL)
    else:
        meta_files = [p for p in (root / "secret", root / "instance.json", root / "env.json") if p.exists()]
        run("chgrp", "-R", name, path, root / "logs", *meta_files)
        run("chmod", "-R", "g+rX,o-rwx", path)
        run("chown", "-R", name, path / "backend", root / "logs")
        run("chmod", "640", *meta_files)


def configure(identifier):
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
    title = answer("项目显示名称", identifier)
    password = getpass.getpass("新实例 admin 密码（至少 8 位）：")
    if len(password) < 8 or len(password.encode()) > 72 or password != getpass.getpass("再次输入密码："):
        raise ValueError("密码长度无效或两次不一致（最多 72 个 UTF-8 字节）")
    return {"host": host, "port": port}, title, password, None


def stop_and_wait(name, cfg):
    service(name, "stop")
    for _ in range(30):
        if not service_running(name):
            try:
                port_free(cfg["port"])
                return
            except OSError:
                pass
        time.sleep(1)
    raise RuntimeError("原服务进程或端口尚未释放，请检查服务状态")


def ask_backup_dir(identifier):
    """询问升级前数据备份的父目录，返回本次备份的具体目录（父目录/标识-时间戳）。"""
    default = os.environ.get("PM_BACKUP_DIR", str(BASE / "backups"))
    parent = Path(answer("升级前数据备份目录（会在其下新建 标识-时间戳 子目录）", default)).expanduser().resolve()
    inst = (BASE / identifier).resolve()
    if parent == inst or inst in parent.parents:
        raise ValueError(f"备份目录不能放在实例目录 {inst} 内部，升级失败清理时可能被一并处理")
    target = parent / f"{identifier}-{time.strftime('%Y%m%d-%H%M%S')}"
    if target.exists():
        raise ValueError(f"备份目录已存在：{target}")
    return target


def backup_instance(root, live, target):
    """停服后完整备份现场数据：backend 目录（数据库、附件、配置）+ 实例元数据，并校验。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.mkdir(mode=0o700)
    backend = live / "backend"
    check_no_links(backend)
    shutil.copytree(backend, target / "backend", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("instance.json", "env.json", "secret", "app/code.json"):
        if (root / name).is_file():
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / name, dest)
    count = sum(1 for p in backend.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    copied = sum(1 for p in (target / "backend").rglob("*") if p.is_file())
    if copied != count:
        raise RuntimeError(f"备份文件数不一致：源 {count}，备份 {copied}")
    db = target / "backend/app.db"
    if db.is_file():
        with sqlite3.connect(db) as conn:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"备份数据库完整性校验失败：{result}")
    write_json(target / "backup.json", {"instance": str(root), "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                                        "files": copied})
    print(f"  - 已备份 {copied} 个文件到 {target}", flush=True)


def rename_dir(src, dst):
    for attempt in range(10):
        try:
            src.rename(dst)
            return
        except PermissionError:
            if not WINDOWS or attempt == 9:
                raise
            time.sleep(0.5)


def warn_selinux_proxy_if_needed(cfg):
    if WINDOWS or cfg.get("host") != "127.0.0.1":
        return
    try:
        enforce = Path("/sys/fs/selinux/enforce")
        boolean = Path("/sys/fs/selinux/booleans/httpd_can_network_connect")
        if enforce.is_file() and enforce.read_text().strip() == "1" and boolean.is_file():
            if boolean.read_text().strip().startswith("0"):
                print("提示：检测到 SELinux 处于 Enforcing 且 httpd_can_network_connect=0。"
                      "若由本机 Nginx 反向代理此实例，请执行：sudo setsebool -P httpd_can_network_connect 1")
    except OSError:
        pass


def uninstall_instance(root, name, cfg):
    if not root.exists():
        raise ValueError(f"实例目录不存在：{root}")
    try:
        stop_and_wait(name, cfg)
    except Exception:
        pass
    try:
        service(name, "remove")
    except Exception:
        pass
    print(f"已停止并注销服务 {name}。实例数据仍保留在 {root}，确认备份后可手动删除。")


def deploy(mode):
    if mode not in ("install", "upgrade", "uninstall"):
        raise ValueError("请选择 install、upgrade 或 uninstall")
    if not (ctypes.windll.shell32.IsUserAnAdmin() if WINDOWS else os.geteuid() == 0):
        raise ValueError("请使用管理员终端或 sudo")
    preset_id = os.environ.get("_PM_TARGET_ID", "")
    identifier = preset_id or answer("实例标识（同机多实例使用不同标识）", "project-b")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,20}", identifier):
        raise ValueError("标识须为小写字母开头，最多 21 个小写字母、数字或短横线")
    name = "aipm-" + identifier
    root = BASE / identifier
    new = mode == "install"
    if new and root.exists():
        raise ValueError(f"实例目录已存在：{root}。升级请使用 upgrade 入口。")
    if not new and not (root / "app/code.json").is_file():
        raise ValueError("此标识下没有本脚本管理的实例。传统部署请按原升级指南操作。")

    if mode == "uninstall":
        cfg = json.loads((root / "instance.json").read_text(encoding="utf-8"))
        uninstall_instance(root, name, cfg)
        return

    if new:
        cfg, title, password, legacy = configure(identifier)
        cfg["python"] = sys.executable
    else:
        cfg = json.loads((root / "instance.json").read_text(encoding="utf-8"))
        recorded_py = Path(cfg["python"])
        if recorded_py.resolve() != Path(sys.executable).resolve():
            if os.environ.get("PM_PYTHON"):
                raise ValueError(f"PM_PYTHON ({sys.executable}) 与此实例原有的 Python 解释器不一致：{cfg['python']}")
            if not recorded_py.is_file() or os.environ.get("_PM_REEXEC") == "1":
                raise ValueError(f"未找到此实例原有的 Python 解释器：{cfg['python']}")
            print(f"自动切换至此实例原有的 Python 解释器：{recorded_py}")
            run(recorded_py, Path(__file__).with_name("check_runtime.py"))
            reexec_env = {**os.environ, "_PM_REEXEC": "1", "_PM_TARGET_ID": identifier}
            sys.exit(subprocess.call([str(recorded_py), str(Path(__file__).resolve()), mode], env=reexec_env))

    source_url = answer("内网 PyPI simple 地址或本机 wheelhouse 路径", os.environ.get("PM_PYPI_INDEX", ""))
    if not source_url:
        raise ValueError("依赖源不能为空")
    backup_target = None if new else ask_backup_dir(identifier)
    # 准备失败时可以直接重试，不触碰现有实例。
    BASE.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        run("icacls", BASE, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
            "*S-1-5-18:(OI)(CI)F", "*S-1-5-19:RX", stdout=subprocess.DEVNULL)
    else:
        BASE.chmod(0o711)
    run_id = uuid4().hex
    work = (BASE if new else root) / (".prepare-" + run_id)
    live = root / "app"
    saved = root / ("backup-" + run_id)
    lock = BASE / ("." + identifier + ".lock")
    lock.mkdir()
    root_created = False
    user_created = False
    registered = False
    activated = False
    progress.reset(12)
    print(f"\n===== 开始{'安装' if new else '升级'}实例 {identifier}（服务名 {name}）=====", flush=True)
    try:
        if new and root.exists():
            raise ValueError("另一个安装已完成")
        with progress.step(f"创建临时工作目录 {work}"):
            work.mkdir(mode=0o700)
            if WINDOWS:
                run("icacls", work, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
                    "*S-1-5-18:(OI)(CI)F", stdout=subprocess.DEVNULL)
        stage(work, source_url)
        if new:
            with progress.step("导入旧系统备份数据" if legacy else "生成实例配置与初始管理员密码"):
                if legacy:
                    import_snapshot(legacy, work / "backend")
                else:
                    config = json.loads((work / "backend/config.example.json").read_text(encoding="utf-8"))
                    config.update(project_name=title, issue_snapshot_enabled=False)
                    write_json(work / "backend/config.json", config)
                    (work / "backend/.initial-password").write_text(password, encoding="utf-8")
            with progress.step(f"创建实例目录 {root} 与运行账号"):
                root.mkdir()
                root_created = True
                if WINDOWS:
                    run("icacls", root, "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F",
                        "*S-1-5-18:(OI)(CI)F", "*S-1-5-19:(OI)(CI)RX", stdout=subprocess.DEVNULL)
                else:
                    user_created = ensure_system_user(name)
                    run("chgrp", name, root)
                    run("chmod", "750", root)
                (root / "logs").mkdir()
                write_json(root / "instance.json", cfg)
                write_json(root / "env.json", {})
                (root / "secret").write_text(secrets.token_hex(32), encoding="ascii")
        else:
            with progress.step(f"停止旧服务 {name} 并等待端口 {cfg['port']} 释放"):
                stop_and_wait(name, cfg)
        try:
            if not new:
                with progress.step(f"备份现场数据到 {backup_target}"):
                    backup_instance(root, live, backup_target)
                with progress.step("迁移现场数据（数据库、附件、配置）到新版本"):
                    copy_state(live, work)
            with progress.step(f"切换到新版本程序目录 {live}"):
                if not new:
                    rename_dir(live, saved)
                rename_dir(work, live)
                activated = True
            with progress.step("设置目录与文件权限"):
                permissions(root, name, live)
            with progress.step("升级数据库到最新版本（自动备份并补齐缺失表）"):
                run(cfg["python"], "-I", live / "run_script.py", "alembic", "upgrade", "head")
            if new:
                with progress.step(f"注册系统服务 {name}"):
                    register(root, name)
                    registered = True
            with progress.step(f"启动服务 {name}"):
                service(name, "start")
            with progress.step(f"健康检查（等待服务就绪，端口 {cfg['port']}）"):
                wait_ready(name, cfg)
        except BaseException:
            print("\n部署过程出错，开始回滚……", flush=True)
            if new:
                if registered:
                    try:
                        stop_and_wait(name, cfg)
                    except Exception:
                        pass
                    try:
                        service(name, "remove")
                    except Exception:
                        pass
                if root_created:
                    shutil.rmtree(root, ignore_errors=True)
                if user_created and not WINDOWS:
                    subprocess.run(["userdel", name], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                print("首次安装未完成，已自动清理残留目录与服务注册，修复问题后可直接重新运行安装。")
            else:
                if activated:
                    try:
                        stop_and_wait(name, cfg)
                    except Exception:
                        pass
                if saved.exists():
                    if live.exists():
                        rename_dir(live, root / ("failed-" + run_id))
                    rename_dir(saved, live)
                service(name, "start")
                wait_ready(name, cfg)
                print("已恢复并验证升级前的服务。")
                if backup_target and backup_target.exists():
                    print(f"升级前数据备份保留在：{backup_target}")
            raise
        addr = "127.0.0.1" if cfg["host"] == "127.0.0.1" else "服务器地址"
        print(f"\n===== 全部 {progress.total} 个步骤完成 =====", flush=True)
        print(f"部署完成。访问 http://{addr}:{cfg['port']}/")
        print(f"实例目录 {root}，系统服务或计划任务 {name}。")
        warn_selinux_proxy_if_needed(cfg)
        if not new:
            print(f"升级前数据备份：{backup_target}")
            print(f"升级前完整程序副本：{saved}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if lock.exists():
            try:
                lock.rmdir()
            except OSError:
                pass


if __name__ == "__main__":
    try:
        deploy(sys.argv[1] if len(sys.argv) > 1 else "")
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"部署失败：{exc}")
