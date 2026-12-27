import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class ConfigurationError(ValueError):
    pass


def config_path() -> Path:
    return Path(os.environ.get("PM_MCP_CONFIG") or Path.home() / ".newprojectmanager-mcp" / "connection.json").expanduser()


def normalize_url(value: str) -> str:
    try:
        parts = urlsplit(value.strip())
        valid = parts.scheme in ("http", "https") and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if not valid or parts.username or parts.password or parts.query or parts.fragment:
        raise ConfigurationError("后端地址必须是 http(s) URL，不得包含账号、密码、查询参数或片段。")
    path = parts.path.rstrip("/")
    if not path.endswith("/api"):
        path += "/api"
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


@dataclass(frozen=True)
class Settings:
    base_url: str
    token: str = field(default="", repr=False)
    token_mismatch: bool = False

    @classmethod
    def load(cls):
        path = config_path()
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            if not isinstance(saved, dict):
                raise ValueError
            saved_url = normalize_url(saved["api_base_url"]) if saved.get("api_base_url") else ""
            base = normalize_url(os.environ.get("PM_API_BASE_URL") or saved_url or "http://127.0.0.1:8000/api")
            env_token = os.environ.get("PM_API_TOKEN", "").strip()
            mismatch = bool(saved.get("access_token") and saved_url != base and not env_token)
            token = env_token or (str(saved.get("access_token") or "") if saved_url == base else "")
            return cls(base, token, mismatch)
        except (OSError, ValueError, TypeError, KeyError):
            raise ConfigurationError("连接配置无效；请检查 PM_MCP_CONFIG，或重新运行 login。") from None


def save_login(base_url: str, token: str):
    """No credentials in repo/OpenCode JSON. Atomic private file on POSIX."""
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".connection-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump({"api_base_url": base_url, "access_token": token}, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
