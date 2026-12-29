# newProjectManager MCP：全部业务模块查询

OpenCode 启动本机 Python 子进程，通过 MCP stdio 调用工具，连接器访问**项目管理后端的专用查询 API**。后端按已登录账号权限，通过字段白名单查询业务记录；SQLite 查询连接启用 `query_only`，不会补建业务记录、更新统计缓存或触发采集。连接器不直接打开数据库，也不导入后端 main.py。

```text
OpenCode session → MCP stdio → 本机连接器 → 现有 /api → 项目管理系统
```

当前提供 12 个工具，原有 4 个工具保持兼容：

| 工具 | 用途 |
| --- | --- |
| `get_connection_status` | 验证后端地址、登录账号 |
| `list_machines` | 按机台编号、客户、型号、当前版本搜索，支持已发货筛选 |
| `get_machine_version_detail` | 当前版本、升级计划、版本履历、关键问题 |
| `get_shipped_major_distribution` | 已发货机台按大版本统计 |
| `get_query_catalog` | 发现所有模块、数据源；指定 source 获取字段、类型和关联关系 |
| `search_project_information` | 按名称、编号、正文全局搜索，支持模块限定 |
| `query_project_records` | 全部业务记录的筛选、排序和分页 |
| `get_project_record` | 单条记录全部字段预览和关联入口 |
| `read_project_field` | 完整分段读取长富文本、JSON分段、自定义表格和存档正文 |
| `get_related_records` | 沿外键追溯客户/机台、版本树、需求关联、专项和WBS上下级 |
| `summarize_project_records` | 对全部匹配记录进行分组计数、求和、平均、最大/最小值统计 |
| `get_issue_analysis` | 各项目问题单状态、分组/DI/超期、每日趋势、相邻快照新增解决 |

业务目录包含 64 类数据库记录和 2 类补充数据源。管理员可查询 66 类，普通账号不开放操作日志；通知、已读记录和订阅仅返回当前账号有权查看的数据。

| 模块 | 查询内容 |
| --- | --- |
| 客户面 | 客户/别名、机台、发货、升级计划履历、关键问题/事务、硬件清零、关键特性、SOW、License及文件历史、自定义字段和定制需求 |
| 版本/项目 | 项目、路线图阶段、里程碑、大版本、发布版本、B构建、调试版本/诉求/接收人 |
| 迭代 | 年度月度迭代、产品SR、领域SR/AR、开发阶段进展、需求关联 |
| 问题单 | 所有项目最新或指定历史快照明细、人工跟踪、合入版本、分组统计、DI、趋势、采集日志 |
| 专项/攻关 | 元数据、富文本进展、自定义分段/表格、里程碑/阵型JSON、事务工作量、风险、模板 |
| 领域 | 组织领域、当前进展、风险、遗留问题、问题单目标 |
| WBS | 计划、完整任务树、责任人、进度、依赖、进展、问题和风险 |
| 人员/协作 | 人员、组织、项目阵型、干系人、出差与客户支撑、本人通知订阅 |
| 一本通/历史/配置 | 文档及附件目录、修订历史、整页存档、项目名称和业务词表 |

查询完整性：列表返回 `total/returned/has_more`；超过800字符的字段预览明确标记 `_long_fields`，可用 `read_project_field` 分段读完，最大每次20000字符。统计针对整个筛选集合，不是当前分页。附件提供文件名、版本、业务元数据和下载入口；本版不解析 PDF/Word/图片等附件正文。凭据、密码哈希、服务器文件路径及编辑锁不属于开放查询内容。

审计时间（创建/更新/上传等）按系统北京时间显示；不带时区的审计时间筛选也按北京时间解释，带时区的 ISO 时间会转换为数据库 UTC。用户填写的计划日期保持业务日期语义。问题单文件缺失、条数不一致或项目尚未采集时，结果明确标记 `complete=false` 和 `warnings`，不能将缺失解释成零问题。

## 0. 同时更新后端和连接器

全模块工具要求后端包含本次新增的接口：

```text
GET  /api/mcp-query/catalog
POST /api/mcp-query/query
```

先更新项目管理后端代码并重启，再更新本机连接器。**仅更新 ZIP 或数据库到0026，无法让旧后端自动具备全模块接口。** 后端返回 `api_version: 1` 表示支持本查询协议；缺少接口会明确返回 `BACKEND_UPGRADE_REQUIRED`。本次查询功能不新增数据库表和迁移，原有升级流程继续使用。

Nginx 已转发 `/api` 时通常无需额外修改；也不需要新增 MCP 监听端口。发布包 `packages/project-manager-deploy.zip` 包含配套后端，连接器源码位于 `packages/newprojectmanager-mcp.zip`。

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

`check` 使用官方 MCP 客户端**真正启动子进程**完成握手、列工具和查询，不需要先配置大模型。验证连接、机台、版本、全模块目录及几个核心数据源；系统没有机台时单机台详情显示“跳过”。全部成功退出码为0；任一调用失败退出码为1。要逐一检查当前账号能访问的所有数据源，执行：

```powershell
.\.venv\Scripts\python.exe run.py check --all-sources
```

数据源本身缺少快照文件时会显示提示，并在结果中返回 `warnings`；这表示数据完整性问题，不是 MCP 通信失败。

仅本地账号支持交互登录。已有系统 JWT 也可通过 `PM_API_TOKEN` 设置，后端地址使用 `PM_API_BASE_URL`；环境变量优先。不要把 token 发给模型或写入项目文件。SSO token 的获取、刷新由现有登录系统处理，本版不新增 SSO 登录流程。

工具只调用固定的查询接口，专用业务查询 API 在 SQLite 连接层强制只读；现有系统 token 仍保留原系统账号权限，并非新的全站只读凭据。登录会产生系统登录日志。多实例可通过 `PM_MCP_CONFIG` 指向不同的用户私有配置文件；切换地址不会将原配置的 token 自动发送给另一个实例。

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

V2 的服务位于 `mcp.servers.newprojectmanager`；V1 位于 `mcp.newprojectmanager`。V2 已设置 `codemode: false`，方便直接看到全部工具。入口命令使用数组，支持 Windows 路径包含空格。更新连接器后需重连 MCP 或重启桌面版，刷新工具列表。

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

```text
先调用 get_query_catalog 查看专项模块，找到“解决方案验证”专项，查询它完整的当前进展、事务工作量和未关闭风险；长字段请分段读完。
```

```text
查询WBS“机台一调试”的全部层级任务、上下级关系和各任务当前进展，不能只查第一页。
```

```text
查询本月迭代中领域需求的SR/AR编号和开发进展，按领域、责任人、状态统计；计数使用服务端统计工具。
```

```text
列出所有已采集项目的最新问题单情况，按组统计数量和DI；再给我YLS3000的每日存量、新增和解决趋势，标明无法计算的数据。
```

典型调用顺序：`get_query_catalog(module="wbs")` → `get_query_catalog(source="wbs_items")` → `query_project_records(source="wbs_items", filters=[{"field":"plan_id","op":"eq","value":实际ID}])`。自关联树通过 `get_related_records(..., via="parent_id", direction="children")` 查询下级，`direction="parent"` 查询上级。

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
| `BACKEND_UPGRADE_REQUIRED` | 更新配套后端并重启，确认存在 `/api/mcp-query/catalog`；不能只替换连接器 |
| `INVALID_QUERY` | 先查目录确认 source/字段/关联；多条件用 filters，ID使用实际返回值 |
| check 成功但 OpenCode 不连接 | 核对配置版本、绝对路径、运行用户和配置目录；OpenCode 应与 login 使用同一个系统用户 |
| 机台查询较多 | 使用 keyword、offset、limit 分页；返回 total/has_more，超过 2000 字的字段会标明 truncated_fields |

退出本机保存的登录：`<连接器 python> run.py logout`。不触发后端全局登出或撤销其他系统会话。

## 开发验证

新业务功能必须同步适配MCP。开发约定见仓库 [AGENTS.md](../AGENTS.md) 和 [CLAUDE.md](../CLAUDE.md) 的MCP章节。新增/修改模型与字段时更新后端查询目录，非开放内容须登记排除原因；新统计口径、关联或文件/JSON业务信息变化还需同步查询逻辑和行为测试。

在 backend 目录执行 `python mcp_coverage.py` 检查模型/字段覆盖。GitHub CI 会在后端测试前运行，遗漏数据源、新字段、改名/删除字段、无理由或过期排除都会失败。该检查不导入main.py、不启动应用，也不创建数据库。统计口径等没有结构变化的修改仍需人工适配和测试。

```bash
python -m unittest discover -s tests -v
python run.py check --all-sources
```

前者测试鉴权、固定接口、分页和配置保护；后者必须先登录一个运行中的后端。连接器不修改产品部署包，也不要求重新构建前端。

全模块版已用真实 MCP 子进程连接真实 FastAPI 后端，逐一查询全部66类数据源并调用全部12个工具；验证120个WBS子任务、长富文本完整读取、全量工作量统计、问题单DI/新增解决以及 `check --all-sources`。所有查询前后 SQLite 全库逻辑内容一致。自动测试额外覆盖管理员权限、个人通知、禁止任意表/字段/SQL、快照文件路径边界、数据库只读约束及连接池复用。

初版已在 Linux 的 Python 3.11 / 3.12 上通过 11 项连接器测试；通过真实 FastAPI 后端验证 4 个 MCP 工具、版本履历/计划/问题和已发货分布，查询前后 SQLite 全库逻辑内容一致。OpenCode 1.19.6 实际执行 `opencode mcp list` 显示 `newprojectmanager connected`。V1/V2 配置均通过官方配置 schema 校验；V2 未运行实际客户端。未使用大模型验证自然语言回答，Windows 实机和 openEuler 实机验证留待目标环境执行。后续增加的 EDR 回归测试覆盖禁止重命名时首次保存和重复登录更新凭据。

官方参考：[OpenCode MCP 配置](https://opencode.ai/docs/mcp-servers/)、[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。
