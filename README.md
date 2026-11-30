# Travel Agent Assistant

**V1.1 开发冻结（2026-11-30），待人工验收。** 功能开发、架构调整、Prompt 调优及自动化真实业务复验已停止。Phase 4.8-B 结论为 PARTIAL（累计有效证据验收），历史验收证据全部保留于 [验收记录](docs/ACCEPTANCE.md)。真实高德地图验收（原 Phase 4.8-C）转入人工验收，启用方式见下文「人工验收环境」。

当前基线包含登录、行程生成、工作台、AI 对话、局部修改与单次撤销。三个子阶段均通过离线工程验收。

- `frontend/` — Next.js App Router、TypeScript、Tailwind CSS 及测试
- `backend/` — FastAPI、配置管理与测试
- `docs/` — [V1.1 产品需求](docs/PRD.md) 与 [冻结的技术架构](docs/ARCHITECTURE.md)
- `poc/` — [Phase 0 验证报告](poc/results/report.md) 和 [PoC 使用说明](poc/README.md)
- [工程规范与开发计划](AGENTS.md)

## Docker 运行

推荐从仓库根目录执行 `docker compose up -d --build --wait`，访问 `http://localhost:3000/login`。健康检查为 `curl -fsS http://localhost:3000/api/health`。真实模型、高德业务和真实地图默认关闭。账号创建与导入、容器停止、服务器 HTTPS 配置、更新及回滚见 [Docker 部署指南](docs/DEPLOYMENT.md)。

## 本机开发环境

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

会话 Cookie 使用 HttpOnly、SameSite=Lax，路径为 `/`，覆盖业务接口和根级地图代理。复制本地环境模板会明确启用开发配置，允许 HTTP 下关闭 Secure。生产须启用 Secure，并明确设置 HTTPS 入口 Origin；默认环境为 production。启动 Uvicorn 时禁用代理 IP 头，登录限流按直接连接对端计数，反代后同一对端可能共享限额。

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

高德地图默认关闭。待人工批准许可证、白名单域名、额度及真实验证后，再设置 `AMAP_MAP_ENABLED=1`、构建期 `NEXT_PUBLIC_AMAP_JS_API_KEY` 与仅服务端的 `AMAP_JS_SECURITY_CODE`。本地使用开发域名和同源代理，生产域名需单独登记并通过 HTTPS 部署。本阶段提供 Next.js 同源 `/_AMapService` 代理，校验 Session 后仅将显式允许的 SDK 路径发往固定高德上游。根级路径遵循 SDK 对固定前缀的要求。SDK 实际所需路径及正式域名兼容性留待独立真实验证。Web 服务 Key 仍由后端单独管理。 [高德 JS API 安全密钥使用](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)


### Phase 4.6 验收边界与后续验证

- **真实高德地图**保持关闭。启用前需确认高德地图使用许可、开发及生产域名白名单、控制台实际配额，并单独授权验证真实 SDK 加载及所需代理路径。离线验收覆盖固定上游、路径白名单和 Session 校验，以及地图交互与失败降级。
- **SSE** 已通过本机 Next.js 同源代理验证断线重连、`Last-Event-ID` 及活动任务恢复。生产反向代理下的缓冲、超时及重连行为待部署阶段验证。
- **规划质量** 已用实际 Planning Graph 和合成外部传输跑通业务链路。真实模型端到端规划质量留待 Phase 5 评估。
- **前端可访问性及边界** 已验证 1440 × 900、1024 × 768、768 × 1024 和 390 × 844 四种视口，以及键盘选择日期、1 天和 7 天行程、较长的景点名称、地址与旅行建议。375px、横屏、高倍率缩放、完整屏幕阅读器流程、减弱动效与慢网组合，以及超出既有样本的极端数据仍待专项验收。

## Phase 4.7-A Revision Graph 离线验收

`app.agent.revision.revise_trip` 接收正式行程、有效约束、用户消息及可选对话上下文。调用方注入任务预算、共享模型和工具执行器。Graph 只返回答复、待提交候选或结构化失败，不操作 Workspace、撤销快照或对话历史。结构化状态优先于历史文本，模型最多接收最近 6 轮且历史 JSON 不超过 3,000 UTF-8 字节。问答从正式行程确定性渲染，不调用地图工具。

修改先校验日期范围及固定条件，再生成日期补丁。未授权日期保留完整正式数据。新增景点须经检索和详情准入；同方向、端点与交通条件一致的路线可复用。天气按原日期复用，缺失时保持未知。时间和费用复用规划规则，已有分类估算用于重新汇总；全局交通方式变化时，原市内交通成本标为未知。硬上限无法确认时失败。整程通过确定性和语义校验后才返回候选，业务修正最多 2 轮，失败不会返回可提交行程。

在 `backend/` 运行 `uv run --locked pytest -q tests/test_revision.py`。两日合成基线的代表场景如下。工具计数包含搜索、详情和路线请求；路线复用仅统计重算日期内的复用。

- 问答 1 次模型、0 次工具；延长停留 3 次模型、0 次工具、复用 1 段路线。
- 删除 3 次模型、0 次工具；反转顺序 3 次模型、1 次工具。
- 增加或替换 3 次模型、5 次工具；增加复用 1 段原路线，替换重查变更路段。
- 全局软预算调整 3 次模型、0 次工具；一次确定性错误修正 4 次模型、0 次工具。

候选模型预算供后续真实评估使用。问答、澄清及不支持分支只需 1 次模型业务调用；正常修改需 3 次，两轮修正各最多再用 2 次，因此建议为最多 7 次业务调用加 2 次共享重试或格式修正余量。两日合成样本问答计入约 6,870 Token，正常修改计入约 20,320–21,858 Token，一次修正计入约 27,362 Token。这些是 Usage 缺失时的应用侧计数。可用 9 次尝试、每次暂按 16,000 Token 预留，即 144,000 Token 作为评估起点；7 天、大上下文及复杂原生 Schema 须实测校准。工具仍受每任务 20 次、关键词 8 次和 120 秒整体截止时间约束。未调整实际服务配置。

Planning Graph 根据旅行需求生成首次行程或替代行程，并交付解析后的有效约束。Revision Graph 基于当前正式行程和有效约束进行问答或局部调整。TaskManager 在会话与 Workspace revision 复核通过后原子提交候选、对话和撤销状态。

## Phase 4.7-B Chat 与单次撤销

以下地址均位于 `/api/v1`。写请求使用现有同源 Origin 校验和 HttpOnly Session。

- `POST /agent/chat` 接受 `{"message":"第一天能多停留一会吗？","revision":1}`。`message` 去掉首尾空白后为 1–2,000 字符，`revision` 为整数。已认证且正式工作区版本匹配时返回 HTTP 202 和 `task_id`、`status: "PENDING"`。无正式行程返回 404，版本冲突或同账号忙返回 409，全局满载返回 503。意图及修改范围由后端识别。
- `GET /workspace` 保留原响应。正式 `workspace` 新增可展示 `constraints`、`warnings`、`conversation` 和 `can_undo`。对话消息包含 `id`、`role`、`content`、`kind`、`created_at` 和 `revision`。最多保留最近 24 条；模型最多接收最近 6 个有效来回，Graph 再按输入额度截断。撤销快照和供模型使用的上下文筛选标记仅在服务端保留。
- `GET /tasks/{task_id}` 及既有 SSE 事件的 `task_type` 新增 `chat`，继续使用相同事件类型、序号、快照及取消接口。先完成对话或正式行程提交，再发布 `task_succeeded`。收到终态后通过 `GET /workspace` 读取答复或新行程。首次规划仍使用 `generate`。
- `POST /workspace/undo` 接受 `{"revision":2}`，成功返回 HTTP 200 和恢复后的正式 `WorkspaceSnapshot`。无工作区返回 404，版本冲突、仍有执行槽占用或快照已消耗时返回 409。只恢复最近一次成功修改前的完整业务状态，递增当前 revision 并追加撤销系统消息。保留可见对话，并将被撤销版本相关的消息排除出后续模型上下文。执行槽仍被占用时 `can_undo` 为 false；提交时仍由服务端复核。

Planning 成功时保存原始表单与 Graph 解析出的有效约束。Chat 在短临界区读取独立快照，模型或地图调用在锁外执行。提交前复核用户、会话、任务、工作区标识、版本及截止时间。只读意图仅追加对话；成功修改原子更新正式状态、最近一次撤销快照和对话。新规划成功才清理旧对话及撤销快照；失败、取消与超时保留原业务状态。

Chat 与首次规划共用并发限制、执行槽、资源台账及 SSE。Chat 截止时间默认 120 秒，Revision 最多 20 次工具调用及两轮业务修正。模型候选预算 7 次业务调用加 2 次共享余量和 144,000 Token 仍只作为后续评估依据。可在 `backend/` 运行 `uv run --locked pytest -q tests/test_chat_api.py` 验证真实路由、任务管理、Graph、SSE 和撤销的离线链路。前端对话面板已接入 Chat 阶段、发送、撤销及失败提示。

## Phase 4.7-C 工作台行程助手

正式行程顶部可打开「AI 行程助手」，桌面为右侧抽屉，手机为全屏。聊天沿用同源 `POST /api/v1/agent/chat`、任务 SSE 和 `GET /api/v1/workspace`。关闭面板不影响任务；刷新后从工作区重新发现活动任务。临时消息仅在内存中保存，任务终态以正式工作区同步为准。遇到请求结果不明时先刷新状态，前端不会自动重发。单次撤销从工作台或面板发起，使用当前 revision。新版工作区同步到时间轴、地图标记和预算，并尽量保留当前选择。

可在 `frontend/` 运行 `pnpm exec playwright test e2e/chat.spec.ts`。设置 `CHAT_SCREENSHOTS` 为本地目录可保存 1440 × 900 和 390 × 844 截图。测试使用真实 Planning／Revision Graph、FastAPI、Next.js 代理及 SSE，仅替换外部模型、地图工具和浏览器 SDK。实际地图默认继续关闭。


### Phase 4.7 冻结验收与后续验证

- 离线测试基线为后端 pytest 116 项、前端 Vitest 8 项、Playwright 13 项、生产预览门禁 1 项。浏览器验证实际 Planning／Revision Graph、REST、SSE、Workspace 提交和撤销，外部模型、地图工具和浏览器地图 SDK 使用离线替身。
- Phase 5 评估保留真实模型意图识别准确率、复杂结构化输出稳定性、真实规划及局部修改质量、1 至 7 天行程的资源消耗与 Token 预算精度。7 次模型业务调用、2 次共享重试或格式修正余量及 144,000 Token 只作为候选评估参数。
- 真实高德地图继续关闭。POI 候选覆盖率、数据使用许可、实际配额、真实 SDK 加载及所需安全代理路径留待专项验证。
- 生产反代 SSE 待部署前联调。移动端浏览器视口及组合输入事件已离线验收，实体手机软键盘和完整辅助技术流程仍待验证。


## 人工验收环境（V1.1 冻结基线）

开发已冻结，本节描述人工功能验收所需的本地环境。正式业务链路不使用先导门禁、合成行程或预览 Fixture；所有真实模型与地图调用均由人工通过页面操作触发，自动化脚本不主动发起。

### 启动与停止

人工验收真实业务时，先在 `backend/` 导出真实开关与已验证预算（进程级，`.env` 长期文件不改），再启动后端：

```sh
cd backend
export TRAVEL_REAL_LLM_ENABLED=true TRAVEL_REAL_MCP_ENABLED=true \
  TRAVEL_LLM_TASK_CALLS=8 TRAVEL_LLM_TASK_TOKENS=200000 \
  TRAVEL_LLM_MAX_OUTPUT_TOKENS=4096 TRAVEL_LLM_INPUT_RESERVE_TOKENS=8192 \
  TRAVEL_MCP_PLAN_CALLS=24 TRAVEL_MCP_SEARCH_CALLS=4 TRAVEL_MCP_REVISION_CALLS=12
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

后端（离线模式，不导出上述变量直接启动）：

```sh
cd backend
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

前端（`frontend/`）：

```sh
pnpm dev        # http://localhost:3000
# 停止：Ctrl+C；后台启动时 kill 对应进程
```

访问 `http://localhost:3000/login` 登录后进入规划页。账号通过 `backend/` 中的账号 CLI 管理（见上文「认证与账号 CLI」）。

### 真实服务开关与预算

- `backend/.env` 中 `TRAVEL_REAL_LLM_ENABLED` 与 `TRAVEL_REAL_MCP_ENABLED` 当前为 `false`（离线模式）。人工验收真实业务时改为 `true` 并重启后端；改动前请确认方舟与高德 Key 有效、预算配置符合预期（现有默认值见 [环境模板](backend/.env.example)，模型为 `doubao-seed-2.0-mini`，端点为方舟 Agent Plan `/api/plan/v3`）。
- **已知供应商风险**：方舟 Agent Plan 端点与原生 JSON Schema、关闭思考的组合支持未获供应商确认，历史真实运行出现过一次根因未明的 HTTP 400（详见验收记录）。若页面操作触发失败，任务会以稳定错误码终止并保留脱敏事件，可直接反馈。
- 真实调用计费与配额以供应商控制台为准，本地计数仅为保护性预算。

### 真实高德地图（待人工验收）

地图默认关闭，正式行程显示文本占位。启用需人工确认高德 JS API 使用许可、域名白名单与配额后，在 `frontend/` 环境中设置 `AMAP_MAP_ENABLED=1`、构建期 `NEXT_PUBLIC_AMAP_JS_API_KEY` 与仅服务端的 `AMAP_JS_SECURITY_CODE`，再重启前端。后端无需签发任何许可（无先导门禁时 `map_sdk_allowed` 自动放行）。SDK 请求经同源安全代理转发，仅允许两条白名单路径，安全密钥在响应中被脱敏。启用方式与验收项详见 [验收记录](docs/ACCEPTANCE.md) Phase 4.8-C 方案。

### 验收范围提示

- 已通过累计真实验收：登录/退出、首次规划、行程问答、延长停留、工作区状态。
- 待人工重点验收：明确指定景点替换、单次撤销、完整修改链路、真实地图交互。
- 行程质量已知边界：营业时间未核实、门票与总价可能未知、交通占比可能偏高（数据源限制，非缺陷）。
