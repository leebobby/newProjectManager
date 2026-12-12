"""一键部署脚本（deploy/）的单元测试与包完整性回归。"""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_DIR = REPO_ROOT / "deploy"


def _load_deploy_module(name: str):
    spec = importlib.util.spec_from_file_location(f"_deploy_{name}", DEPLOY_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_runtime_requirements_excludes_test_and_uvicorn_extras():
    manage = _load_deploy_module("manage")
    reqs = manage.runtime_requirements(REPO_ROOT / "backend" / "requirements.txt")
    names = {r.split("==")[0].split(">=")[0].lower() for r in reqs}
    assert "fastapi" in names
    assert "uvicorn" in names
    assert "pytest" not in names
    assert "httpx" not in names
    assert not any("uvicorn[standard]" in r.lower() for r in reqs)


def test_build_pip_command_handles_http_https_and_wheelhouse(tmp_path, monkeypatch):
    manage = _load_deploy_module("manage")
    monkeypatch.setenv("PIP_USER", "1")
    monkeypatch.setenv("PIP_REQUIRE_VIRTUALENV", "true")

    # 1) http:// 内网源必须自动带 --trusted-host，且不能带 --isolated
    opts, env = manage.build_pip_command("http://10.20.30.40:8081/repository/pypi/simple")
    assert opts == ["--index-url", "http://10.20.30.40:8081/repository/pypi/simple", "--trusted-host", "10.20.30.40"]
    assert "PIP_USER" not in env
    assert "PIP_REQUIRE_VIRTUALENV" not in env

    # 2) https:// 源配合私有 CA
    ca_file = tmp_path / "ca.pem"
    ca_file.write_text("CERT", encoding="utf-8")
    opts_https, env_https = manage.build_pip_command("https://pypi.intra.example/simple", str(ca_file))
    assert "--cert" in opts_https and str(ca_file) in opts_https
    assert "--trusted-host" not in opts_https
    assert env_https["PIP_CERT"] == str(ca_file)
    assert env_https["REQUESTS_CA_BUNDLE"] == str(ca_file)

    # 3) 本地 wheelhouse 目录
    wh = tmp_path / "wheels"
    wh.mkdir()
    opts_wh, _ = manage.build_pip_command(str(wh))
    assert opts_wh == ["--no-index", "--find-links", str(wh.resolve())]


def test_rewrite_npm_lock_registry(tmp_path):
    manage = _load_deploy_module("manage")
    lock = tmp_path / "package-lock.json"
    lock.write_text(
        '{"packages":{"a":{"resolved":"https://registry.npmjs.org/vue/-/vue-3.5.12.tgz","integrity":"sha512-x"}}}',
        encoding="utf-8",
    )
    manage.rewrite_npm_lock_registry(lock, "http://npm.intra.local:4873/repo")
    data = json.loads(lock.read_text(encoding="utf-8"))
    assert "resolved" not in data["packages"]["a"]
    assert data["packages"]["a"]["integrity"] == "sha512-x"


def test_import_snapshot_falls_back_when_config_json_missing(tmp_path):
    manage = _load_deploy_module("manage")
    legacy = tmp_path / "legacy_backend"
    legacy.mkdir()
    with sqlite3.connect(legacy / "app.db") as db:
        db.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, name TEXT)")
        db.execute("INSERT INTO demo (name) VALUES ('ok')")
        db.commit()
    (legacy / "uploads" / "handbook").mkdir(parents=True)
    (legacy / "uploads" / "handbook" / "a.txt").write_text("hello", encoding="utf-8")

    new_backend = tmp_path / "new_backend"
    new_backend.mkdir()
    (new_backend / "config.example.json").write_text(
        (REPO_ROOT / "backend" / "config.example.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    manage.import_snapshot(legacy, new_backend)
    cfg = json.loads((new_backend / "config.json").read_text(encoding="utf-8"))
    assert cfg["issue_snapshot_enabled"] is False
    assert "current_stages" in cfg
    assert (new_backend / "uploads" / "handbook" / "a.txt").read_text(encoding="utf-8") == "hello"
    with sqlite3.connect(new_backend / "app.db") as copied:
        assert copied.execute("SELECT name FROM demo").fetchone() == ("ok",)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink test")
def test_import_snapshot_rejects_symlinks(tmp_path):
    manage = _load_deploy_module("manage")
    legacy = tmp_path / "legacy"
    (legacy / "uploads").mkdir(parents=True)
    with sqlite3.connect(legacy / "app.db") as db:
        db.execute("CREATE TABLE t (x INT)")
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")
    (legacy / "uploads" / "leak.txt").symlink_to(outside)

    new_backend = tmp_path / "new_backend"
    new_backend.mkdir()
    (new_backend / "config.example.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="外部链接"):
        manage.import_snapshot(legacy, new_backend)


def test_failed_fresh_install_cleans_up_service_and_directory(tmp_path, monkeypatch):
    manage = _load_deploy_module("manage")
    monkeypatch.setattr(manage, "BASE", tmp_path / "instances")
    monkeypatch.setattr(manage, "WINDOWS", False)
    monkeypatch.setattr(os, "geteuid", lambda: 0)

    answers = iter(["demo-a", "18081", "127.0.0.1", "", "演示项目", "http://pypi.intra/simple"])
    monkeypatch.setattr(manage, "answer", lambda label, default="": next(answers))
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "AdminPass123!")
    monkeypatch.setattr(manage, "port_free", lambda port: None)

    def fake_stage(work, source_url):
        (work / "backend").mkdir(parents=True)
        (work / "dist").mkdir()
        (work / "backend" / "config.example.json").write_text("{}", encoding="utf-8")
        (work / "code.json").write_text("[]", encoding="utf-8")

    events = []
    monkeypatch.setattr(manage, "stage", fake_stage)
    monkeypatch.setattr(manage, "ensure_system_user", lambda name: True)
    monkeypatch.setattr(manage, "run", lambda *args, **kw: events.append(("run", args[0])))
    monkeypatch.setattr(manage, "permissions", lambda root, name, path: events.append(("perm", name)))
    monkeypatch.setattr(manage, "register", lambda root, name: events.append(("register", name)))
    monkeypatch.setattr(manage, "service", lambda name, action: events.append(("service", name, action)))
    monkeypatch.setattr(manage, "stop_and_wait", lambda name, cfg: events.append(("stop", name)))
    monkeypatch.setattr(manage, "wait_ready", lambda name, cfg: (_ for _ in ()).throw(RuntimeError("health timeout")))
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a[0], 0))

    with pytest.raises(RuntimeError, match="health timeout"):
        manage.deploy("install")

    assert ("service", "aipm-demo-a", "remove") in events
    assert not (tmp_path / "instances" / "demo-a").exists()
    assert not (tmp_path / "instances" / ".demo-a.lock").exists()


@pytest.mark.parametrize("failure_phase", ["health", "migration"])
def test_failed_upgrade_restores_previous_instance(tmp_path, monkeypatch, failure_phase):
    manage = _load_deploy_module("manage")
    base = tmp_path / "instances"
    root = base / "demo-a"
    live = root / "app"
    (live / "backend").mkdir(parents=True)
    (live / "backend" / "old.py").write_text("v1", encoding="utf-8")
    with sqlite3.connect(live / "backend" / "app.db") as conn:
        conn.execute("CREATE TABLE preserved (value TEXT)")
        conn.execute("INSERT INTO preserved VALUES ('db-data')")
    (live / "code.json").write_text('["old.py"]', encoding="utf-8")
    (root / "logs").mkdir()
    (root / "secret").write_text("s" * 64, encoding="ascii")
    (root / "instance.json").write_text(
        json.dumps({"host": "127.0.0.1", "port": 18082, "python": sys.executable}),
        encoding="utf-8",
    )

    monkeypatch.setattr(manage, "BASE", base)
    monkeypatch.setattr(manage, "WINDOWS", False)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    answers = iter(["demo-a", "http://pypi.intra/simple", str(tmp_path / "backups")])
    monkeypatch.setattr(manage, "answer", lambda label, default="": next(answers))

    def fake_stage(work, source_url):
        (work / "backend").mkdir(parents=True)
        (work / "backend" / "new.py").write_text("v2", encoding="utf-8")
        (work / "code.json").write_text('["new.py"]', encoding="utf-8")

    wait_calls = {"n": 0}

    def fake_wait_ready(name, cfg):
        wait_calls["n"] += 1
        if failure_phase == "health" and wait_calls["n"] == 1:
            raise RuntimeError("new version failed")

    events = []

    def fake_run(*args, **kwargs):
        events.append(("migration", args))
        assert args == (sys.executable, "-I", live / "run_script.py", "alembic", "upgrade", "head")
        if failure_phase == "migration":
            # 模拟 SQLite 非事务 DDL 场景下，迁移写过新目录的库后失败。
            with sqlite3.connect(live / "backend" / "app.db") as conn:
                conn.execute("DELETE FROM preserved")
            raise RuntimeError("migration failed")

    monkeypatch.setattr(manage, "stage", fake_stage)
    monkeypatch.setattr(manage, "permissions", lambda root, name, path: None)
    monkeypatch.setattr(manage, "service", lambda name, action: events.append(("service", action)))
    monkeypatch.setattr(manage, "run", fake_run)
    monkeypatch.setattr(manage, "stop_and_wait", lambda name, cfg: None)
    monkeypatch.setattr(manage, "wait_ready", fake_wait_ready)

    with pytest.raises(RuntimeError, match="new version failed" if failure_phase == "health" else "migration failed"):
        manage.deploy("upgrade")

    assert (live / "backend" / "old.py").read_text(encoding="utf-8") == "v1"
    with sqlite3.connect(live / "backend" / "app.db") as conn:
        assert conn.execute("SELECT value FROM preserved").fetchone()[0] == "db-data"
    assert wait_calls["n"] == (2 if failure_phase == "health" else 1)
    assert events[0][0] == "migration"
    assert events[1] == ("service", "start")


def test_shell_syntax_and_check_runtime_permission_guard(tmp_path):
    for sh_file in (REPO_ROOT / "install.sh", REPO_ROOT / "upgrade.sh", DEPLOY_DIR / "bootstrap.sh"):
        res = subprocess.run(["bash", "-n", str(sh_file)], capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

    env = {**os.environ, "PM_SKIP_PERM_CHECK": "1"}
    ok = subprocess.run([sys.executable, str(DEPLOY_DIR / "check_runtime.py")], env=env, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr
    assert "SQLite" in ok.stdout


def test_deploy_zip_structure_and_formats():
    build_pkg = _load_deploy_module("build_package")
    zip_path = REPO_ROOT / "packages" / "project-manager-deploy.zip"
    assert zip_path.is_file()
    build_pkg.verify_zip(zip_path)
