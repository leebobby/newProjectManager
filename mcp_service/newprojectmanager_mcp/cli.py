import argparse
import asyncio
from getpass import getpass
import json
import os
from pathlib import Path
import sys

import httpx

from .settings import ConfigurationError, Settings, config_path, normalize_url, save_login


ENTRY = Path(__file__).resolve().parents[1] / "run.py"


def grouped_configuration_errors(exc):
    # anyio wraps errors raised inside MCP client contexts in ExceptionGroup.
    # Only display our own sanitized messages, never arbitrary nested exceptions.
    if isinstance(exc, ConfigurationError):
        return [str(exc)]
    if isinstance(exc, BaseExceptionGroup):
        return [message for child in exc.exceptions for message in grouped_configuration_errors(child)]
    return []


def opencode_config(major: int):
    server = {"type": "local", "command": [sys.executable, str(ENTRY), "serve"]}
    if major == 2:
        server.update(codemode=False, pool=False)
        mcp = {"servers": {"newprojectmanager": server}}
    else:
        server["enabled"] = True
        mcp = {"newprojectmanager": server}
    return {"$schema": "https://opencode.ai/config.json", "mcp": mcp}


def login(args):
    # No password flag/env variable: avoid saving passwords in shell history or agent context.
    base = normalize_url(args.url) if args.url else Settings.load().base_url
    username = args.username or input("系统用户名: ").strip()
    password = getpass("系统密码（不回显）: ")
    if not username or not password:
        raise ConfigurationError("用户名和密码不能为空。")
    try:
        response = httpx.post(base + "/auth/login", json={"username": username, "password": password}, timeout=15, follow_redirects=False)
    except httpx.RequestError:
        raise ConfigurationError("连接失败；请检查后端地址、网络、证书及服务状态。") from None
    if response.status_code in (400, 401):
        raise ConfigurationError("登录失败；核对账号密码。本命令只支持系统本地账号，SSO 账号可通过 PM_API_TOKEN 配置现有系统 token。")
    if response.status_code != 200:
        raise ConfigurationError(f"登录接口返回 HTTP {response.status_code}；请检查后端日志。")
    try:
        body = response.json()
        token = body["access_token"]
        if not isinstance(token, str) or not token.strip():
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ConfigurationError("登录响应不符合预期；请确认地址指向项目管理后端。") from None
    save_login(base, token)
    print(f"登录成功。后端：{base}\n凭据保存在当前用户目录，不写入 OpenCode 配置。")
    if os.environ.get("PM_API_TOKEN"):
        print("注意：当前进程设置了 PM_API_TOKEN，它优先于本次保存的凭据。")


async def smoke(all_sources=False):
    """Real MCP subprocess handshake, discovery, and calls; no LLM required."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from .server import TOOL_NAMES

    params = StdioServerParameters(command=sys.executable, args=[str(ENTRY), "serve"], env=dict(os.environ))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            catalog = await session.list_tools()
            names = {t.name for t in catalog.tools}
            if names != set(TOOL_NAMES):
                raise ConfigurationError("MCP 工具列表与预期不符。")
            print("[通过] MCP 握手与工具发现：" + ", ".join(TOOL_NAMES))

            async def call(name, arguments=None):
                result = await session.call_tool(name, arguments or {})
                if result.isError:
                    # ToolError messages contain sanitized codes, no raw backend body/headers.
                    detail = " ".join(c.text for c in result.content if c.type == "text")
                    raise ConfigurationError(f"{name} 调用失败：{detail}")
                body = result.structuredContent
                if not isinstance(body, dict) or not body.get("ok"):
                    error = (body or {}).get("error", {})
                    raise ConfigurationError(f"{name}：{error.get('code', 'INVALID_RESPONSE')} {error.get('message', '')}")
                return body["data"]

            await call("get_connection_status")
            print("[通过] 后端连接与账号校验")
            machines = await call("list_machines", {"limit": 3})
            print(f"[通过] 机台查询：共 {machines['total']} 台，本次返回 {machines['returned']} 台")
            stats = await call("get_shipped_major_distribution")
            print(f"[通过] 已发货大版本分布：{stats['total']} 台，{len(stats['groups'])} 个分组")
            if machines["items"]:
                await call("get_machine_version_detail", {"machine_status_id": machines["items"][0]["id"], "limit": 3})
                print("[通过] 单机台版本详情")
            else:
                print("[跳过] 当前系统没有机台数据，未调用单机台详情")
            business = await call("get_query_catalog")
            print(f"[通过] 全模块查询接口：{len(business['sources'])} 类可用数据源")
            names = [item["source"] for item in business["sources"]]
            if not all_sources:
                names = [name for name in ("wbs_plans", "specials", "iteration_requirements", "domain_risks", "issue_records") if name in names]
            for source in names:
                data = await call("query_project_records", {"source": source, "limit": 1})
                print(f"[通过] {source}：匹配 {data['total']} 条")
                if data.get("warnings"):
                    print(f"[提示] {source} 存在数据缺失提示，请在查询结果中查看 warnings")
    print("MCP 查询链路已打通。可进入 OpenCode 发起自然语言查询。")


def main(argv=None):
    parser = argparse.ArgumentParser(description="newProjectManager MCP 快速接入（stdio）")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("serve", help="由 MCP 客户端启动；stdout 仅输出协议数据")
    signin = commands.add_parser("login", help="交互登录项目管理系统，保存当前用户连接凭据")
    signin.add_argument("--url", help="现有后端 /api 地址；省略 /api 时自动补全")
    signin.add_argument("--username", help="系统本地账号；省略时交互输入")
    commands.add_parser("logout", help="删除本机保存的连接凭据")
    check = commands.add_parser("check", help="启动真实 MCP 子进程，验证握手、工具和后端查询")
    check.add_argument("--all-sources", action="store_true", help="逐一验证当前账号可见的全部业务数据源")
    configure = commands.add_parser("configure", help="生成独立的 OpenCode 配置，不覆盖已有文件")
    configure.add_argument("--opencode-major", type=int, choices=(1, 2), default=1)
    configure.add_argument("--output", default="opencode.mcp.json")
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "serve"):
            from .server import create_server
            create_server().run(transport="stdio")
        elif args.command == "login":
            login(args)
        elif args.command == "logout":
            config_path().unlink(missing_ok=True)
            print("已删除本机保存的连接凭据；若设置了 PM_API_TOKEN，请同时从环境变量中移除。")
        elif args.command == "check":
            asyncio.run(smoke(args.all_sources))
        elif args.command == "configure":
            # Exclusive create: do not replace a user's working OpenCode config.
            with Path(args.output).open("x", encoding="utf-8") as stream:
                json.dump(opencode_config(args.opencode_major), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            print(f"已生成 {args.output}（OpenCode V{args.opencode_major}）。将其 mcp 配置合并到 OpenCode 的 opencode.json。")
    except (ConfigurationError, OSError) as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Do not emit arbitrary exception reprs: a client error can carry credentials.
        known = grouped_configuration_errors(exc)
        message = "；".join(known) if known else "MCP 进程异常。请先检查依赖、后端连接、运行目录和本机配置。"
        print(f"失败：{message}", file=sys.stderr)
        return 1
    return 0
