# newProjectManager MCP：先打通流程

这是独立运行的最小 MCP 连接器。OpenCode 启动本机 Python 子进程，通过 MCP stdio 调用工具，连接器再访问**已经运行的项目管理后端 HTTP API**。无需新增页面、改 Nginx、开 MCP 端口或升级数据库；不直接打开 SQLite，也不导入后端 main.py。

```text
OpenCode session → MCP stdio → 本机连接器 → 现有 /api → 项目管理系统
```

第一版提供 4 个工具：

| 工具 | 用途 |
| --- | --- |
| `get_connection_status` | 验证后端地址、登录账号 |
| `list_machines` | 按机台编号、客户、型号、当前版本搜索，支持已发货筛选 |
| `get_machine_version_detail` | 当前版本、升级计划、版本履历、关键问题 |
| `get_shipped_major_distribution` | 已发货机台按大版本统计 |

目标先验证“连得上、工具可见、能返回真实系统数据”。问题单、WBS、专项、迭代、领域等工具还未接入，本版不宣称覆盖整个系统。

## 1. 在运行 OpenCode 的电脑安装连接器

连接器与后端可以不在同一台电脑。需要 Python 3.11 或更新版本；使用**独立虚拟环境**，不要往后端 venv 安装 MCP 依赖。将源码中的 `mcp_service` 目录放到本机，下面命令均在此目录执行。

Windows 11 PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors-codeartsx-cn-southwest-2.sicarrier.com/pypi/simple
```

如果本机只有 Python 3.12，可把第一条的 `-3.11` 改为 `-3.12`。不需要激活虚拟环境，也无需修改 PowerShell 执行策略。

Linux / openEuler 22.03 SP3：

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -i https://mirrors-codeartsx-cn-southwest-2.sicarrier.com/pypi/simple
```

若内网镜像尚无 `mcp==1.29.0`，需先同步该包及依赖。也可以在**相同操作系统、CPU 架构和 Python 版本**的联网机器执行 `python -m pip download -r requirements.txt -d wheelhouse`，将 wheelhouse 带入内网后安装：

```text
<连接器虚拟环境的 python> -m pip install --no-index --find-links <wheelhouse路径> -r requirements.txt
```

证书错误应安装内网 CA 或设置 `PIP_CERT`、`SSL_CERT_FILE`，不需要关闭 TLS 校验。

## 2. 登录现有系统并自检

Windows：

```powershell
.\.venv\Scripts\python.exe .\run.py login --url "http://你的服务器/api"
.\.venv\Scripts\python.exe .\run.py check
```

Linux：

```bash
.venv/bin/python run.py login --url "http://你的服务器/api"
.venv/bin/python run.py check
```

地址与现有系统对应：经 Nginx 访问时填 `https://域名/api` 或 `http://IP/api`；直接访问后端时可以填 `http://IP:8000/api`。多实例部署使用各自域名或端口。电脑必须能访问该地址。登录会向该地址发送密码，跨不可信网络应使用 HTTPS。

按提示输入系统账号、密码（密码不回显）。凭据保存在当前用户的 `~/.newprojectmanager-mcp/connection.json`，不写进仓库或 OpenCode 配置。POSIX 文件权限为 0600；Windows 沿用用户目录的 ACL，请勿放在共享目录。账号的现有登录有效期到期后重新执行 login，并在 OpenCode 中重连 MCP。

保存凭据采用直接打开配置文件并写入的方式，兼容 Windows 企业 EDR 拦截临时文件重命名/替换的环境；不再使用 `os.replace` 原子替换。POSIX 仍保留文件权限 0600。

入口脚本统一以 UTF-8 输出，避免 Windows PowerShell / PyCharm 重定向输出采用旧代码页时，中文自检信息触发编码错误。

`check` 使用官方 MCP 客户端**真正启动子进程**完成握手、列工具和查询，不需要先配置大模型。预期会显示 MCP 握手、账号校验、机台查询、已发货统计、单机台详情通过；系统没有机台时详情显示“跳过”。全部成功退出码为 0；任一失败退出码为 1。

仅本地账号支持交互登录。已有系统 JWT 也可通过 `PM_API_TOKEN` 设置，后端地址使用 `PM_API_BASE_URL`；环境变量优先。不要把 token 发给模型或写入项目文件。SSO token 的获取、刷新由现有登录系统处理，本版不新增 SSO 登录流程。

本版只注册查询工具，使用的是现有系统登录凭据，**并非新增了后端强制只读权限**。登录会产生系统登录日志；4 个查询工具只调用固定的查询接口。不要共享凭据。多实例可通过 `PM_MCP_CONFIG` 指向不同的用户私有配置文件；切换地址不会将原配置的 token 自动发送给另一个实例。

## 3. 让 OpenCode 连接

先执行 `opencode --version` 确认版本。以下使用 V1；V2 将 `--opencode-major 1` 改成 `--opencode-major 2`，配置结构会自动切换。命令不指定版本时默认 V1。

Windows：

```powershell
.\.venv\Scripts\python.exe .\run.py configure --opencode-major 1
```

Linux：

```bash
.venv/bin/python run.py configure --opencode-major 1
```

生成 `opencode.mcp.json`，包含本机 Python 和入口脚本的**真实绝对路径**。未有 OpenCode 配置时，将其复制为你的 OpenCode 工作目录中的 `opencode.json`；已经有配置时，只合并其 `mcp` 部分，保留模型和其他配置。不覆盖已有文件。**如果移动了连接器目录，需要重新生成路径。**

V2 的服务位于 `mcp.servers.newprojectmanager`；V1 位于 `mcp.newprojectmanager`。V2 已设置 `codemode: false`，方便直接看到这 4 个工具。入口命令使用数组，支持 Windows 路径包含空格。

在包含 OpenCode 配置的目录执行：

```bash
opencode mcp list
opencode
```

应看到 `newprojectmanager` 已连接。在新建的 session 中发送：

```text
请使用 newprojectmanager 的 get_connection_status 工具检查连接，然后用 list_machines 查询前 5 台机台，列出机台编号、客户、当前版本和是否已发货。
```

再试：

```text
请调用 get_shipped_major_distribution，告诉我已发货机台的大版本分布。
```

```text
先用 list_machines 搜索“华东”，再使用返回的 id 调用 get_machine_version_detail，列出该机台的升级计划和关键问题。
```

**自然语言查询还需要 OpenCode 自己已配置可用的模型。** `check` 通过证明 MCP→后端链路可用；模型是否调用工具及生成回答，需要在你的 OpenCode session 中验证。手工直接运行 `run.py serve` 时等待输入是正常现象，stdio 服务由客户端启动，不会显示聊天页面。

## 排查

| 现象 | 检查方法 |
| --- | --- |
| `ModuleNotFoundError: mcp` | 使用连接器 `.venv` 的 Python 安装依赖和执行命令 |
| `BACKEND_UNREACHABLE` | 检查 URL、后端健康状态、网络与证书；先访问 `/api/health` |
| `AUTH_REQUIRED` | 重新 login，然后重连 MCP；旧的 PM_API_TOKEN 会优先，需要同步更新或移除 |
| `TOKEN_SERVER_MISMATCH` | 改了后端地址，需针对新地址重新 login |
| `NOT_FOUND` | 核对机台 id、`/api` 路径和后端版本 |
| `INVALID_RESPONSE` | 地址可能指向前端 HTML 页面；核对 Nginx `/api` 转发 |
| `BACKEND_VERSION_TOO_OLD` | 升级到支持机台版本履历、已发货和大版本分布的系统版本；连接器不执行迁移 |
| check 成功但 OpenCode 不连接 | 核对配置版本、绝对路径、运行用户和配置目录；OpenCode 应与 login 使用同一个系统用户 |
| 机台查询较多 | 使用 keyword、offset、limit 分页；返回 total/has_more，超过 2000 字的字段会标明 truncated_fields |

退出本机保存的登录：`<连接器 python> run.py logout`。不触发后端全局登出或撤销其他系统会话。

## 开发验证

```bash
python -m unittest discover -s tests -v
python run.py check
```

前者测试鉴权、固定接口、分页和配置保护；后者必须先登录一个运行中的后端。连接器不修改产品部署包，也不要求重新构建前端。

初版已在 Linux 的 Python 3.11 / 3.12 上通过 11 项连接器测试；通过真实 FastAPI 后端验证 4 个 MCP 工具、版本履历/计划/问题和已发货分布，查询前后 SQLite 全库逻辑内容一致。OpenCode 1.19.6 实际执行 `opencode mcp list` 显示 `newprojectmanager connected`。V1/V2 配置均通过官方配置 schema 校验；V2 未运行实际客户端。未使用大模型验证自然语言回答，Windows 实机和 openEuler 实机验证留待目标环境执行。后续增加的 EDR 回归测试覆盖禁止重命名时首次保存和重复登录更新凭据。

官方参考：[OpenCode MCP 配置](https://opencode.ai/docs/mcp-servers/)、[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。
