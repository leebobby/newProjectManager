"""Build a source-only bundle. Explicit allowlist excludes venv/config/credentials."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent


def build(output: Path):
    sources = [ROOT / name for name in ("run.py", "requirements.txt", "README.md", "build_package.py")]
    sources.extend(sorted((ROOT / "newprojectmanager_mcp").glob("*.py")))
    sources.extend(sorted((ROOT / "tests").glob("test_*.py")))
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as bundle:
        for path in sources:
            bundle.write(path, "mcp_service/" + path.relative_to(ROOT).as_posix())
    print(f"已生成 {output}（{len(sources)} 个源码/说明文件，无凭据或虚拟环境）")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="打包 MCP 连接器源码")
    parser.add_argument("--output", type=Path, default=ROOT.parent / "packages" / "newprojectmanager-mcp.zip")
    build(parser.parse_args().output)
