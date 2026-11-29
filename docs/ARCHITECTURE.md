# Travel Agent Assistant · 技术架构

状态：V1.0 技术架构基线，评审通过  
依据：[冻结 PRD 与 Phase 2 补充决策](PRD.md) · [Phase 0 报告](../poc/results/report.md) · [实测摘要](../poc/results/summary.json)

## 1. 目标、原则与范围

以单机、模块化单体支撑受控的个人学习与技术研究部署。用户通过表单生成中国境内单城市 1～7 天行程，在工作台查看真实景点、交通估算、地图、天气及预算和旅行建议，仅通过 AI 对话修改。服务端支持多个预置账号、主动取消任务、会话内刷新恢复及单次撤销。账号跨重启保留，其余状态按生命周期清除。

架构决策以本次人工确认为准。文中初始参数是可配置候选值。高德已实测行为与模型待验证项分别标记。Phase 0 仍为 **CONDITIONAL GO**，本阶段没有新增外部调用。

## 2. 选型

- **前端**采用 Next.js App Router、TypeScript、Tailwind CSS、shadcn/ui 与 pnpm。React Hook Form 和 Zod 管理表单交互校验，Zustand 保存当前页面状态和任务游标，Fetch API 获取快照及提交操作，EventSource 接收任务事件。登录和当前工作区以服务端为准；前端临时状态不写入持久浏览器存储。地图使用高德 JS API 2.0。
- **后端**采用 Python、FastAPI、Pydantic、uv 和 pytest。FastAPI 统一同域 REST/SSE 入口，Pydantic 约束边界数据，单进程内存状态降低个人部署复杂度。
- **Agent**采用 LangGraph 编排单 Agent 的两条工作流。模型接入由 OpenAI SDK 封装，初始目标为火山方舟 GLM-5.3-Flash，模型名称可配置。Python MCP SDK 使用高德 Streamable HTTP。模型 ID、方舟兼容性、结构化输出能力及限额待真实验证。
- **前端测试**采用 Vitest 与 Playwright。依赖版本在工程初始化时确定。

## 3. 总体架构

```mermaid
flowchart LR
    B["浏览器"] --> N["Nginx 同域入口"]
    N -->|页面| F["Next.js"]
    N -->|REST 和 SSE| A["FastAPI"]
    A --> S["Service 与 TaskManager"]
    S --> W["会话、工作区、任务内存存储"]
    S --> U["JSON UserStore"]
    C["账号管理 CLI"] --> U
    S --> G["LangGraph 规划与调整"]
    G --> L["模型适配器"]
    G --> T["Domain Tools → Tool Executor → MCP Client"]
    T --> M["高德 MCP"]
    L --> V["火山方舟"]
    N -->|固定地图代理路径| A
    A -->|受控代理| J["高德 JS 服务"]
```

API 接收经鉴权的请求，Service 读取工作区快照并提交任务。TaskManager 运行工作流、记录事件，Service 在通过校验和提交检查后写入工作区。地图渲染与 Agent 任务独立，地图失败时文本行程可用。

## 4. Planning Graph

```mermaid
flowchart TD
    A["normalize_requirements"] --> B["retrieve_pois"]
    B --> C["draft_itinerary"]
    C --> D["enrich_itinerary"]
    D --> E["finalize_itinerary"]
    E --> F["validate_itinerary"]
    F -->|通过| G["返回待提交结果"]
    F -->|可修复且还有预算| H["repair_itinerary"]
    H -->|候选不足| B
    H -->|路线或预算受影响| D
    F -->|严重错误或修复耗尽| I["拒绝交付"]
```

1. `normalize_requirements` 固化基础旅行条件、P0～P3 约束与业务日期。
2. `retrieve_pois` 先搜索和初筛去重，再按 ID 查详情。核对目标城市、有效坐标、地址、名称、ID 及景点匹配，形成已验证集合。
3. `draft_itinerary` 由模型在集合中引用 POI ID，拟定日程和意图。程序从已验证集合填充名称、地址和坐标，拒绝未知 ID。
4. `enrich_itinerary` 获取受需路线及有效日期天气，计算衔接时段，形成区域、美食、费用和风险说明。可用地名依据来自已通过校验的 POI；区域边界未证实，依据不足即降级。
5. `finalize_itinerary` 以结构化结果汇总，金额以人民币和确定性算术汇总，人均与全员区分，未知费用显式标注。
6. `validate_itinerary` 先验证硬约束、POI 准入、日期、重复、时间和交通衔接、预算等确定性规则，再由模型辅助判断体验、偏好和自由文本约束。明确预算上限按硬约束，无法验证时不交付。
7. `repair_itinerary` 根据校验问题局部修正，最多两轮，重新查询必要数据、重新计算并重新校验。自动修正共享原任务预算与截止时间。

## 5. Revision Graph

```mermaid
flowchart TD
    A["识别意图"] -->|QUERY| B["只读回答"]
    A -->|CLARIFY| C["澄清实质歧义"]
    A -->|UNSUPPORTED| D["提示重新创建或说明范围"]
    A -->|MODIFY| E["确定影响日期、约束和路段"]
    E --> F["校验新增 POI，重算受影响路线、时间与预算"]
    F --> G["完整行程校验与有限修正"]
    G -->|通过| H["返回待提交结果"]
    G -->|失败或取消| I["保留行程及撤销快照"]
```

目的地、出发日期、天数和人数保持不可通过对话修改。问答、澄清与不支持的请求可追加有限对话上下文，均不写入行程或撤销快照。修改只重查受影响数据，提交前对完整行程执行校验。模型输出为结构化提议，Service 决定是否提交。

## 6. State 与 Prompt

- **Agent State** 每任务独立，包含规范化约束、候选、已验证 POI、草案、路线及天气结果、校验错误、修正计数和资源预算。运行结束释放任务数据，无持久化 LangGraph Checkpointer。
- **Application State** 由 Store 持有，Workspace 包含当前需求、已生效行程、单次撤销快照、`revision`、当前任务标识与生命周期。任务输入从工作区快照获取，执行只操作独立副本。
- **Conversation Context** 按工作区隔离，初始最近 6 轮，并设 Token 上限。已生效偏好及约束保存在结构化状态，历史截断不得丢弃这些约束。成功重建清除上下文。模型仅接收经许可且任务所需的最少字段。
- Prompt 存于独立 Markdown 文件，通过 Git 追踪版本。指令、用户文本和工具数据分离，工具文本按数据处理。结构化结果经 Pydantic 验证，Prompt 不能授权工具、解除预算或直接写工作区。

模型适配器优先使用已验证的原生结构化输出；不支持时以 Prompt 约束 JSON 输出。两种路径均经过 Pydantic 解析与校验。格式错误可有限修正，耗尽预算则失败。格式修正与行程业务修正分别计数，所有修正及重试共享任务总调用预算与截止时间。方舟目标模型的原生能力仍待验证。

## 7. 工具层与数据契约

Domain Tools 提供四类业务能力；Tool Executor 统一参数、预算、速率、并发、超时、重试、会话与日志；MCP Client 负责初始化、Schema 校验、工具调用和协议解析。只开放明确映射，模型无法调用高德联机工具全集。下列上游名称及参数来自 Phase 0 实际工具清单，参数类型及所需字段以后续契约测试复核。

- `search_pois` → `maps_text_search(keywords, city, citylimit)`。上游仅要求 `keywords`，本应用传目标城市及 `citylimit=true`。实测 `pois` 含 `id/name/address/typecode/photo`，缺城市与坐标，无分页参数。同一任务复用相同搜索。
- `get_poi_detail` → `maps_search_detail(id)`。依据实测 `city/location/id/name/address/type` 做 POI 准入；`location` 解析为经纬度并验证范围。开放时间原文保留不确定性，费用空值不推成零，照片链接不等于已取得展示权。
- `get_route` → `maps_direction_walking(origin, destination)`、`maps_direction_driving(origin, destination)`，或 `maps_direction_transit_integrated(origin, destination, city, cityd)`。坐标序列化为经度、纬度，同城公交传同一规范化城市。适配器兼容实测步行 `route.paths`、驾车 `paths`、公交 `transits` 和数字字符串。归一化为米、秒，沿用 Phase 0 对应官方字段单位；单位或起终点不明时拒绝据此计算。样本未返回可绘连续几何，公交无未来时段参数。
- `get_weather` → `maps_weather(city)`。实测 `forecasts` 含日期及昼夜天气、温度；仅匹配实际返回日期。四天是实测覆盖，实时天气和上游更新时间未证实。

Pydantic 分开定义 `POICandidate`、已验证 POI、路线及天气。归一化数据附来源和本系统查询时间、估算属性和可用字段的不确定性。工具状态区分协议失败、业务失败、空数据及成功，解析时按实际 Schema 处理结构化内容或 JSON 文本。任务内按工具及规范化参数复用结果。MCP Session 由执行层按任务按需打开并关闭，传输错误后按剩余预算有限重建。没有跨用户、跨任务的共享缓存或原始响应留存。

## 8. 账号与临时状态

UserStore 仅持久化 JSON 账号配置和 Argon2id 哈希，路径在发布目录外且访问受限，实际配置不进 Git。CLI 支持新增、查看、禁用、启用、重置密码，查看不展示哈希，密码通过交互式隐藏输入。写入采用进程间互斥和同目录原子替换；服务检测变更并校验后热加载。账号状态或凭据版本改变立即撤销相关会话和工作区，重新启用不恢复旧会话。无效配置拒绝使用，避免继续信任可能已撤销的账号。

SessionStore、WorkspaceStore、TaskStore 为单 Worker 内存存储。每账号最多一个有效 Session、一个 Workspace 和一个运行任务。重新登录轮换会话并清除旧工作区；退出、失效或重启清除临时状态，重启保留账号。访问从服务端会话推导用户归属；不同用户不能访问工作区、任务、事件、对话或撤销。刷新通过 REST 读取现有工作区和任务，过期则引导重新创建。请求入口检查有效期，周期清理只负责回收。

## 9. 并发、取消、提交与撤销

- TaskManager 以 asyncio 接纳任务，按账号与工作区串行，全局容量用并发闸门控制，满载直接拒绝，不排队。创建尚无工作区时也按账号互斥。外部 I/O 在锁外执行。
- 工作区级锁保护接纳、修改、取消、撤销与提交，统一锁顺序。任务记录用户、会话、工作区标识与基线 revision；提交前重新核实账号有效、会话归属、工作区有效期、任务归属及状态和 revision。原子更新内容及任务终态。工作区标识用于区分删除或过期后重新创建的工作区。
- 取消与成功提交竞争同一临界区。取消先赢则阻止提交并尽力中断执行；提交先赢则取消返回冲突。已发外部请求可能无法撤回，仍记入预算，并发槽在执行实际退出后释放。失败、取消和超时保留原行程与撤销快照，退出或重启不允许迟到结果复活业务状态。
- 成功修改保存之前的完整行程、路线、预算、建议、约束和风险提示；撤销在锁内恢复、消耗快照并递增 revision。撤销恢复完整业务快照及结构化旅行约束，保留用户可见聊天记录，并在同一次提交中追加撤销成功系统事件。后续模型以最新结构化行程和约束为准，构造模型上下文时按需过滤失效的历史修改信息，不恢复或重放已撤销的修改。原对话上下文仅在成功创建新行程、退出登录或工作区失效时清除。重建需显式确认，仅在成功后替换并清空旧上下文及撤销；单独清空工作区通过 DELETE 实现，活动任务期间拒绝该操作，退出或过期按生命周期清理。

## 10. REST 与 SSE

统一前缀 `/api/v1`，JSON 契约由 Pydantic 定义。

- **认证** `POST /auth/login`、`POST /auth/logout`、`GET /auth/me`。登录签发服务端 Session 对应的 HttpOnly Cookie。
- **工作区** `GET /workspace` 读取当前账号的工作区快照和活动任务。首次生成期间即使尚无生效行程，也返回活动任务标识，刷新后据此恢复 SSE 订阅，无需持久化浏览器 task_id，`DELETE /workspace` 清空当前状态，`POST /workspace/undo` 执行单次撤销。
- **Agent** `POST /agent/plan` 接收表单及必要的替换确认，`POST /agent/chat` 接收当前工作区 revision 和用户消息。成功接纳均返回 HTTP 202 与 `task_id`。
- **任务** `GET /tasks/{task_id}` 获取任务快照，`GET /tasks/{task_id}/events` 建立 SSE，`POST /tasks/{task_id}/cancel` 取消活动任务。基础健康检查置于 `GET /health`，只暴露服务状态。

统一错误字段为稳定错误码、可展示消息、请求关联 ID 和可重试提示。无效会话返回 401；身份有效但 CSRF 失败返回 403；缺失或非本人任务返回 404；过期 revision、任务冲突返回 409；输入校验失败返回 422；全局忙返回 503。接受后的失败通过同一错误语义进入任务快照和 SSE。

SSE 事件为 `task_snapshot`、`task_started`、`stage_changed`、`task_warning`、`task_succeeded`、`task_failed`、`task_cancelled`，携带任务状态或事件摘要及序号。心跳保持连接，会话失效立即停止推送。

- 首次连接发送当前快照。重连根据 Last-Event-ID 补发缺失事件；缓冲覆盖不足时在同一连接发送最新快照。
- 快照携带已包含的最后事件序号。服务端一致地捕获快照和序号边界，随后发送更高序号事件；客户端以快照替换任务视图，并按序应用尚未处理的事件。
- 已结束任务发送终态快照后关闭。活动连接收到终态事件后也可结束，客户端收到终态后停止自动重连。成功后 GET 工作区读取完整结果。
- GET /tasks/{task_id} 保留为主动查询与异常恢复接口。SSE 断开不等于取消，不推送模型 Token、Prompt、密钥或工具原始响应。

## 11. 异常、降级与资源控制

参数、鉴权、业务错误、空结果、解析错误、请求超时、网络失败、QPS 拒绝和月配额封停分别分类。仅有剩余预算和时限且可恢复时有限重试。月超量封停停止相关调用，提示次月自动恢复；QPS 超出部分被拒绝，按限速和有限重试处理。无付费购买。天气、票价、开放时间和区域证据不足可显式降级；核心 POI、交通或硬约束无法满足则停止交付。结构化调用日志记录关联 ID、工具名、状态、时延、次数和错误类别，省略原始响应、凭据、用户文本及地图详情。

## 12. 工程结构与依赖

轻量 Monorepo 规划为 `frontend/`、`backend/`、`docs/`、`poc/`、`README.md` 和后续 `AGENTS.md`。

- Frontend 使用 `app/` 组织页面。功能目录为 `features/{auth,travel-form,itinerary,map,budget,assistant,task-progress}/`，共享 `components/`、`stores/`、`lib/`、`types/`、`hooks/` 和 `tests/`。
- Backend 按 `api/`、`core/`、`schemas/`、`services/`、`stores/`、`agent/`、`tools/`、`llm/`、`domain/`、`scripts/`、`tests/` 分工。Agent 内按 `graphs/`、`nodes/`、`prompts/`、`validators/`、`state/`、`context/` 组织。
- API 通过 Service 访问业务，禁止直接调模型与 MCP。Service 负责协调和正式提交；Agent 无工作区写权限；Tools 独立于 LangGraph；Domain 独立于 Web 与外部服务；Store 只管状态存取。
- Pydantic Schema 是契约唯一权威；前端类型应与契约同步，Zod 负责输入体验，服务端执行最终校验。初始化随功能创建目录，避免空模块和无职责抽象。

## 13. 测试与评估

- pytest 单元测试覆盖 POI 准入、响应标准化、路线时间、费用及约束校验、预算和超时；Vitest 覆盖表单规则、事件折叠和前端状态转移。
- 集成测试覆盖隔离、配置热加载、会话撤销、首生成和局部修改、失败与取消、原子提交及过期 revision、单次撤销、重启恢复边界与 SSE 回放。取消和提交的竞态以可控同步点重复验证。
- Playwright 验证登录、1 天和 7 天边界、重载恢复、地图/文本联动、发起取消、失败保留及停用账号不可访问。
- 默认使用合成数据、Mock、Fixture 和可控故障。外部契约测试显式开启，使用受许可样本并设调用预算；检验 Schema 漂移、响应包络、数据可用性和模型契约。Agent Evaluation 重点关注每城 10 个有效 POI、硬约束遵从、局部保留、成本和可解释降级；数据集、评分和阈值留待 Phase 5。

## 14. 安全与部署

个人服务器采用 Nginx 同域反代，`/` 转发 Next.js、`/api/` 转发 FastAPI。应用监听回环或受保护网络，FastAPI 单 Worker。HTTPS、HttpOnly、Secure、SameSite Cookie 及变更请求 CSRF 防护同时启用。认证、访问控制和敏感状态响应避免共享缓存。SSE 代理关闭响应缓冲并设置满足心跳的超时。

Web 服务 Key、LLM API Key 和 JS 安全密钥仅在服务端；前端只使用 JS API Key。固定地图代理路径限制认证、允许操作、目标高德主机和请求范围，不提供通用转发。账号配置存放于代码发布目录之外。部署命令、Nginx 配置和运维流程留待 Phase 6。个人研究用途与预置账号访问约束继续适用；高德临时处理与向第三方模型传输真实数据前确认许可，架构设计与模拟数据开发可继续。

## 15. 初始工程参数

以下是待工程验证的可配置起点。

- 高德业务调用上限为首次生成 **80**、单次修改 **20**，关键词搜索每任务最多 **8** 且包含在总额度内。失败、重试和修正均计入。纯问答默认读当前工作区，修改所需外部调用计入修改预算。MCP 单次调用 **15 秒**、可恢复异常重试最多 **1 次**、全局 MCP 并发 **2**；QPS 随实际配额配置。
- 全局 Agent 并发 **2**；首次生成总超时 **300 秒**，修改及对话 **120 秒**。模型使用独立的调用次数、Token、请求超时预算，阈值待验证，重试须计入对应预算。
- Session **24 小时**，Workspace 空闲 **24 小时**且有效期不超过 Session。已结束任务元数据保存 **30 分钟**，状态清理间隔 **5 分钟**，会话或工作区失效时不再提供旧任务访问。
- SSE 心跳 **15 秒**，每任务事件缓冲 **100 条**。临时对话最近 **6 轮**并设 Token 上限。自动修正最多 **2 轮**。
- 上述是应用上限，不代表高德配额。Phase 0 预算累计 **86 / 100**；如继续用该预算，仅余 14 次，必须另行评审后才能扩大真实测试。

单用户每日外部调用、系统每日及月度外部调用，以及模型累计调用均设可配置预算，阈值待真实调用和配额验证。模型累计预算独立计数，配置统计周期。第一版可用进程内计数器辅助限额，重启会丢失计数，无法严格保证跨重启累计配额。平台实际配额及可用保护机制仍需核对。沿用内存架构。

中国境内业务日期及行程时间统一使用 `Asia/Shanghai`，出发日期以北京时间当天校验，天气按目的地当地日期匹配。日志、任务事件及系统时间戳使用 UTC。显式指定时区，避免依赖服务器默认设置。

## 16. 非目标与取舍

单 Worker 和 JSON UserStore 适用于少量预置账号，代价是重启后需重新登录，当前行程和任务也会消失。无需 SQLite、独立数据库、Redis、Celery、复杂队列或持久化业务状态。REST + SSE 足以表达操作与任务进度，暂不引入 WebSocket、微服务或 Kubernetes。采用轻量 Monorepo，不引入 Turborepo 或 Nx。

Agent 由工作流主导，不引入 RAG、Embedding、Rerank、向量数据库、Multi-Agent 或 LangChain 高层 Agent、Chain、Memory 抽象，允许 LangGraph 必需依赖。继续保留 PRD 的业务非目标，包括注册、后台账号管理、历史、长期记忆、分享、导出、预订、具体酒店及餐厅推荐和真实导航。

## 17. 文档差异与待验证事项

- **PRD 同步**。预置账号明确为多账号与 CLI 管理；取消由待定改为支持；加入会话替换、账号变更、重启边界及验收。用户范围仍为受控个人研究部署。恢复仅限有效会话、有效临时状态且获许可的情况。
- **PoC 与实施参数**。PoC 的 20 秒调用超时和总测试预算属于实测配置。V1.0 的 15 秒超时和任务级预算是设计起点，PoC 证据和结果等级原样保留。
- **外部待验证**。确认方舟模型 ID、接口兼容性和结构化输出稳定性，核对高德实际扣量、配额及 QPS。每城 10 个有效 POI、商圈及区域证据、票价及开放时间可靠性、网络和限流模拟均待补证。路线连续几何与未来公交时段未通过验证，本版验收不依赖。
- **实施风险**。单 Worker 重启丢失临时状态；取消不能保证撤回上游请求；模型和 MCP 延迟可能使 7 天任务需要减少候选或提前失败。通过受控并发、取消屏障、超时与预算实验评估风险。
- **授权与部署**。第三方模型传输、临时数据处理及展示许可仍须核对；真实联调与公开展示门槛沿用 PRD。初值、接口和部署方案在后续实施中验证。Phase 2 已完成，等待 Phase 3 指令。
