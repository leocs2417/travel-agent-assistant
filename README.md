# Travel Agent Assistant

Phase 4.6 PASS。前端核心页面、业务集成和离线端到端验收已通过人工评审。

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


## Phase 4.4 Planning Graph

后端入口为 `app.agent.planning.plan_trip`。调用方传入结构化旅行需求、任务 ID、已配置的模型和 ModelTask、ToolExecutor，可选订阅同步节点事件。模型和地图工具共用 ModelTask 的单调时钟截止点，使用各自预算。Graph 使用任务级内存 State，通过任务上下文在正常结束、取消和异常时清理 MCP 资源。Graph 不直接写入 WorkspaceStore。Phase 4.5 通过 TaskManager 调用该入口。Graph 保持只返回待提交结果，由应用层负责写入。

七个节点依次执行需求标准化、POI 检索、ID 草案、路线天气与建议补齐、时间费用计算、确定性与语义校验，以及按需局部修正。修正最多两轮，按日期保留未受影响的草案，复用可用路线；候选不足时可重新走预算内检索。Prompt 位于 `backend/app/agent/prompts/`。NodeEvent 只提供实际节点状态、计数和稳定错误代码。

金额使用人民币 Decimal，餐饮及市内交通按人天，住宿按房间乘晚数，离线估算假设每房最多两人。门票等无来源价格保持未知，汇总区分已知估算小计和完整总额。硬预算无法验证时阻止交付。住宿建议需要已查验的地址依据；天气只按接口实际日期展示。

在 `backend/` 运行 `uv run --locked pytest -q tests/test_planning.py`。1、3、7 天合成样本分别消耗 3/6、3/17、3/40 次模型/地图调用。首轮正常任务需要 3 次模型调用，有自由文本时多 1 次，两轮修正每轮最多再用 3 次，Phase 5 真实评估的候选预算为每任务最多 10 次模型业务调用，加 2 次由重试和格式修正共享的余量。Token 上限须按任务大小、序列化输入、输出上限、预留开销和供应商 Usage 调整。7 天合成样本三次请求在 Usage 缺失时累计预留 27,563（测试预留开销 100、输出上限 1,024）；代入 Phase 4.3-B 的每次开销 8,192 和输出上限 4,096，同一输入约需 61,055。建议用实测 Usage 校准预留后再定 10～12 次上限下的 Token 配置。比如按每次最大预留 24,000 则 12 次上界为 288,000，仅用于离线预算推导。实际运行环境配置保持原样。复杂 Schema、真实规划质量、硬约束识别、高德候选覆盖率及 Token 预算精度留待 Phase 5 验证。


## Phase 4.5 规划任务接口

使用现有 HttpOnly Cookie 登录。以下路径均在 `/api/v1` 下，通过前端同源代理访问。POST 和 DELETE 必须携带允许的 Origin。

- `POST /agent/plan` 直接接收旅行需求字段（如 `{"city":"大连","departure":"YYYY-MM-DD","days":3}`）。已有正式行程时须同时提交布尔值 `confirm_replace: true`。接受后立即返回 HTTP 202、`task_id` 和 `PENDING`。
- `GET /tasks/{task_id}` 查询状态、阶段、耗时所需的时间戳、调用统计和安全错误。其他用户或旧会话的任务返回 `TASK_NOT_FOUND`。
- `POST /tasks/{task_id}/cancel` 返回取消快照。重复取消已取消的任务仍返回其快照，取消已成功或已失败任务返回 409。执行槽在协程实际退出、资源清理结束后释放，上游请求可能已发送。
- `GET /workspace` 返回 `workspace` 和 `active_task`。首次生成期间前者为 null，后者用于刷新后恢复。替换生成期间仍可读旧行程。兼容已有 `id`、`revision`、`status`、`active_task_id` 字段。活动任务或其清理期间，`DELETE /workspace` 返回 409。
- 规划、工作区及任务接口的错误在 `error` 对象中提供 `code`、`message`、`request_id` 和 `retryable`。已有认证接口仍使用原来的错误格式。

`GET /tasks/{task_id}/events` 返回 `text/event-stream`。首次连接发送 `task_snapshot`；重连携带 `Last-Event-ID`，缓冲覆盖时补发，超窗时发快照。事件 `id` 等于 JSON 中的 `sequence`，心跳注释没有序号。终态结束流，SSE 断开不取消规划。收到成功事件后重新请求 `GET /workspace` 获取已原子提交的行程。

单 Worker 下每账号仅一个执行槽，全局最多两个，满载直接拒绝。默认规划超时 300 秒，心跳 15 秒，单任务最多 100 个事件，终态元数据保留 30 分钟。退出、会话失效、账号变更及工作区过期会使活跃任务失去提交权限并取消。重启清空任务、会话和工作区。配置见 [环境模板](backend/.env.example)。

真实服务配置缺失时，已接纳的任务以 `SERVICE_NOT_CONFIGURED` 终止。默认测试注入合成模型和地图服务。执行 `uv run --locked pytest -q tests/test_task_management.py` 可验证从 REST 到真实 Graph 编排、SSE 和正式工作区的离线链路。


Phase 4.5 收尾复跑 80 项后端测试全部通过。既有本地 Next.js 同源代理验证覆盖 SSE 快照、心跳、取消事件与流结束。生产反代、真实服务端到端规划与已发出供应商请求的撤回能力仍待后续验证。本次收尾真实外部服务调用为 0。

## Phase 4.6-B 前端预览

在 `frontend/` 执行 `TRAVEL_UI_PREVIEW=1 pnpm dev`，打开 `/login?preview=1`、`/plan?preview=1&replace=1` 或 `/workspace?preview=1`。登录预览使用合成输入 `preview / preview`。工作台底部可手动选择合成任务事件、断线及地图状态。预览只在开发模式与显式开关同时开启时渲染。正式页面无自动 Fixture 回退，正式业务链路与地图配置见下节。

## Phase 4.6-C 本地业务联调

正式页面使用同源 `/api/v1` 和后端 HttpOnly Session。启动 FastAPI 时使用开发环境及预置账号，浏览器通过 `http://localhost:3000/login` 访问。登录后从服务端工作区恢复正式行程与活动任务。EventSource 使用浏览器原生重连，成功终态后重新读取正式工作区。真实服务配置与既有预算沿用后端配置，本阶段的离线环境无需凭据。

`cd frontend && pnpm test:e2e` 会启动测试专用 FastAPI 入口，使用临时预置账号。测试实际经过认证、TaskManager、Planning Graph、SSE 和 Workspace，只有模型与 MCP 传输使用合成数据。浏览器地图 SDK 请求由 Playwright 拦截并在本地应答。构建后可执行 `pnpm exec playwright test -c playwright.production.config.ts` 验证生产预览门禁。

高德地图默认关闭。待人工批准许可证、白名单域名、额度及真实验证后，再设置 `AMAP_MAP_ENABLED=1`、构建期 `NEXT_PUBLIC_AMAP_JS_API_KEY` 与仅服务端的 `AMAP_JS_SECURITY_CODE`。本地使用开发域名和同源代理，生产域名需单独登记并通过 HTTPS 部署。本阶段提供 Next.js 同源 `/api/v1/_AMapService` 代理，校验 Session 后仅将显式允许的 SDK 路径发往固定高德上游。采用 `/api/v1` 前缀以匹配后端 Cookie Path。SDK 实际所需路径及正式域名兼容性留待独立真实验证。Web 服务 Key 仍由后端单独管理。 [高德 JS API 安全密钥使用](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)


### Phase 4.6 验收边界与后续验证

- **真实高德地图**保持关闭。启用前需确认高德地图使用许可、开发及生产域名白名单、控制台实际配额，并单独授权验证真实 SDK 加载及所需代理路径。离线验收覆盖固定上游、路径白名单和 Session 校验，以及地图交互与失败降级。
- **SSE** 已通过本机 Next.js 同源代理验证断线重连、`Last-Event-ID` 及活动任务恢复。生产反向代理下的缓冲、超时及重连行为待部署阶段验证。
- **规划质量** 已用实际 Planning Graph 和合成外部传输跑通业务链路。真实模型端到端规划质量留待 Phase 5 评估。
- **前端可访问性及边界** 已验证 1440 × 900、1024 × 768、768 × 1024 和 390 × 844 四种视口，以及键盘选择日期、1 天和 7 天行程、较长的景点名称、地址与旅行建议。375px、横屏、高倍率缩放、完整屏幕阅读器流程、减弱动效与慢网组合，以及超出既有样本的极端数据仍待专项验收。
