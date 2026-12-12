# 数据库迁移（Alembic）

本项目从「`create_all` 自动建表 + `migrate.py` 加列」过渡到 Alembic 管理结构变更。
Alembic 负责 `create_all` 做不到的事：**改名 / 删列 / 改类型 / 加约束 / 数据回填**。

> SQLite 不支持原生 ALTER，`env.py` 已开启 `render_as_batch=True`，
> Alembic 会用「建新表 → 拷数据 → 换名」自动完成这些变更。

所有命令都在 `backend/` 目录下执行（先激活 venv）。

## 跨版本升级：旧库缺少新功能的表

旧版本可能还没有 WBS 等新表。更新本次修复后的代码，停止后端，在项目虚拟环境中执行：

```sh
python -m alembic upgrade head
python -m alembic current
```

`upgrade head`（包括 Python API 调用）在有待执行迁移或缺表时，先打印实际数据库路径，
对现有 SQLite 库做完整性检查，用 SQLite backup API 生成
`app.db.before-upgrade-时间戳.bak`（包含 WAL 中已提交的数据），然后补建缺失表，
最后执行 Alembic 的结构与数据迁移。备份失败即停止，不能跳过。
已追平且表齐全时，重复执行不重复生成备份；全新数据库直接建表并迁移。
`current`、`stamp`、`downgrade` 不触发自动修复。现有表的列与数据由各个迁移负责。
命令成功后再启动后端，不需要导入 `main` 或注入示例数据。

独立准备脚本仍保留，适合只想先备份和补表、稍后再迁移的情况：

```sh
python scripts/prepare_database_upgrade.py
```

该脚本不会执行迁移或修改版本号；数据库文件不存在时停止，避免误建空库。

如果已经停在 `0018`，也可以直接执行上述流程继续升级。无需回退已成功的迁移，
也不要用 `alembic stamp head` 跳过剩余的结构与数据迁移。

## 一次性接入（现有库 app.db）

仅对**从未接入 Alembic** 的老库，标记到基线后升级；已经存在迁移版本的库直接
`upgrade head`，不要重新 stamp：

```powershell
cd AIProjectManager\backend
alembic stamp 0001_baseline   # 告诉 Alembic：当前库就是基线状态
alembic upgrade head          # 应用 0001 之后的迁移（如 0002 优先级统一）
```

## 全新部署

直接执行以下命令建表并迁移，再启动后端：

```powershell
alembic upgrade head
```

`main.py` 启动时仍保留幂等建表和自动迁移，兼容既有启动方式。

## 日常：新增一次结构变更

```powershell
# 1. 改 models.py（加表/改列…）
# 2. 自动生成迁移草稿（务必人工检查 SQLite batch 是否正确）
alembic revision --autogenerate -m "说明，如 customer_status 改名 machine_status"
# 3. 检查 versions/ 下新文件，必要时手改
# 4. 应用
alembic upgrade head
```

回滚一格：`alembic downgrade -1`；查看状态：`alembic current` / `alembic history`。

## 与旧机制的关系

- `migrate.py`（`ALTER TABLE ADD COLUMN`）已**冻结**，不要再往 `_ADDITIONS` 加新列；
  新的列/表/约束一律走 Alembic。保留它只为兼容尚未接入 Alembic 的旧库启动。
- `create_all` 仍在 `main.py` 启动时运行（幂等），保证新库/新表可用。
