"""Absolute-path entry point; works without installing this source as a package."""
import sys

from newprojectmanager_mcp.cli import main

if __name__ == "__main__":
    # PowerShell/PyCharm redirected streams may use a legacy Windows code page.
    # Keep CLI messages and MCP subprocess streams consistently UTF-8.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    raise SystemExit(main())
