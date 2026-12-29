import asyncio
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from newprojectmanager_mcp.api import ProjectAPI, QueryError
from newprojectmanager_mcp.cli import ENTRY, main, opencode_config
from newprojectmanager_mcp.server import TOOL_NAMES
from newprojectmanager_mcp.settings import ConfigurationError, Settings, config_path, normalize_url, save_login


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.env = patch.dict(os.environ, {"PM_MCP_CONFIG": str(Path(self.temporary.name) / "private" / "connection.json")}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_normalize_and_reject_credential_urls(self):
        self.assertEqual(normalize_url("https://example.test/pm/"), "https://example.test/pm/api")
        self.assertEqual(normalize_url("http://localhost:8000/api/"), "http://localhost:8000/api")
        for value in ("ftp://host", "http://user:password@host", "http://host?token=abc", "http://host/#x", "http://host:bad"):
            with self.subTest(value=value), self.assertRaises(ConfigurationError):
                normalize_url(value)

    def test_saved_token_not_reused_against_other_server(self):
        save_login("https://one.test/api", "private-token")
        self.assertEqual(Settings.load().token, "private-token")
        self.assertNotIn("private-token", repr(Settings.load()))
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(config_path().stat().st_mode), 0o600)
        with patch.dict(os.environ, {"PM_API_BASE_URL": "https://two.test/api"}):
            settings = Settings.load()
            self.assertEqual(settings.token, "")
            self.assertTrue(settings.token_mismatch)
            with patch.dict(os.environ, {"PM_API_TOKEN": "explicit-other-token"}):
                self.assertEqual(Settings.load().token, "explicit-other-token")

    def test_save_login_works_when_corporate_edr_blocks_rename(self):
        with patch("os.replace", side_effect=PermissionError("EDR blocks replacement")), patch("os.rename", side_effect=PermissionError("EDR blocks rename")):
            save_login("https://one.test/api", "first-token")
            self.assertEqual(Settings.load().token, "first-token")
            save_login("https://two.test/api", "updated-token")
            settings = Settings.load()
            self.assertEqual(settings.base_url, "https://two.test/api")
            self.assertEqual(settings.token, "updated-token")
        self.assertTrue(config_path().read_text(encoding="utf-8").endswith("\n"))
        self.assertEqual(list(config_path().parent.iterdir()), [config_path()])

    def test_login_prompt_saves_no_password_and_config_does_not_overwrite(self):
        response = httpx.Response(200, json={"access_token": "private-token"})
        output = io.StringIO()
        with patch("newprojectmanager_mcp.cli.getpass", return_value="private-password"), patch("newprojectmanager_mcp.cli.httpx.post", return_value=response), contextlib.redirect_stdout(output):
            self.assertEqual(main(["login", "--url", "https://one.test", "--username", "reader"]), 0)
        saved = config_path().read_text()
        self.assertNotIn("private-password", saved)
        self.assertNotIn("private-token", output.getvalue())
        target = Path(self.temporary.name) / "opencode.json"
        target.write_text("existing", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["configure", "--output", str(target)]), 1)
        self.assertEqual(target.read_text(), "existing")
        for major in (1, 2):
            config = opencode_config(major)
            servers = config["mcp"]["servers"] if major == 2 else config["mcp"]
            command = servers["newprojectmanager"]["command"]
            self.assertTrue(Path(command[0]).is_absolute())
            self.assertTrue(Path(command[1]).is_absolute())
            self.assertNotIn("private-token", json.dumps(config))


class APITests(unittest.IsolatedAsyncioTestCase):
    def api(self, handler, token="fake-token"):
        return ProjectAPI(Settings("http://backend.test/api", token), httpx.MockTransport(handler))

    async def test_pagination_keyword_and_unknown_shipping(self):
        rows = [{"id": 3, "machine_id": "C", "battlefield": "华东", "is_shipped": None},
                {"id": 1, "machine_id": "A", "battlefield": "华东", "is_shipped": True, "secret": "hidden"},
                {"id": 2, "machine_id": "B", "battlefield": "华东", "is_shipped": False}]
        api = self.api(lambda req: httpx.Response(200, json=rows))
        result = await api.list_machines("华东", limit=1)
        data = result["data"]
        self.assertEqual((data["total"], data["returned"], data["has_more"]), (3, 1, True))
        self.assertEqual(data["items"][0]["id"], 1)
        self.assertNotIn("secret", data["items"][0])
        self.assertEqual((await api.list_machines(shipped=False))["data"]["total"], 1)
        self.assertEqual((await api.list_machines(offset=99))["data"]["returned"], 0)
        self.assertEqual((await api.list_machines("does-not-exist"))["data"]["total"], 0)

    async def test_auth_errors_do_not_expose_response_or_token(self):
        calls = []
        def handler(req):
            calls.append(req)
            self.assertEqual(req.headers["Authorization"], "Bearer fake-token")
            return httpx.Response(401, json={"detail": "private backend detail"})
        with self.assertRaises(QueryError) as caught:
            await self.api(handler).list_machines()
        self.assertEqual(caught.exception.code, "AUTH_REQUIRED")
        self.assertNotIn("private backend detail", str(caught.exception))
        self.assertNotIn("fake-token", str(caught.exception))
        calls.clear()
        with self.assertRaises(QueryError):
            await self.api(handler, token="").list_machines()
        self.assertFalse(calls)

    async def test_public_health_does_not_receive_bearer(self):
        def handler(req):
            if req.url.path == "/api/health":
                self.assertNotIn("Authorization", req.headers)
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(200, json={"username": "reader", "role": "normal", "password_hash": "hidden"})
        status = await self.api(handler).connection_status()
        self.assertTrue(status["ok"])
        self.assertNotIn("password_hash", json.dumps(status))

    async def test_route_allowlist_and_redirect_not_followed(self):
        def handler(req):
            return httpx.Response(302, headers={"Location": "https://other.test"})
        api = self.api(handler)
        for path in ("/config", "/annual-iterations", "/specials/1", "/machine-versions/1/../../config"):
            with self.assertRaises(QueryError) as caught:
                await api.get(path)
            self.assertEqual(caught.exception.code, "ROUTE_NOT_ALLOWED")
        with self.assertRaises(QueryError) as caught:
            await api.get("/auth/me")
        self.assertEqual(caught.exception.code, "BACKEND_HTTP_ERROR")

    async def test_network_html_and_missing_resource_errors(self):
        def timeout(req):
            raise httpx.ReadTimeout("contains private data", request=req)
        cases = [(timeout, "BACKEND_UNREACHABLE"),
                 (lambda req: httpx.Response(200, text="<html>frontend</html>"), "INVALID_RESPONSE"),
                 (lambda req: httpx.Response(404), "NOT_FOUND")]
        for handler, code in cases:
            with self.subTest(code=code), self.assertRaises(QueryError) as caught:
                await self.api(handler).list_machines()
            self.assertEqual(caught.exception.code, code)

    async def test_detail_pagination_and_long_text_are_explicit(self):
        body = {"machine": {"id": 4}, "plans": [{"id": n, "note": "长" * 2100} for n in range(3)], "history": [], "issues": []}
        result = await self.api(lambda req: httpx.Response(200, json=body)).machine_detail(4, offset=1, limit=1)
        plans = result["data"]["plans"]
        self.assertEqual((plans["total"], plans["items"][0]["id"], plans["has_more"]), (3, 1, True))
        self.assertEqual(plans["items"][0]["truncated_fields"], ["note"])
        self.assertEqual(len(plans["items"][0]["note"]), 2000)

    async def test_distribution_uses_shipped_major_contract(self):
        body = {"groups": [{"key": "major:3", "version": "SPC120", "count": 2}], "total": 2, "known_count": 2, "unconfirmed_count": 1, "machines": [{"secret": "not returned"}]}
        result = await self.api(lambda req: httpx.Response(200, json=body)).distribution()
        self.assertEqual(result["data"]["total"], 2)
        self.assertNotIn("machines", result["data"])
        body.pop("unconfirmed_count")
        with self.assertRaises(QueryError) as caught:
            await self.api(lambda req: httpx.Response(200, json=body)).distribution()
        self.assertEqual(caught.exception.code, "BACKEND_VERSION_TOO_OLD")

    async def test_business_query_only_uses_fixed_read_endpoint_and_preserves_filters(self):
        def handler(req):
            self.assertEqual(req.method, "POST")
            self.assertEqual(req.url.path, "/api/mcp-query/query")
            self.assertEqual(req.headers["Authorization"], "Bearer fake-token")
            payload = json.loads(req.content)
            self.assertEqual(payload["record_id"], "123")
            self.assertEqual(payload["source"], "wbs_items")
            return httpx.Response(200, json={"record": {"id": 123}})
        result = await self.api(handler).business_query("detail", source="wbs_items", record_id=123)
        self.assertEqual(result["data"]["record"]["id"], 123)
        with self.assertRaises(QueryError):
            await self.api(handler)._request("POST", "/customer-status", payload={})

    async def test_full_query_backend_upgrade_and_missing_record_are_distinguished(self):
        with self.assertRaises(QueryError) as caught:
            await self.api(lambda req: httpx.Response(404)).query_catalog()
        self.assertEqual(caught.exception.code, "BACKEND_UPGRADE_REQUIRED")
        with self.assertRaises(QueryError) as caught:
            await self.api(lambda req: httpx.Response(404, json={"detail": {"code": "NOT_FOUND"}})).business_query("detail", source="wbs_items", record_id=1)
        self.assertEqual(caught.exception.code, "NOT_FOUND")


class StdioIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_subprocess_handshake_tools_and_http(self):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.command, self.path))
                if self.path != "/api/health" and self.headers.get("Authorization") != "Bearer integration-token":
                    self.send_error(401)
                    return
                bodies = {"/api/health": {"status": "ok"}, "/api/auth/me": {"username": "tester"},
                          "/api/customer-status": [{"id": 1, "machine_id": "M-测试", "is_shipped": True}],
                          "/api/machine-versions/1": {"machine": {"id": 1}, "plans": [], "history": [], "issues": []},
                          "/api/machine-versions/distribution": {"groups": [], "total": 0, "known_count": 0, "unconfirmed_count": 0},
                          "/api/mcp-query/catalog": {"api_version": 1, "sources": [{"source": "wbs_items"}]}}
                from urllib.parse import urlsplit
                payload = json.dumps(bodies[urlsplit(self.path).path]).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                requests.append((self.command, self.path))
                if self.path != "/api/mcp-query/query" or self.headers.get("Authorization") != "Bearer integration-token":
                    self.send_error(403)
                    return
                query = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.assert_request = query
                payload = json.dumps({"items": [{"id": 1}], "total": 1, "returned": 1, "has_more": False}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "PM_API_BASE_URL": f"http://127.0.0.1:{http.server_port}/api", "PM_API_TOKEN": "integration-token", "PM_MCP_CONFIG": str(Path(directory) / "unused.json"), "NO_PROXY": "127.0.0.1"}
            params = StdioServerParameters(command=sys.executable, args=[str(ENTRY), "serve"], env=env)
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    catalog = await session.list_tools()
                    self.assertEqual({t.name for t in catalog.tools}, set(TOOL_NAMES))
                    self.assertTrue(all(t.annotations.readOnlyHint for t in catalog.tools))
                    for name, args in (("get_connection_status", {}), ("list_machines", {"limit": 1}), ("get_machine_version_detail", {"machine_status_id": 1}), ("get_shipped_major_distribution", {}),
                                       ("get_query_catalog", {}), ("search_project_information", {"keyword": "测试"}),
                                       ("query_project_records", {"source": "wbs_items"}), ("get_project_record", {"source": "wbs_items", "record_id": 1}),
                                       ("read_project_field", {"source": "wbs_items", "record_id": 1, "field": "current_progress"}),
                                       ("get_related_records", {"source": "wbs_plans", "record_id": 1, "related_source": "wbs_items"}),
                                       ("summarize_project_records", {"source": "wbs_items", "group_by": ["status"]}), ("get_issue_analysis", {})):
                        result = await session.call_tool(name, args)
                        self.assertFalse(result.isError)
                        self.assertTrue(result.structuredContent["ok"])
                    invalid = await session.call_tool("get_machine_version_detail", {"machine_status_id": -1})
                    self.assertTrue(invalid.isError)
                    self.assertNotIn("/api/machine-versions/-1", [path for method, path in requests])
            # Windows redirected streams can default to a non-UTF-8 code page.
            missing_token_env = {**env, "PM_API_TOKEN": "", "PYTHONIOENCODING": "cp1252"}
            check = await asyncio.create_subprocess_exec(sys.executable, str(ENTRY), "check", env=missing_token_env,
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            stdout, stderr = await asyncio.wait_for(check.communicate(), timeout=30)
            self.assertEqual(check.returncode, 1)
            self.assertIn("AUTH_REQUIRED", stderr.decode())
            self.assertNotIn("integration-token", stdout.decode() + stderr.decode())
        self.assertTrue(requests)
        self.assertTrue(all(method == "GET" or (method == "POST" and path == "/api/mcp-query/query") for method, path in requests))


if __name__ == "__main__":
    unittest.main()
