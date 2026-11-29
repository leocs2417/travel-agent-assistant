# Travel Agent Assistant

Phase 4.3 基线已冻结。人工评审结论为 CONDITIONAL GO，允许按独立指令进入 Phase 4.4 离线开发。前端仍为工程初始化页。

- `frontend/` — Next.js App Router、TypeScript、Tailwind CSS 及测试
- `backend/` — FastAPI、配置管理与测试
- `docs/` — [V1.0 产品需求](docs/PRD.md) 与 [冻结的技术架构](docs/ARCHITECTURE.md)
- `poc/` — [Phase 0 验证报告](poc/results/report.md) 和 [PoC 使用说明](poc/README.md)
- [工程规范与开发计划](AGENTS.md)

## 本地环境

准备 Node.js 20.19+（20.x）或 22.12+、pnpm 9.6.0、Python 3.12 和 uv。前后端锁文件分别为 `frontend/pnpm-lock.yaml` 和 `backend/uv.lock`。后端的 `backend/.python-version` 选用 Python 3.12。若有 uv，可执行 `uv python install 3.12` 准备运行时。需要完全项目本地的工具链时，在仓库根目录执行以下命令。已有 `.tools/` 时，跳过创建和安装步骤，在每个新终端重新导出环境变量。

```sh
python3 -m venv .tools
.tools/bin/python -m pip install uv==0.13.10
export PATH="$PWD/.tools/bin:$PATH"
export UV_PYTHON_INSTALL_DIR="$PWD/.tools/python"
export UV_PYTHON_BIN_DIR="$PWD/.tools/bin"
export UV_CACHE_DIR="$PWD/.tools/cache"
uv python install 3.12
```

已有其他 Python 3.12 链接时，可用 `uv python find --managed-python 3.12` 获取隔离解释器位置，并将结果作为 `uv sync --locked --python` 的参数。无须覆盖系统链接。

从仓库根目录分别执行以下两组命令。环境文件可选，示例值与默认值一致。已有本地配置时直接沿用或按需编辑。根目录 PoC 的 `.env` 由 PoC 独立使用。Phase 0 原始响应与含真实请求参数的摘要均留在本地，Git 基线仅包含 PoC 代码与报告。

### 后端

```sh
cd backend
cp -n .env.example .env
uv sync --locked --python 3.12
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

`http://127.0.0.1:8000/health` 返回 `{"status":"ok"}`。

### 前端

```sh
cd frontend
cp -n .env.example .env.local
pnpm install --frozen-lockfile
pnpm dev
```

打开 `http://localhost:3000`。浏览器请求同源 `/api/health`，Next.js 将其转发至后端 `/health`。未来业务请求 `/api/v1/*` 保留原路径转发。用前端 `BACKEND_ORIGIN` 指定后端地址，修改后重启开发服务；生产构建时须提供对应地址以生成 rewrite。页面按实际响应显示状态，停止后端后刷新可看到不可用状态。

## 质量检查

在 `backend/` 执行：

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy app scripts tests
uv run --locked pytest
```

应用 Python 格式化时执行 `uv run --locked ruff format .`。

在 `frontend/` 执行：

```sh
pnpm lint
pnpm format:check
pnpm typecheck
pnpm test
pnpm build
```

应用前端格式化时执行 `pnpm format`。

Playwright 会启动两个本地服务。先停止占用 3000 和 8000 的开发进程，并确保后端已按上述步骤安装依赖：

```sh
pnpm exec playwright install chromium
pnpm test:e2e
```

已有 Chrome 时，也可用 `PLAYWRIGHT_CHANNEL=chrome pnpm test:e2e`。测试使用本地服务，不消费真实模型或高德额度。


## 认证与账号 CLI

在 `backend/` 中用同一份配置运行应用和 CLI。默认用户文件为 `runtime/users.json`，通过 `TRAVEL_USERS_CONFIG_PATH` 指定，建议使用忽略目录或项目外受保护路径。用户文件应为当前进程用户所有且权限为 `0600`。缺失文件时没有可登录的账号；首次 `add` 可直接创建文件。

```sh
uv run --locked python -m scripts.manage_users add alice
uv run --locked python -m scripts.manage_users list
uv run --locked python -m scripts.manage_users disable alice
uv run --locked python -m scripts.manage_users enable alice
uv run --locked python -m scripts.manage_users reset-password alice
```

用户名统一去除首尾空白并转小写，支持 3～32 个 ASCII 字符，首字符须为字母或数字，后续也允许点、下划线、连字符。密码为 12～1024 个字符，新增和重置需在终端隐藏输入两次。账号改动通过 CLI 执行，版本递增用来撤销旧会话。配置损坏或权限不安全时，认证安全失败。

登录、退出和会话检查分别使用 `POST /api/v1/auth/login`、`POST /api/v1/auth/logout` 和 `GET /api/v1/auth/me`。登录请求 JSON 包含 `username` 与 `password`。工作区接口为 `GET /api/v1/workspace` 和 `DELETE /api/v1/workspace`；未生成正式行程时返回空状态。状态变更请求（包括登录）须携带已配置的同源 Origin。本地默认允许 `http://localhost:3000`，应通过此域名访问开发前端。响应设置 `Cache-Control: no-store`。

会话 Cookie 使用 HttpOnly、SameSite=Lax，路径为 `/api/v1`。复制本地环境模板会明确启用开发配置，允许 HTTP 下关闭 Secure。生产须启用 Secure，并明确设置 HTTPS 入口 Origin；默认环境为 production。启动 Uvicorn 时禁用代理 IP 头，登录限流按直接连接对端计数，反代后同一对端可能共享限额。

默认会话有效 24 小时，工作区空闲有效期 24 小时且不会超过会话，终态任务元数据保留 30 分钟。重新登录会替换同账号会话及旧状态；账号变更、退出和过期会撤销相应会话并清理关联状态。服务重启保留账号文件，清除内存会话、工作区、任务和限流计数。本阶段仅提供任务元数据存储。

## Phase 4.3 工具层

- 普通应用启动与测试不实例化真实外部连接。真实适配器默认关闭，各自需显式启用，并配置密钥、任务级和累计上限。高德还需明确 QPS，方舟模型名称及 HTTPS 端点由配置提供。可选配置见 [后端环境模板](backend/.env.example)。
- 高德业务入口为 `ToolExecutor.task(...)` 上的四类领域工具。按任务惰性连接，核对工具 Schema 后复用会话。模型使用 `ModelClient`，默认 GLM-5.3-Flash 与原生 JSON Schema，所有结构化结果均经严格 Pydantic 校验。JSON Prompt 可显式选择，校验失败不会自动切换模式。已有 `TRAVEL_LLM_NATIVE_SCHEMA_VERIFIED=false` 会覆盖默认策略，可移除该行以采用模型默认值。两者由后续编排传入同一个单调时钟任务截止点，分别计量工具与模型预算。
- 高德业务尝试、MCP 初始化、工具清单请求和缓存命中分别计数。模型 Token 以服务端返回为准；缺失仍显示未知，预算按本地保守预留值计。该预留使用序列化输入字节数、配置的额外开销和输出上限，真实模型分词及额外开销待验证。
- 工具和模型分别使用进程内的用户日、系统日及系统月业务调用计数，按北京时间切换窗口。失败和重试计入调用预算，重启清零。协议统计和应用计数只是本地保护，控制台实际扣量、平台限额及防超支机制待核对。无跨任务数据缓存。
- Phase 4.3-A 模拟验收 PASS，Phase 4.3-B 真实验收 PARTIAL。原生简单 Schema 与高德六项契约通过，JSON Prompt 的 L03 保留 FAIL。普通测试和应用启动均不消耗剩余预算。[真实验证及评审记录](poc/results/phase-4.3-b/report.md)
