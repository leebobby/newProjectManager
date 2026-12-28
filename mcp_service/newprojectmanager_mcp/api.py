"""Fixed, read-only route allowlist. Does not import app/main or access SQLite."""
from datetime import datetime, timezone
import re

import httpx
from mcp.server.fastmcp.exceptions import ToolError

from .settings import Settings


class QueryError(ToolError):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


MACHINE_FIELDS = ("id", "machine_id", "battlefield", "model", "current_stage", "field_version", "network_status", "is_shipped", "attention_level", "customer_status", "updated_at")
RECORD_FIELDS = ("id", "kind", "plan_id", "target_version", "from_version", "project_name", "major_version_no", "planned_date", "actual_date", "owner", "status", "verification", "note", "overdue", "issue_ids")
ISSUE_FIELDS = ("id", "kind", "issue_ref", "description", "owner_display", "group_name", "urgency", "status", "progress_note", "raised_at", "due_date", "closed_at", "merge_version", "overdue")


def project(row, fields):
    # Return business fields only. Signal any text truncation instead of silently losing it.
    result = {key: row.get(key) for key in fields if key in row}
    shortened = []
    for key, value in result.items():
        if isinstance(value, str) and len(value) > 2000:
            result[key] = value[:2000]
            shortened.append(key)
    if shortened:
        result["truncated_fields"] = shortened
    return result


class ProjectAPI:
    def __init__(self, settings: Settings, transport=None):
        self.settings = settings
        self.transport = transport

    async def get(self, path: str, *, authenticated=True, params=None):
        return await self._request("GET", path, authenticated=authenticated, params=params)

    async def _request(self, method, path, *, authenticated=True, params=None, payload=None):
        allowed_get = path in ("/health", "/auth/me", "/customer-status", "/machine-versions/distribution", "/mcp-query/catalog") or re.fullmatch(r"/machine-versions/[1-9][0-9]*", path)
        if not ((method == "GET" and allowed_get) or (method == "POST" and path == "/mcp-query/query")):
            raise QueryError("ROUTE_NOT_ALLOWED", "该接口不在 MCP 查询范围内。")
        if authenticated and not self.settings.token:
            code = "TOKEN_SERVER_MISMATCH" if self.settings.token_mismatch else "AUTH_REQUIRED"
            raise QueryError(code, "请在本机终端运行 run.py login 登录当前后端，然后重连 MCP。")
        headers = {"Accept": "application/json"}
        if authenticated:
            headers["Authorization"] = f"Bearer {self.settings.token}"
        try:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False, transport=self.transport) as client:
                response = await client.request(method, self.settings.base_url + path, headers=headers, params=params, json=payload)
        except httpx.RequestError:
            raise QueryError("BACKEND_UNREACHABLE", "连接后端失败；检查地址、网络、证书及后端是否启动。") from None
        if response.status_code == 401:
            raise QueryError("AUTH_REQUIRED", "登录已失效；请重新运行 run.py login，然后重连 MCP。")
        if response.status_code == 403:
            raise QueryError("FORBIDDEN", "当前系统账号无权查询此内容。")
        if response.status_code == 404:
            if path.startswith("/mcp-query/"):
                try:
                    detail = response.json().get("detail")
                except (ValueError, AttributeError):
                    detail = None
                if isinstance(detail, dict) and detail.get("code") == "NOT_FOUND":
                    raise QueryError("NOT_FOUND", "记录不存在或当前账号不可见。")
                raise QueryError("BACKEND_UPGRADE_REQUIRED", "后端未安装全模块查询接口。请更新配套后端并重启；只更新 MCP 连接器不够。")
            raise QueryError("NOT_FOUND", "机台或接口不存在；请核对 ID 和后端版本。")
        if response.status_code in (400, 422):
            raise QueryError("INVALID_QUERY", "查询参数无效；请先用 get_query_catalog 核对 source、字段、筛选类型及关联关系。")
        if response.status_code != 200:
            raise QueryError("BACKEND_HTTP_ERROR", f"后端返回 HTTP {response.status_code}；请检查后端或 Nginx 日志。")
        try:
            return response.json()
        except ValueError:
            raise QueryError("INVALID_RESPONSE", "后端返回的不是 JSON；请确认地址指向 /api，而非前端页面。") from None

    async def query_catalog(self, module="", source=""):
        path = "/mcp-query/catalog"
        body = await self.get(path, params={"module": module, "source": source})
        if not isinstance(body, dict) or body.get("api_version") != 1 or not isinstance(body.get("sources"), list):
            raise QueryError("BACKEND_UPGRADE_REQUIRED", "后端全模块查询协议版本不兼容，请更新配套后端。")
        return self.envelope(body, path)

    async def business_query(self, action, **arguments):
        path = "/mcp-query/query"
        if "record_id" in arguments:
            arguments["record_id"] = str(arguments["record_id"])
        body = await self._request("POST", path, payload={"action": action, **arguments})
        if not isinstance(body, dict):
            raise QueryError("INVALID_RESPONSE", "全模块查询接口返回结构异常。")
        return self.envelope(body, path)

    def envelope(self, data, path):
        return {"ok": True, "source": self.settings.base_url + path,
                "queried_at": datetime.now(timezone.utc).isoformat(), "data": data}

    async def connection_status(self):
        try:
            health = await self.get("/health", authenticated=False)
            if not isinstance(health, dict) or health.get("status") != "ok":
                raise QueryError("INVALID_RESPONSE", "健康检查内容不符合预期；请确认后端地址。")
            user = await self.get("/auth/me")
            if not isinstance(user, dict) or not user.get("username"):
                raise QueryError("INVALID_RESPONSE", "账号接口返回结构异常。")
            return self.envelope({"backend": "ok", "authenticated": True,
                                  "user": project(user, ("username", "full_name", "role")),
                                  "transport": "stdio", "query_tools_only": True}, "/health")
        except QueryError as exc:
            return {"ok": False, "api_base_url": self.settings.base_url,
                    "error": {"code": exc.code, "message": exc.message}}

    async def list_machines(self, keyword="", shipped=None, offset=0, limit=20):
        if offset < 0 or not 1 <= limit <= 100:
            raise QueryError("INVALID_ARGUMENT", "offset 必须 >= 0，limit 必须在 1–100 之间。")
        rows = await self.get("/customer-status")
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise QueryError("INVALID_RESPONSE", "机台列表结构异常。")
        if shipped is not None and any("is_shipped" not in row for row in rows):
            raise QueryError("BACKEND_VERSION_TOO_OLD", "当前后端不支持发货状态，请先升级后端。")
        needle = keyword.strip().casefold()
        matched = [r for r in rows if (shipped is None or r.get("is_shipped") is shipped)
                   and (not needle or any(needle in str(r.get(k) or "").casefold() for k in ("machine_id", "battlefield", "model", "field_version")))]
        matched.sort(key=lambda r: r.get("id", 0))
        items = [project(r, MACHINE_FIELDS) for r in matched[offset:offset + limit]]
        return self.envelope({"items": items, "total": len(matched), "returned": len(items),
                              "offset": offset, "has_more": offset + len(items) < len(matched)}, "/customer-status")

    async def machine_detail(self, machine_status_id, offset=0, limit=20):
        if machine_status_id < 1 or offset < 0 or not 1 <= limit <= 100:
            raise QueryError("INVALID_ARGUMENT", "机台 ID 必须为正整数，offset >= 0，limit 在 1–100 之间。")
        path = f"/machine-versions/{machine_status_id}"
        body = await self.get(path)
        if not isinstance(body, dict) or not isinstance(body.get("machine"), dict):
            raise QueryError("INVALID_RESPONSE", "机台详情结构异常。")
        result = {"machine": project(body["machine"], MACHINE_FIELDS)}
        for name, fields in (("plans", RECORD_FIELDS), ("history", RECORD_FIELDS), ("issues", ISSUE_FIELDS)):
            rows = body.get(name)
            if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
                raise QueryError("INVALID_RESPONSE", "机台履历或问题列表结构异常。")
            items = [project(r, fields) for r in rows[offset:offset + limit]]
            result[name] = {"items": items, "total": len(rows), "returned": len(items),
                            "offset": offset, "has_more": offset + len(items) < len(rows)}
        return self.envelope(result, path)

    async def distribution(self):
        path = "/machine-versions/distribution"
        body = await self.get(path)
        if not isinstance(body, dict) or not all(k in body for k in ("groups", "total", "known_count", "unconfirmed_count")):
            raise QueryError("BACKEND_VERSION_TOO_OLD", "当前后端缺少已发货/大版本统计接口，请先升级后端。")
        groups = body["groups"]
        if not isinstance(groups, list) or any(not isinstance(g, dict) or not str(g.get("key", "")).startswith("major") for g in groups):
            raise QueryError("INVALID_RESPONSE", "大版本统计结构异常，不能作为已发货大版本统计返回。")
        return self.envelope({"scope": "仅已发货机台，按大版本分组",
                              "total": body["total"], "known_major_count": body["known_count"],
                              "shipping_unconfirmed_count": body["unconfirmed_count"],
                              "groups": [project(g, ("key", "version", "project_name", "label", "count")) for g in groups]}, path)
