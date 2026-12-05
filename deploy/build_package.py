"""Build and verify packages/project-manager-deploy.zip from the repository."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT_ZIP = ROOT / "packages" / "project-manager-deploy.zip"
ARCHIVE_PREFIX = "project-manager"
UTF8_BOM = b"\xef\xbb\xbf"

BACKEND_FILES = ("alembic.ini", "config.example.json", "requirements.txt")
BACKEND_DIRS = ("alembic", "routers", "scripts", "tests")
FRONTEND_FILES = ("eslint.config.js", "index.html", "package-lock.json", "package.json", "playwright.config.js", "vite.config.js")
FRONTEND_DIRS = ("dist", "src", "tests")
ROOT_LAUNCHERS = ("install.cmd", "install.sh", "upgrade.cmd", "upgrade.sh")
SKIP_NAMES = {"__pycache__", ".pytest_cache", ".DS_Store"}


def _iter_clean_files(folder: Path):
    for p in sorted(folder.rglob("*")):
        if any(part in SKIP_NAMES for part in p.parts):
            continue
        if p.is_file() and not p.name.endswith((".pyc", ".pyo")):
            yield p


def _normalize_payload(rel_posix: str, raw: bytes) -> tuple[bytes, int]:
    if rel_posix.endswith(".sh"):
        body = raw[len(UTF8_BOM):] if raw.startswith(UTF8_BOM) else raw
        return body.replace(b"\r\n", b"\n"), 0o755
    if rel_posix.endswith(".cmd"):
        body = raw[len(UTF8_BOM):] if raw.startswith(UTF8_BOM) else raw
        lf = body.replace(b"\r\n", b"\n")
        return lf.replace(b"\n", b"\r\n"), 0o644
    if rel_posix.endswith(".ps1"):
        body = raw[len(UTF8_BOM):] if raw.startswith(UTF8_BOM) else raw
        lf = body.replace(b"\r\n", b"\n")
        return UTF8_BOM + lf, 0o644
    return raw, 0o644


def build_frontend_dist() -> None:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("未找到 npm，无法构建 frontend/dist。")
    frontend_dir = ROOT / "frontend"
    if not (frontend_dir / "node_modules").is_dir():
        subprocess.run([npm, "ci", "--omit=dev"], cwd=frontend_dir, check=True)
    subprocess.run([npm, "run", "build"], cwd=frontend_dir, check=True)


def collect_entries() -> list[tuple[str, Path]]:
    entries: list[tuple[str, Path]] = []
    backend = ROOT / "backend"
    for py_file in sorted(backend.glob("*.py")):
        entries.append((f"backend/{py_file.name}", py_file))
    for fname in BACKEND_FILES:
        entries.append((f"backend/{fname}", backend / fname))
    for dname in BACKEND_DIRS:
        for f in _iter_clean_files(backend / dname):
            entries.append((f.relative_to(ROOT).as_posix(), f))

    for f in _iter_clean_files(ROOT / "deploy"):
        entries.append((f.relative_to(ROOT).as_posix(), f))

    frontend = ROOT / "frontend"
    for fname in FRONTEND_FILES:
        if (frontend / fname).is_file():
            entries.append((f"frontend/{fname}", frontend / fname))
    for dname in FRONTEND_DIRS:
        target = frontend / dname
        if target.is_dir():
            for f in _iter_clean_files(target):
                entries.append((f.relative_to(ROOT).as_posix(), f))

    for fname in ROOT_LAUNCHERS:
        entries.append((fname, ROOT / fname))

    entries.sort(key=lambda item: item[0])
    return entries


def verify_zip(zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        if f"{ARCHIVE_PREFIX}/frontend/dist/index.html" not in names:
            raise RuntimeError("发布包缺少 frontend/dist/index.html")
        forbidden = [n for n in names if n.endswith(("/app.db", "/config.json", ".initial-password")) or "/uploads/" in n]
        if forbidden:
            raise RuntimeError(f"发布包混入了运行时数据文件：{forbidden}")
        for info in zf.infolist():
            data = zf.read(info.filename)
            mode = (info.external_attr >> 16) & 0o777
            if info.filename.endswith(".sh"):
                if b"\r\n" in data or mode != 0o755:
                    raise RuntimeError(f"Shell 脚本格式或权限异常：{info.filename} (mode={oct(mode)})")
            elif info.filename.endswith(".cmd"):
                if b"\r\n" not in data or data.startswith(UTF8_BOM):
                    raise RuntimeError(f"CMD 脚本换行符或 BOM 异常：{info.filename}")
            elif info.filename.endswith(".ps1"):
                if not data.startswith(UTF8_BOM):
                    raise RuntimeError(f"PowerShell 脚本缺少 UTF-8 BOM（Windows PowerShell 5.1 中文解析必需）：{info.filename}")


def build_package(output: Path = OUT_ZIP, skip_frontend_build: bool = False) -> Path:
    if not skip_frontend_build or not (ROOT / "frontend/dist/index.html").is_file():
        build_frontend_dist()

    # 确保仓库内的 bootstrap.ps1 与 .sh 权限也保持规范
    ps1 = ROOT / "deploy/bootstrap.ps1"
    ps1_bytes = ps1.read_bytes()
    if not ps1_bytes.startswith(UTF8_BOM):
        ps1.write_bytes(UTF8_BOM + ps1_bytes.replace(b"\r\n", b"\n"))

    entries = collect_entries()
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel_posix, src_path in entries:
            payload, perm = _normalize_payload(rel_posix, src_path.read_bytes())
            zi = zipfile.ZipInfo(f"{ARCHIVE_PREFIX}/{rel_posix}")
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3  # Unix，使 unzip 保留 0755 权限位
            zi.external_attr = (0o100000 | perm) << 16
            zf.writestr(zi, payload)
    verify_zip(tmp_out)
    tmp_out.replace(output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="构建并校验一键部署发布包")
    parser.add_argument("--output", type=Path, default=OUT_ZIP, help="输出 zip 路径")
    parser.add_argument("--skip-frontend-build", action="store_true", help="复用已有 frontend/dist，跳过 npm build")
    args = parser.parse_args()
    out = build_package(output=args.output, skip_frontend_build=args.skip_frontend_build)
    print(f"已生成并校验部署包：{out} ({out.stat().st_size} bytes)")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"打包失败：{exc}")
