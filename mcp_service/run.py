"""Absolute-path entry point; works without installing this source as a package."""
from newprojectmanager_mcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
