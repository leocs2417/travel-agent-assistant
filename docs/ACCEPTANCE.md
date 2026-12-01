# Phase 4.8-A 最终工程审查与真实运行准备

基线：本地 main 3a75f5c，审查分支 chore/final-acceptance。审查前工作区干净。依据 [冻结 PRD](PRD.md)、[冻结架构](ARCHITECTURE.md)及 [UI 设计](UI-DESIGN.md)。

**真实业务暂不具备启动条件。** 本轮做离线回归、静态审查及公开官方资料核对。真实 LLM、高德业务、MCP 协议和地图 SDK 初始化均为 **0 次**，未改动实际服务配置。

## 1. PRD 验收矩阵

PASS 表示所列范围证据充分，PARTIAL 表示仅部分场景、合成或独立契约通过，FAIL 表示有明确缺陷，NOT VERIFIED 表示无验证。真实服务证据仅限历史 [Phase 0](../poc/results/report.md) 与 [Phase 4.3-B](../poc/results/phase-4.3-b/report.md)。

证据定位：[认证](../backend/tests/test_auth.py) · [账号与 CLI](../backend/tests/test_users.py) · [状态](../backend/tests/test_state.py) · [规划](../backend/tests/test_planning.py) · [修改](../backend/tests/test_revision.py) · [Chat 与 Undo](../backend/tests/test_chat_api.py) · [任务与 SSE](../backend/tests/test_task_management.py) · [地图工具](../backend/tests/test_mcp_tools.py) · [LLM](../backend/tests/test_llm_client.py) · [资源](../backend/tests/test_tool_resources.py) · [线级护栏](../backend/tests/test_contract_budget.py) · [表单](../frontend/tests/plan.test.ts) · [代理](../frontend/tests/map-proxy.test.ts) · [生成 E2E](../frontend/e2e/business.spec.ts) · [Chat E2E](../frontend/e2e/chat.spec.ts) · [交互预览](../frontend/e2e/preview.spec.ts) · [生产预览隔离](../frontend/e2e-production/preview.spec.ts)。

| 需求 | 实现位置 | 测试及实际结果 | 状态 | 遗留 |
| --- | --- | --- | --- | --- |
| AUTH-01 | auth.py、main.py、session-page.tsx | 认证与生成 E2E：登录、错误密码、限频、退出、失效、拒绝未认证 | PASS | 生产域名和反代待测 |
| AUTH-02 | users.py、manage_users.py、state.py | 账号、状态、任务及 Chat：原子配置、禁用改密、会话轮换和跨用户隔离 | PASS | 本地实际账号文件缺失 |
| FORM-01 | travel-form/schema.ts、domain/planning.py、task_api.py | 表单及规划：日期、默认值、数值和天数校验 | PASS | 行政区划定版更新见 AC-02 |
| PLAN-01 | agent/planning.py、tools/models.py | 规划与工具离线通过，历史有独立工具契约 | PARTIAL | 真实端到端及候选覆盖 |
| PLAN-02 | domain/planning.py、workspace.tsx | 规划及 E2E：时间轴、路线、估算、未知费用；补上软预算超限提示 | PARTIAL | 真实费用与建议质量 |
| PLAN-03 | task_manager.py、task_api.py、use-task-stream.ts | 任务与 E2E：节点、重放、取消、刷新、失败保留 | PASS | 生产反代待测 |
| VIEW-01 | workspace.tsx、amap-view.tsx、Next.js 地图代理 | SDK 替身验证联动、序号、失败降级，Phase 0 有真实 PoC | PARTIAL | 正式 SDK、代理路径及真实联动 |
| EDIT-01 | agent/revision.py、chat-drawer.tsx | 四意图、范围、数据复用与修改 E2E 离线通过 | PARTIAL | 真实意图及修改质量 |
| EDIT-02 | task_manager.py、state.py、task_api.py | Chat 与任务：原子提交、失败保留、单次撤销 | PASS | 真实会话另验 |
| EDIT-03 | state.py、session-page.tsx | 状态、任务与 E2E：刷新、替换、失效、重启清理 | PASS | 生产部署另验 |
| EDIT-04 | task_manager.py、plan-form.tsx、chat-drawer.tsx | 并发及 E2E：前端禁用、后端拒绝、迟到不写入 | PASS | 单 Worker 前提 |
| CHECK-01 | domain/planning.py、opening.py、两条 Graph | 重叠、重复、路线缺失、日期、已知营业冲突与限次修正 | PASS | 真实详情字段覆盖率待测 |
| CHECK-02 | domain/planning.py、agent/revision.py | 规划/修改验证固定条件、禁令及硬预算未知时阻断 | PARTIAL | 真实自由文本和软硬冲突需评估 |
| DATA-01 | tools/models.py、两条 Graph | 准入验证 ID、城市、地址及坐标，有历史详情契约 | PARTIAL | 同名附属点、每城 10 个完整 POI |
| DATA-02 | tools/models.py、workspace.tsx、amap-view.tsx | 三类路线有历史样本，单位、序号和联动离线通过 | PARTIAL | 正式地图及交通耗时 |
| DATA-03 | tools/models.py、domain/planning.py | 日期匹配、预报缺失、票价未知离线验证 | PARTIAL | 可靠营业时间及实际预报新鲜度 |
| DATA-04 | agent/planning.py、workspace.tsx | 验证地址锚点、建议缺失及菜品展示 | PARTIAL | 真实区域及美食建议质量 |
| SEC-01 | auth.py、main.py、llm/client.py、地图代理 | Cookie、Origin、限频、客户端构建扫描通过 | PARTIAL | 生产 HTTPS、反代日志和实代理 |
| SEC-02 | state.py、stores.ts、preview.ts | 内存状态、无历史与生产 Fixture 门禁 | PARTIAL | 临时处理及第三方传输许可 |
| COST-01 | tool_resources.py、tools/executor.py、llm/client.py | 次数、重试、分组熔断与超时离线验证 | PARTIAL | 实际配额、线级计数与月额度提示 |
| REL-01 | task_manager.py、task-progress.tsx | 故障、取消、超时与降级保护验证 | PARTIAL | 部分规划错误界面仍使用通用提示 |

| 验收项 | 实现与对应测试 | 结果与遗留 | 状态 |
| --- | --- | --- | --- |
| AC-01 | auth.py；认证、生成 E2E、产物审计 | 登录、错误密码、未认证拦截及产物脱敏通过，生产日志另验 | PASS |
| AC-02 | schema.ts、TravelRequirements、共享行政区划数据；表单、领域及 API 测试 | 大陆建制市及州、盟、地区校验与归一化，非法组合和歧义在检索前被拒绝 | PASS |
| AC-03 | planning.py；test_complete_graph、生成 E2E | 三日结构和故障重试离线通过，真实端到端待测 | PARTIAL |
| AC-04 | valid_poi、retrieve_pois、poi；地图工具及规划 | 缺字段、异地、错误 ID 有证据；真实同名、附属点样本不足 | PARTIAL |
| AC-05 | 地图组件、工作台；E2E、Phase 0 T10 | 替身联动及 PoC 真地图有证据，正式 SDK 和视野待测 | PARTIAL |
| AC-06 | 天气解析、预算、建议；工具、规划测试 | 日期匹配、缺失、未知项降级，真实天气及区域建议待补证 | PARTIAL |
| AC-07 | budget_for、itinerary_issues、workspace.tsx；规划、生成 E2E | 人均与全员估算、未知标识、硬上限阻断及软目标超限提示离线通过，真实费用精度单列 | PASS |
| AC-08 | revision.py；修改测试、Chat E2E | 首次生成后添加、删除、替换、调整时间与范围离线通过，联合真实链路待验 | PARTIAL |
| AC-09 | Chat API、Undo、TaskManager；Chat 及浏览器测试 | 问答和澄清原行程不变，修改提交、失败保护和单次撤销通过 | PASS |
| AC-10 | itinerary_issues、opening.py；Planning/Revision Graph 回归 | 可信营业时段冲突进入两轮修正，未解决则失败，未知则展示提示 | PASS |
| AC-11 | 模型与工具适配、TaskManager、工作台；资源与 E2E | 限额、防伪和降级离线通过，恢复提示、平台计数及线级上限待确认 | PARTIAL |
| AC-12 | state.py、stores.ts、preview.ts；状态、生产门禁、构建审计 | 当前无公开真实演示、运行时原始旅行数据未持久化，本轮没有真实数据传输给模型 | PASS |
| AC-13 | Workspace 生命周期；状态、任务、生成与 Chat E2E | 刷新、替换确认、成功清空、失效清理通过 | PASS |
| AC-14 | 约束优先级；规划与修改的硬预算用例 | 禁令及硬上限无法验证时阻断；真实模型取舍表达待测 | PARTIAL |
| AC-15 | 前端禁用及 TaskManager；接纳、Chat、生成 E2E | 界面阻止及 API 直接请求 409，任务清理前继续占槽 | PASS |
| AC-16 | Planning 日期与工作台；test_complete_graph、生成 E2E | 合成 1 和 7 日完成，真实资源消耗单列 | PASS |
| AC-17 | TTL、Session、任务提交；状态、任务、Chat | 过期后无法恢复，迟到提交被拒绝 | PASS |
| AC-18 | UserStore、CLI；认证、账号、状态与 Chat | 多账号、禁用、改密、轮换和重启验证通过 | PASS |
| AC-19 | TaskManager、SSE；任务、Chat 及两个业务 E2E | 规划替换及修改取消保留原状态，已提交结果不能取消反转 | PASS |

## 2. 架构、安全与可靠性

- 两条 LangGraph 接受任务输入并返回候选或失败，复用 domain/planning.py 的 POI、行程、交通与预算规则。Graph 不引用 Workspace 或 API，服务层复核账号、会话、任务、revision 与截止时间后提交。Agent 外部 I/O 在锁外。
- 实现用单个应用锁串行化短临界区，冻结架构描述为工作区级锁。保留现实现。FastAPI 单 Worker，账号一个执行槽、全局两个，跨用户不可读；取消协程退出才释放。事件缓冲每任务 100 条，终态保留 30 分钟，TTL 回收会话及工作区，对话 24 条、模型最多 6 轮且历史 JSON 不超过 3,000 字节。终态任务没有独立于 TTL 与并发控制的全局对象数上限。
- UserStore 以 Argon2id 保存密码哈希，校验文件权限，CLI 避免明文输出并原子写入。登录使用假哈希路径和直接连接端限频。生产 Cookie 强制 Secure，另有 HttpOnly、SameSite=Lax；写操作校验 Origin。退出、过期、账号或凭据版本变化会撤销旧 Session。本机开发 Cookie 不设 Secure。Nginx TLS、可信来源、代理 IP 与共享限频是 Phase 6 待确认项。
- 模型输出经 Pydantic 校验，React 将回复渲染为文本。用户输入和工具文本仍可影响模型的语义判断，故依赖工具白名单、预算、确定性规则及提交校验约束。真实模型提示注入抗性 **NOT VERIFIED**。日志采用调用类别、耗时、状态、次数和安全错误码；SDK 传输日志受限。无业务原始响应或提示内容的常规持久化。生产预览门禁覆盖开发 Fixture 隔离。
- 冻结图中的地图代理归属 FastAPI，实际是 Next.js 的固定端点，转发前通过 FastAPI 校验 Session。生产按路径分流时必须覆盖普通 /api/ 规则，或另经批准修改。生产反代 SSE 缓冲、回放、心跳超时及 Secure Cookie 传递均 **NOT VERIFIED**。

## 3. 实际配置与调用账本

从本机当前进程环境和运行时 dotenv 加载逻辑读取。仅列脱敏摘要。控制台额度和实际计费不可由本地配置推定。

| 模块 | 生效配置 | 判定 |
| --- | --- | --- |
| LLM 连接 | 火山方舟，HTTPS，主机 ark.cn-beijing.volces.com，glm-5.3-flash，Key 有值，真实开关关闭 | 未访问控制台 |
| LLM 结构化 | Native Schema 显式 false，实际为 JSON Prompt | Phase 4.3-B 简单原生 Schema 通过，JSON Prompt L03 失败；现配置偏离历史已验证首选 |
| LLM 预算 | 90 秒，请求最大输出 4,096，额外输入预留 8,192；任务 3 次、36,864 Token；请求重试 1，格式修正 1；用户日／系统日／系统月 100／200／2,000 | 任务两项仍为 Phase 4.3-B 配额 |
| MCP 连接 | HTTPS 固定 mcp.amap.com 的 /mcp，服务端 Web 服务 Key 有值，真实开关关闭 | 正式工具仅 maps_text_search、maps_search_detail、maps_direction_walking、maps_direction_driving、maps_direction_transit_integrated、maps_weather，与历史公开清单有明确区分。 [官方接入说明](https://lbs.amap.com/api/mcp-server/gettingstarted) |
| MCP 预算 | 单次 15 秒，规划 80，修改 20，关键词搜索 8，QPS 1，并发 2，重试 1；用户日／系统日／系统月 100／200／1,000 | 本地预算，失败尝试和重试计入 |
| 高德 JS API | Next.js 有效环境没有公开 JS Key 或服务端 Security Code，启用开关关闭。历史 PoC 根目录材料不自动注入 Next.js | 地图专项独立批准 |
| 应用 | development、localhost:3000、本地非 Secure Cookie、当前用户文件不存在；规划 300 秒、对话 120 秒、全局并发 2 | 真实先导需先准备预置账号；生产 HTTPS、域名、访问控制和配置文件位置另验 |

正式代理在 SDK 前设置 serviceHost，含固定 _AMapService 后缀，路径仅允许 v3/log/init 到 restapi.amap.com 与 v4/map/styles 到 webapi.amap.com。先鉴权，再覆盖上游 Key 和 jscode；拒绝跳转及 HTML，加上安全响应头。官方示例包括通用 REST 路径和可选自定义样式。本应用白名单更窄，带 /api/v1 的前缀组合与实际 SDK 所需路径未实测。核对控制台 JS 域名与本地/生产域名，SDK 资源和瓦片另计。 [高德 JS API 安全密钥说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)

| 来源 | 应用侧记录 | 协议及供应商区别 |
| --- | --- | --- |
| Phase 0 | 配置诊断 30，正常 MCP 业务 54，地图初始化 2。历史混合口径 86/100 | T01 记录初始化及工具清单，历史 GET、通知与 DELETE 未统一计数 |
| Phase 4.3-B | LLM HTTP 3，供应商返回 Usage 949；MCP 业务 6，地图初始化 0 | 初始化 1、工具清单 1、通知 1、GET 0、DELETE 0。客户端退出，未观察到远端 DELETE |
| 历史相同口径合计 | 86 + 6 = 92/100 | 余 8 次不构成 4.8-B 授权。各 API 实际扣量、账户余额、免费期、QPS 及自动扣费均待核对 |

MCP Session 惰性初始化、任务内复用、网络类故障可重连，任务结束清缓存和关闭客户端。正式服务的普通模式沿用既有资源治理。专项模式通过正式客户端 HTTP 请求钩子限制 SDK 隐式协议请求，详见第 7 节。公开计费说明与超限 FAQ 的适用条件不同，对当前账号应以控制台及实际开通设置为准。 [官方计费说明](https://lbs.amap.com/pages/base_service_price) · [官方超限 FAQ](https://lbs.amap.com/faq/quota-key/key/41207)

## 4. 高德数据与真实运行前置条件

1. 服务端解析搜索候选及详情原始响应，经 ID、城市、地址及坐标准入后进入任务内 POI 池。Tool Executor 在任务内缓存成功的标准化数据，结束后清空，正常业务不存原始响应。
2. **发往方舟的地图派生字段**：Planning 草案与建议含核验 POI ID、名称、地址和经纬度；Planning 校验含完整标准化行程，包含 POI 字段、路线端点/耗时/距离/查询时间及逐日天气。Revision 分类含现有景点 ID、名称、安排时间与对话切片，提案附已核验候选 ID 和名称，最后复验含完整候选行程。同一工作区对话也可能引用已有路线和地名。未直接传钥匙或原始接口响应。
3. 正式行程与一次撤销快照仅在服务端内存，认证后由 Workspace API 返回浏览器。地图用已验证坐标，SSE 仅用任务事件摘要，日志限时延、计数及安全错误类别。历史 PoC 材料与正式运行隔离，真实新证据须按许可脱敏保存。
4. 首次真实运行前需明确确认高德临时处理、缓存、展示及向方舟传输上述字段的授权，并验证实际方舟端点的日志投递、回流及留存设置。如许可仅覆盖更少字段，先审批数据投影改动，再验证。个人学习用途不能替代授权。 [高德服务协议](https://lbs.amap.com/pages/terms/) · [高德技术服务许可](https://lbs.amap.com/pages/authorization/) · [方舟平台专用条款](https://docs.volcengine.com/docs/ark/volcengine-ark-platform-terms?lang=zh) · [方舟日志投递](https://docs.volcengine.com/docs/ark/log-collection?lang=en)
5. 准备本地受控预置账号并复核权限；经人工授权选择 Native JSON Schema，设独立的任务与全链路护栏，核对提供商余额及实际计量，离线验证 SDK 线级守卫及各步骤预算后，才可以打开真实服务。真实 SDK 域名、Key 与 Security Code、代理路径和浏览器日志验证另行批准。

## 5. 预算与 Phase 4.8-B 先导方案

每次预留为 JSON(消息与 Schema) 的 UTF-8 字节数，加额外输入预留及最大输出。Usage 到达后按实际调整；Usage 缺失、失败、取消仍占用当次估算。事后发现供应商 Usage 超额无法撤回已经发出的请求。

下表用初次 4.8-A 审查时的模型、地图替身驱动实际 Graph，模拟 Native Schema 且刻意省略 Usage，使用实际配置的 8,192 和 4,096 来估算。数字是样本最低完成预算，不保证其他输入。

| 场景 | 业务模型请求 | 无 Usage 总预留 / MCP 业务 | 说明 |
| --- | ---: | --- | --- |
| 普通 Planning | 3 | 两日 49,242 / 12；1 日 46,978 / 7，3 日 51,505 / 17，7 日 60,017 / 33 | 草案、建议、语义校验 |
| 补充自由文本 | 4 | 两日 63,788 / 12 | 多一次约束提取 |
| 发生 Planning 修正 | 样本 4 | 65,698 / 12 | 无效 ID 一次修正；完整一轮可多 3 次，两轮加自由文本最多 10 次业务 |
| 普通问答 | 1 | 17,058 / 0 | 分类后确定性回答 |
| 单日局部修改 | 3 | 51,583 / 0 | 停留时长改动、路线复用 |
| 新景点替换 | 3 | 51,721 / 5 | 搜索、详情和受影响路段 |
| 多日修改 | 3 | 7 日 63,794 / 0 | 全部只调整停留时间，复用路线 |
| Revision 一轮修正 | 4 | 68,114 / 0 | 本次无效 ID；完整一轮可多 2 次，两轮最多 7 次业务模型请求 |
| 格式修正或重试 | 每次额外 1 次 | 仅问答触发一次格式修正 34,233 / 0，或一次网络重试 34,116 / 0 | 共享次数及 Token，上限不足即失败 |

两日 JSON Prompt 替身对照为 3 次、50,051 Token，无真实兼容性结论。36,864 Token 在 Usage 缺失时无法完成这个普通样本；低实际 Usage 事后可能释放预留，但不会突破 3 次上限。按当前最多 1 次请求重试及 1 次任务格式修正，若去掉实际任务限额，Planning 原始结构极端可到 (10+1)×2=22 次，Revision 可到 (7+1)×2=16 次。Phase 5 的受控候选仍分别为 10+2 与 7+2 次；按每次 32,000 的长输入校准情景估算 384,000 和 288,000 Token。此前 Revision 144,000 作为对照候选，均须看真实 Usage、长输入、输出截断和供应商上下文长短决定，均未写入配置。

### 两日大连先导

使用真实页面，选大连、北京时间未来有效日期、2 天、1 人、适中、公共交通、补充需求留空且不设硬预算。地图保持关闭至单独授权步骤。每格预算顺序为 **LLM 请求 / Token 预留 / MCP 业务 / MCP 非业务协议 / SDK 初始化**。

| 步骤 | 输入及通过条件 | 候选预算 | 停止条件 |
| --- | --- | --- | --- |
| 1 登录 | 受控预置账号登录，Cookie 生效，匿名不可读取工作区 | 0 / 0 / 0 / 0 / 0 | 账号、Origin 或会话隔离异常 |
| 2 提交 | 以上述表单仅提交一次，获得 HTTP 202 和唯一任务 ID | 0 / 0 / 0 / 0 / 0 | 输入冲突或受理结果不明，先读 Workspace |
| 3 Planning | 真实模型产生候选并校验通过，最多 4 次搜索 | 8 / 200,000 / 24 / 5 / 0 | 鉴权、配额、Schema、预算、异常协议或核心数据失败 |
| 4 SSE | 看到实际节点、递增序号和终态，仅恢复同一任务 | 0 / 0 / 0 / 0 / 0 | 事件与 Workspace 不一致或超时 |
| 5 行程提交 | 读取正式 Workspace，有两个连续日期及一致的 revision | 0 / 0 / 0 / 0 / 0 | 日期、范围或原子提交异常 |
| 6 核对数据 | 仅检查已取得的 POI、路线、预算与天气证据 | 0 / 0 / 0 / 0 / 0 | 伪造资料、跨城、无效相邻路线、把未知费用计为零 |
| 7 问答 | 问第一天景点，回复和正式行程一致且 revision 不变 | 2 / 36,000 / 0 / 0 / 0 | 事实错误、状态变化或额外地图请求企图 |
| 8 局部修改 | 第一天第一个景点延长 15 分钟，顺序不变；第二天保持原样 | 5 / 120,000 / 0 / 0 / 0 | 无法复用现有路线、意外检索或修改扩散 |
| 9 替换景点 | 替换第一天最后一个景点为同区可游览点；完成详情准入和相邻路线复核，搜索最多 2 次 | 5 / 120,000 / 12 / 5 / 0 | 候选不清晰、必要详情缺失、真实地点或预算无法验证 |
| 10 撤销 | 按当前 revision 撤销替换，复原步骤 8 的完整状态及约束 | 0 / 0 / 0 / 0 / 0 | 原状态未恢复或可重复撤销 |
| 11 独立地图 | 留待另行批准的验证，届时核对域名、标记、视野、示意线和代理 | 0 / 0 / 0 / 0 / 0 | 本轮保持关闭 |
| 12 退出 | 退出并再访问，旧登录态不能恢复任务及工作区 | 0 / 0 / 0 / 0 / 0 | Cookie 或缓存暴露旧状态 |

合计候选 **20 次 LLM、476,000 预留 Token、36 次 MCP 业务（其中搜索最多 6 次）、10 次 MCP 非业务协议、0 次 SDK 初始化**。两次 MCP 会话各最多一次初始化、通知、单页清单、GET 和 DELETE。拒绝额外分发、自动分页或重放以及整条工作流重试。真实 UI 先导由下述一次性许可控制，仍待人工批准。地图 SDK 资源及瓦片另行观测。先导失败时停止后续依赖步骤，仅保留脱敏关联 ID、失败阶段、错误码、实际线级计数、Usage、耗时及 revision；真实 POI 或截图仅按已确认许可保存。

## 6. 工程回归与发现

- 后端通过 uv sync --locked --offline、uv run --locked ruff check .、uv run --locked ruff format --check .、uv run --locked mypy app scripts tests 和 uv run --locked pytest -q。pytest 116 项全部通过。
- 前端执行 pnpm lint、pnpm format:check、pnpm typecheck、pnpm test、pnpm test:e2e、pnpm build，随后运行生产预览门禁。
- 本次问题修复最终回归通过 `uv sync --locked --offline`、`ruff check .`、`ruff format --check .`、`mypy app scripts tests` 与 `pytest -q`（140 项）。Python 质量命令均通过 `uv run --locked` 运行。
- `pnpm lint`、`pnpm format:check`、`pnpm typecheck`、`pnpm test`（10 项）、`pnpm test:e2e`（13 项）、`pnpm build` 和 `pnpm exec playwright test -c playwright.production.config.ts`（1 项）通过。浏览器回归纠正了试行地图标记导致的嵌套空字段丢失，既有未知费用与 Revision 契约已复验。
- Git Diff、候选文件与客户端产物敏感信息检查通过。冻结 PRD、架构和 Phase 0 证据未变化。Agent 无 Store、Service 或 Web 写入依赖，正式工具及模型请求仍通过各自客户端。
- 本轮修复初次规划的预算超限提示：直接展示正式 Workspace 的 BUDGET_EXCEEDED 警告。在既有生成 E2E 补断言，未改变费用计算、服务接口或预算配置。

| 级别 | 发现 | 决策 |
| --- | --- | --- |
| BLOCKER | 真实开关关闭、无本地预置账号、JSON Prompt 显式启用且历史 L03 失败、预算仍停在契约验证 | 人工批准并准备实际账号、结构化策略、额度和配置再继续 |
| BLOCKER | 高德数据临时处理与完整行程向第三方 LLM 传输的许可未确认 | 先确认许可与账户留存；需要删减模型字段时审批契约调整 |
| BLOCKER | 实际供应商额度、扣量规则和剩余额度未确认 | 确认高德业务及协议计量、QPS，以及方舟用量、可用额度和 Token 口径。原 Phase 0 上限仅用于原验证 |
| MINOR | 真实样本中县级市详情的 adcode、营业字段覆盖与复杂开放说明待验证 | 前端表单与后端采用同一快照，无法确认的营业信息降级展示 |
| MAJOR | 规划 UI 可读错误提示仍笼统，未区分月额度恢复 | 实际账户策略确认后改进；先导以错误码停机 |
| MINOR | Next.js 地图代理与冻结图归属不同，实际 SDK 路径尚未核实 | 按现有安全限制关闭，独立检查部署路由与 SDK 后再决策 |
| DEFERRED | 真实规划和修改质量、POI 覆盖、资源精度、真实手机软键盘及完整辅助技术、生产反代 SSE | Phase 5、地图/设备专项、Phase 6 分别复验 |

本轮停在 4.8-A。正式联调须先通过上表阻塞项并获得单独人工授权。主分支和 Git 历史未变更，审查文件保留在工作区。


## 7. Phase 4.8-A 问题修复与先导护栏

### AC-02 和 AC-10

- 用户确认范围为中国大陆建制市（含直辖市、县级市）及自治州、盟、地区。前后端共享 2025-12-31 行政区划快照，包含 734 个目标、6,703 个输入名。使用行政区划代码筛选，保留全称、省及上级地区限定名，并映射常见简称。裸名称同时匹配多个目标时返回可选名称，例如大理市和大理白族自治州。运营端按新版行政区划定期审核快照。来源、修订与原始校验和随数据保存。 [民政部发布平台](https://dmfw.mca.gov.cn/XzqhVersionPublish.html) · [固定版本 CC0 镜像](https://github.com/yescallop/areacodes/blob/e2c2b2e1fb4ce1fb76e879aa0b80e229adaf950c/data/2025.txt)
- 两条 Graph 共用营业时段校验。只解析正式详情中来源可追溯的 `opentime_week`，按北京时间检查游览起止是否全在同一连续开放窗口。支持明确的每天、星期、多个分段和 ISO 日期限制。日期特例优先。无法可靠解析的节假日、跨夜、冲突或未覆盖日期均提示未知。已知冲突使用原两轮修正，仍冲突即拒绝。高德实际 MCP 是否总返回该字段及格式留待真实取样。 [高德地点搜索正式字段](https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch)

### 请求硬上限

- 先导限一个本地账号和一个单 Worker 进程。任务顺序为首次大连两日规划、问答、局部修改、需要检索的修改。服务端依任务类型与结果记录阶段，并执行第 5 节的逐步骤上限。第二种修改的业务结果仍由人工核对，其运行类型与普通修改相同。
- 普通任务、用户日、系统日和系统月约束继续生效。专项预算在正式 HTTP 客户端发送前原子预留，同一轮在页面刷新、注销或换 Session 后仍共享。失败尝试计入，阻断在 HTTP transport 前的请求单列为拒绝。每个 MCP 阶段一次初始化、初始化通知、工具清单、GET 及 DELETE；保留一个 DELETE 槽，拒绝分页、恢复请求和重复协议方法。主动 DELETE 仍取决于 SDK 与服务端提供的 Session。专项 Token 计数为发送时预留量的累计值，即使供应商 Usage 较低也不返还专项计数。
- 一次性许可文件位于本地忽略的 runtime 目录。进程启动消费文件旁的 `.spent` 标记，重启会拒绝旧许可启动。保持标记及目录，禁用自动 reload，单进程监听回环地址。计数仅在该运行内存保存。失败、取消、超时及护栏触发后停止后续专项任务，允许 SDK 执行受限清理。真实地图在 Workspace 下发与服务端代理两处关闭。模拟 HTTP transport 验证 4 个步骤合计恰为 20 次 LLM、36 次业务（6 次搜索）及 10 次协议请求，也验证发送前阻断、失败尝试计数、清理保留及重启拒绝。供应商端计量与会话释放仍需实测。

### 配置及启动前检查

- 当前实际环境仍关闭真实服务。契约验证配置为 3 次 / 36,864 Token，原生 Schema 显式关闭。先导示例见 [pilot.env.example](../backend/pilot.env.example)，任务外层 8 次 / 200,000 Token，输出上限 4,096，额外输入预留 8,192，Native JSON Schema 显式开启，请求重试及格式修正设为 0。LLM 用户日、系统日、系统月各 20 次。MCP 规划 24、修改 12、每任务搜索外层 4 次，用户日、系统日、系统月各 36 次，QPS 1、并发 1、重试 0。逐步骤更低上限见第 5 节。真实账户的更低额度应优先采用。Phase 5 的独立候选见第 5 节，复杂 Schema 尚无真实验收。
- 获批后使用独立启停流程及隔离账号文件。以下命令在仓库根目录执行，CLI 通过终端交互读取和确认密码。账号只用于本地先导。

```sh
cd backend
TRAVEL_USERS_CONFIG_PATH=runtime/pilot-4.8-b/users.json uv run --locked python -m scripts.manage_users add pilot-local
TRAVEL_USERS_CONFIG_PATH=runtime/pilot-4.8-b/users.json uv run --locked python -m scripts.manage_users list
```

- 获批后在本机配置 `TRAVEL_USERS_CONFIG_PATH` 与 `TRAVEL_PILOT_PERMIT_PATH`，许可文件仅含 `account`（上述小写账号）和 `expires_at`（带时区的有效 ISO 时间）。目录权限 0700，许可文件权限 0600。经人工复核服务地址、Key 存在、额度、许可后方可打开两个真实开关。Next.js 同时设置 `AMAP_MAP_ENABLED=0`。持久化标记代表该许可已消费。新一轮须另有人工授权，提供新许可文件并分配新预算。配置获批后从 `backend/` 运行 `uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers`，同时通过现有 Next.js 本地同源代理访问。
- 启动门槛仍包括高德临时处理和向方舟传输必要字段授权、方舟实际日志和留存设置、两家账户额度及计量核对、先导运行账号与独立配置。地图 SDK 另行审批。见第 3–4 节的官方依据。

## 8. Phase 4.8-B 真实验证预检

**结论：先导未启动，真实业务 NOT VERIFIED。** 本轮额度、数据使用条件及一次先导授权已由用户确认。当前受审查的首次规划准入只允许 1 人及预算为空。Phase 4.8-B 的 T02 明确指定 2 人及参考预算 1,500 元，按现有代码会在任务入队前返回 HTTP 409 `PILOT_NOT_AUTHORIZED`。未发起该请求。需先确认以何者为准，保留逐步骤及累计预算硬上限。界面现有兴趣标签为「特色美食」，对应场景中的当地美食。

| 步骤 | 状态 | 证据 |
| --- | --- | --- |
| T01 登录 | NOT VERIFIED | 未启动应用，隔离账号文件未找到 |
| T02 首次规划 | NOT VERIFIED | 参数与审核通过的准入条件冲突，预检阻塞 |
| T03 行程质量 | NOT VERIFIED | 无正式行程 |
| T04 行程问答 | NOT VERIFIED | 首次规划未执行 |
| T05 局部修改 | NOT VERIFIED | 首次规划未执行 |
| T06 POI 替换 | NOT VERIFIED | 首次规划未执行 |
| T07 撤销 | NOT VERIFIED | 无变更 |
| T08 退出 | NOT VERIFIED | 无 Session |

本地脱敏检查确认方舟 HTTPS 端点、GLM-5.3-Flash、方舟 Key 及高德 Web 服务 Key 有效配置项均存在，未联网验证凭据。长期配置两个真实开关均关闭，显式 Native Schema 仍关闭。先导示例可通过独立进程覆盖相关配置，实际配置未修改。尚无隔离账号文件、运行许可或已消费标记。许可未签发、未消费。待准入冲突解决后，通过既有 CLI 交互式创建账号并录入密码，再准备一次性许可。

本轮模型 HTTP、高德业务（含搜索）、MCP 非业务协议、地图初始化均为 0，Token 预留为 0，无实际 Usage 样本、节点耗时或平台扣量证据。没有需清理的任务、工作区、Session 或运行进程。保持原有 Phase 4.8-A 工作区变更及本地基线。

### 人工确认后的预检

采用已评审样本，T02 更新为大连、执行当天北京时间的次日出发、2 天、1 人、预算留空、公共交通、适中，自然风光／城市漫步／特色美食，补充需求留空，初始 Workspace 无行程。该输入已通过本地请求模型和先导准入条件核对。上一轮冲突来自测试样本，未发现业务实现缺陷。TaskManager、逐步骤预算和累计硬上限均保持原样。

独立运行配置和一次性许可已准备，均位于 Git 忽略的本地运行目录。进程配置启用真实模型、MCP 和 Native JSON Schema，模型重试、格式修正、MCP 重试均设为 0。长期默认配置未修改，真实地图保持关闭。启动仍等待用户通过管理 CLI 交互创建隔离账号。预检截至此处共 0 次真实调用，未启动服务、未消费许可。T01–T08 仍为 NOT VERIFIED，待正式浏览器验证。

### 真实先导结果（北京时间 2026-11-29）

**结论：FAIL。** 正式浏览器经 Next.js 同源代理完成登录和任务受理。首次 Planning 在 `validate_itinerary` 返回不可重试的 `MODEL_FORMAT_ERROR`，未提交正式行程。按停止规则跳过后续业务步骤。运行使用回环地址、单 Worker、方舟 GLM-5.3-Flash、Native JSON Schema，模型重试、格式修正和 MCP 重试均为 0，真实地图关闭。一次性许可已消费。

| 步骤 | 状态 | 实际结果 |
| --- | --- | --- |
| T01 登录 | PASS | 登录 200，进入规划页，初始 Workspace 为空，无活动任务 |
| T02 首次规划 | FAIL | 202 受理，SSE 200；观察到草案、路线与天气补充、汇总、校验阶段。校验时 `MODEL_FORMAT_ERROR`，正式 Workspace 仍为空 |
| T03 行程质量 | NOT VERIFIED | 无正式行程可检查 |
| T04 行程问答 | NOT VERIFIED | 首次规划失败后跳过 |
| T05 局部修改 | NOT VERIFIED | 同上 |
| T06 新 POI 替换 | NOT VERIFIED | 同上 |
| T07 撤销 | NOT VERIFIED | 同上 |
| T08 退出 | PASS | 失败后的清理路径：正式 UI 退出 204，返回登录页，服务端会话和 Workspace 查询均返回 401。退出前无活动任务、无已提交工作区。本次无正式对话或撤销状态可供验证 |

任务开始 23:52:05.046，失败 23:55:43.558，耗时 **218.51 秒**。补充阶段快照在 23:54:14.116 收到，此时应用计数为 9 次高德业务、1 次模型；汇总与校验事件分别在 23:54:31.304 和 23:54:31.311 收到，此时为 16 次高德业务、2 次模型。校验事件到失败约 **72.25 秒**。这些是浏览器接收时间；早期节点的独立耗时及校验内部各子步骤耗时未采集。脱敏关联 ID 为 `7066d57d47804950ae24272927b73c09`。

终态应用计数为 **3 次模型请求、16 次高德业务调用**，地图初始化 **0 次**。请求通过已启用的进程级硬护栏。任务 API 只暴露应用计数，本次运行日志未采集结构化计数和 Usage，无法独立核实 HTTP 钩子计数、高德搜索及非业务协议分项、清理 DELETE、Token 预留或实际输入／输出／推理 Token；也无法区分供应商未提供 Usage 与本地未记录。平台扣量、QPS、计费均待人工核对。未保存原始提供商响应或 Prompt。

错误归类停留在模型格式失败，现有证据无法定位到输出截断、JSON 解析还是 Pydantic 校验等具体分支。已关闭页面及 SSE，退出 Session，确认无迟到提交；FastAPI 完成优雅关停，两个本地监听端口均已释放。MCP 远端 Session 是否收到清理请求未观察到。临时启动配置和许可文件已清除，保留消费标记阻止复用，长期配置保持原样。未重跑、未切换 Schema 模式或增加额度。

后续评审优先补齐脱敏请求观测，包括结束原因、结构化校验类别、线级请求分项和 Usage。获得新授权后再隔离复验 `SemanticReview`；复杂 Schema 稳定性、正式行程质量及 Revision 效果仍待验证。

## 9. Phase 4.8-B 失败诊断与离线修复

### 证据及代码路径

- 首次真实 T02 耗时 218.51 秒，终态为 `validate_itinerary / MODEL_FORMAT_ERROR`。应用计数为 3 次模型、16 次高德业务，Workspace 为空，既有许可已消费。先导未保留原始模型输出、finish_reason、Usage、Token 预留或 HTTP 线级统计。这些历史数据无法从任务状态和 SSE 恢复。
- `validate_itinerary` 先运行确定性 `itinerary_issues`。没有阻塞问题才使用 `validate.md`、有效约束与候选行程调用 `SemanticReview`。Native 请求使用 OpenAI 兼容 SDK 的 `response_format.type=json_schema`，以 `result` 为 Schema 名，原有请求策略未改。SDK 成功响应随后走严格 `model_validate_json`；模型错误经 Graph 失败结果及 TaskManager 传播，拒绝提交候选。
- 已证实的诊断缺口是 transport 曾把非正常结束、拒绝和空输出统一变为空文本，随后 Pydantic 将空值、解析错误及字段校验错误汇入同一格式错误。原模型、工具及预算统计主要写入 INFO 的结构化 extra，默认启动未产出可供验收引用的持久摘要；任务 API 只公开逻辑计数。截断、拒绝、JSON 或字段校验都是可能原因，无法归因到具体失败类型、Prompt 或模型能力。
- 响应 Schema 是八个必填字段的扁平对象，禁止额外字段，包含六个布尔值、长度最多 7 的日期数组和 1–160 字符说明。没有子模型，也不要求重写完整行程。输入确实包含候选行程和约束。尚无证据证明输入长度导致失败。

### 观测修复

- 将截断、空响应、拒绝、非法 JSON、Schema 校验失败、可明确归因的 Native Schema 请求不兼容，以及其他格式错误分开记录。对外仍用既有错误码；无明确 `response_format` 或 Schema 错误码的 4xx 保留普通请求错误。诊断联结任务、节点、服务商、模型、Prompt ID 与内容哈希、Schema 名与内容哈希。记录 finish_reason、长度、耗时、Token 与校验错误类型及已声明字段路径。排除 Pydantic 输入值、错误正文、动态字段名与错误上下文。
- 记录应用尝试、失败及预算拦截，独立使用已存在的先导预发送钩子统计 LLM、MCP 业务、搜索和非业务协议 HTTP 发送尝试。记录 HTTP 响应头状态与耗时，包括失败状态。无响应头的请求可能是网络失败或取消。预算拒绝和 HTTP 失败分开统计。记录缓存命中、Revision 路线复用、预留/结算 Token、实际输入/输出/合计与可获得的推理 Token，以及 Usage 缺失。模型输出格式失败单列，即使 HTTP 为 200。服务商账单仍需控制台证据。
- 任务成功、失败、取消或超时后，在 worker 退出时输出汇总；先导在受保护的运行目录原子写入权限为 0600 的 `task-<id>.json`，包括逐步骤及累计剩余预算。HTTP 响应头耗时属于请求的一部分，QPS 与并发等待属于工具耗时，工具和模型耗时属于节点耗时。各层耗时可能重叠，直接使用任务总耗时。进程被强制终止或摘要写入失败时，可能没有完整文件；用户可在正常关停前检查摘要是否存在。没有为恢复历史数据新增真实请求。

### 下一轮最小单节点验证（待授权）

1. 使用现有 `test_planning` 的两日 `request`、`ModelFixture`、`MapFixture` 在离线运行中取得发送给 `SemanticReview` 的合成 `constraints` / `itinerary` 投影。沿用通过确定性校验的合成日期、景点、路线、预算与天气，不读取或复制历史真实数据。保留正式 `validate.md`、`ask_structured`、`SemanticReview`、Native 请求构造和严格校验。只隔离调用这一次语义复核，不走较早的规划节点。
2. 合成样本实测请求估算所用序列化输入和 Schema 共 5,781 UTF-8 字节。按 8,192 额外输入预留和 4,096 输出上限计算，需预留 18,069 Token。建议新授权独立上限 **1 次模型 HTTP、24,000 预留 Token、0 次高德业务/MCP/地图**，保留 4,096 输出上限，模型重试及格式修正均为 0。项目预留量、Usage 和供应商计量分别记录。
3. 预期返回六个判断布尔值、受影响日期数组及简短说明。通过标准为一次 HTTP 请求、正常结束、非空 JSON、严格 Schema 通过、日期限于合成行程范围、说明与合成样本一致，并记录脱敏摘要和 Usage（缺失明确标注）。鉴权、配额、截断、拒绝、格式不合规、超时、额外 HTTP 或遥测无法确认时停止。禁止重试、切换 JSON Prompt 或放宽预算。单节点通过仅表明该合成契约可用，真实行程内容与端到端稳定性仍待验证。

### 本轮离线回归

后端 `uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests` 与 pytest（154 项）通过。覆盖模拟 Native Schema、不同格式失败、拒绝及缺失 Usage、请求失败、预算拒绝、HTTP 503 与协议清理计数，以及先导失败、取消和超时的终态摘要与 Workspace 未写入。前端 ESLint、Prettier、TypeScript、Vitest（10 项）、Playwright（13 项）、生产构建、生产预览门禁（1 项）均通过。Git Diff 和候选文件及客户端产物敏感信息扫描通过。真实 LLM、高德业务、MCP 协议及地图初始化均为 **0 次**。冻结文档、长期配置及已消费许可保持原样。

### SemanticReview 单节点真实契约结果（北京时间 2026-11-30）

**格式契约 FAIL；语义判断 NOT VERIFIED。** 用离线合成两日行程取得与正式节点相同的约束及候选行程投影，复用 `ask_structured`、方舟 GLM-5.3-Flash（`glm-5.3-flash`）、`validate` Prompt（`f31b4a5a6df7`）及 `SemanticReview` Native JSON Schema（`921b7ecfa9a9`）。唯一一次真实请求使用独立许可和既有 HTTP 预发送护栏。模型重试、格式修正均为 0。

| 指标 | 实际结果 |
| --- | --- |
| HTTP | 1 次，状态 200，响应头约 72.32 秒，模型请求约 72.47 秒 |
| 结束与内容 | `finish_reason=length`，可见内容 0 字符；诊断 `truncated`，对外 `MODEL_FORMAT_ERROR` |
| JSON、Schema 和语义 | 在解析前被截断诊断终止；无字段校验错误路径，六个判断、日期与说明均未验证 |
| 输入规模 | 参与应用预留计算的消息及 Schema 序列化大小为 5,781 UTF-8 字节 |
| 供应商 Usage | 输入 1,480，输出 4,096，其中推理 4,094，合计 5,576 Token |
| 本地资源 | 预留 18,069，结算 5,576 Token；专项预留余量 5,931 Token，请求余量 0 |
| 高德与地图 | 业务 0（含搜索 0）、MCP 协议 0、地图初始化 0 |

此次返回的输出 Usage 达到配置上限，且几乎全部计为推理 Token。它确认这次合成请求截断，为排查首次真实规划提供了具体线索。首次运行缺少 finish_reason 和 Usage，历史根因仍未证实。供应商账单继续以控制台实际计量为准。

脱敏摘要保存在 Git 忽略的本地运行目录 `backend/runtime/semantic-review-4.8-b/`，任务 ID 为 `e12d01fa-b7c2-412b-bdb6-16048b226aac`。许可原件已清除，消费标记保留，未复用前一轮许可。没有保存原始响应、Prompt 或推理内容。未执行真实完整规划、未重跑、未修改长期配置。任何追加真实验证需重新授权。

### SemanticReview 推理强度专项预检（北京时间 2026-11-30）

**结论：当前 Agent Plan 应用接口的组合支持未确认，真实 low 对照 NOT VERIFIED。** 脱敏核对本地配置为 Agent Plan 专属 `/api/plan/v3`、订阅模型别名 `glm-5.3-flash`，正式客户端调用 Chat Completions，发送 `response_format.type=json_schema`，省略 `reasoning_effort`。没有调整任何请求参数或配置。 [Agent Plan 接入说明](https://console.volcengine.com/ark/region%3Acn-beijing/docs/agent-plan-personal-other-tools)

- 普通方舟 Chat API 文档对 `glm-5-3-flash-260828` 列出默认 `max`、可选 `low`、始终思考。字段位于请求体顶层。Responses API 使用嵌套的 `reasoning.effort`，方舟模型列表将该公开模型的 `json_schema` 标为仅 Responses API 支持。现有 Agent Plan 别名、专属端点、Chat Completions 与 Native Schema 的组合没有同等官方依据。此前 HTTP 200 随截断结束，没有观察到合规 JSON 或 Schema 执行。 [Chat 深度思考](https://console.volcengine.com/ark/region%3Acn-beijing/docs/deep-thinking) · [Responses 深度思考](https://console.volcengine.com/ark/region%3Acn-beijing/docs/responses-api-deep-thinking) · [模型列表](https://console.volcengine.com/ark/region%3Acn-beijing/docs/model-list)
- Agent Plan 套餐说明限制文本模型的直接 API 使用。订阅专属端点和 SDK 参数可构造性无法证明当前独立应用调用受支持。须由方舟确认应用调用资格与该组合支持，再考虑独立授权。 [Agent Plan 套餐及额度使用限制](https://console.volcengine.com/ark/region%3Acn-beijing/docs/agent-plan-personal-plan-overview#额度使用限制)
- 离线使用本地 OpenAI Python SDK 2.54.0 和 httpx MockTransport 截获两份 Chat Completions 请求。两份请求体仅相差顶层 `reasoning_effort=low` 字段。模型、正式 Prompt、Schema 和 4,096 输出上限相同。验证范围为 SDK 序列化，未在正式客户端新增参数。

历史基准仍为 72.47 秒、`length`、输入 1,480、输出 4,096、推理 4,094（99.95%）、可见内容 0 字符，供应商 Usage 5,576 Token，项目预留 18,069 Token。low 条件下耗时、Usage、截断、JSON、Pydantic 和语义判断均无真实结果。真实 LLM、高德业务、MCP 协议和地图初始化均为 0 次。未创建或复用许可。

### Doubao Seed 2.0 Mini 最小离线适配

用户已确认现有 Agent Plan 包含模型别名 `doubao-seed-2.0-mini`。模型选择复用 `TRAVEL_LLM_MODEL`，Base URL 与 API Key 仍由既有配置读取。新增可选 `TRAVEL_LLM_THINKING_MODE`（`enabled` / `disabled`），由现有 OpenAI transport 通过 `extra_body` 发送顶层 `thinking.type`。未设置时省略该字段。非默认模型可用现有 `TRAVEL_LLM_NATIVE_SCHEMA_VERIFIED=true` 显式选用 Native JSON Schema；该值是发送模式开关，供应商兼容性需要另行验证。既有 GLM 默认及显式关闭 Native 的行为保留。

下一次单节点验证仅在独立临时进程中采用以下候选覆盖值。先复用上一轮完全合成的两日 SemanticReview 输入，保留正式 Prompt、Schema 与严格 Pydantic 校验。账户调用资格及参数组合能力未确认，真实开关仍应保持关闭。

```dotenv
TRAVEL_REAL_LLM_ENABLED=false
TRAVEL_REAL_MCP_ENABLED=false
TRAVEL_LLM_MODEL=doubao-seed-2.0-mini
TRAVEL_LLM_THINKING_MODE=disabled
TRAVEL_LLM_NATIVE_SCHEMA_VERIFIED=true
TRAVEL_LLM_TASK_CALLS=1
TRAVEL_LLM_TASK_TOKENS=24000
TRAVEL_LLM_INPUT_RESERVE_TOKENS=8192
TRAVEL_LLM_MAX_OUTPUT_TOKENS=4096
TRAVEL_LLM_RETRIES=0
TRAVEL_LLM_FORMAT_REPAIRS=0
```

候选预算还要求独立、一次性的 1 次 HTTP 发送硬上限及 0 次高德业务、MCP 协议和地图初始化。进程配置示例不构成运行许可。Agent Plan 套餐列出模型仅确认可用清单；独立应用调用资格、专属 Chat Completions 端点同时接受 `thinking.type=disabled` 和 Native JSON Schema 的能力、实际 Schema 与语义结果均未验证。本轮真实调用均为 0，未创建许可、未修改长期配置。

离线检查通过：`uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests`、pytest（157 项）、Git Diff 和敏感信息扫描。新增 MockTransport 用例覆盖 Mini 显式 Native 加关闭思考、Mini 显式关闭 Native 加开启思考，以及默认 GLM 保持既有请求。每例通过正式客户端构造请求，验证 Base URL 路径、合成凭据、4,096 输出上限、请求前预留、单次发送及 Pydantic 校验。

### Doubao Seed 2.0 Mini 真实契约准入复核（北京时间 2026-11-30）

**真实验证 NOT VERIFIED，准入未通过。** 用户已确认在控制台为 `ark-code-latest` 选择 Mini，并授权一次项目测试。方舟 Agent Plan 个人版仍限制文本模型直接 API 调用，兼容 OpenAI 协议的专属端点及该别名面向受支持工具。当前独立旅行应用没有新的方舟准入证据。历史 HTTP 200 和控制台选模没有改变此条件。 [Agent Plan 套餐限制](https://console.volcengine.com/ark/region%3Acn-beijing/docs/agent-plan-personal-plan-overview#额度使用限制) · [受支持工具及模型别名](https://console.volcengine.com/ark/region%3Acn-beijing/docs/agent-plan-personal-other-tools)

离线复用上一轮合成两日投影及正式 Prompt、Schema 和 LLM Client，MockTransport 验证 `ark-code-latest`、`thinking.type=disabled`、Native Schema、4,096 输出上限与严格 Pydantic。一次模拟请求估算预留 18,069 Token，低于 24,000 上限。模拟响应仅用于验证客户端管线。

上一轮 GLM 基准为 72.47 秒、`length`、可见内容 0 字符、输入 1,480、输出 4,096、推理 4,094、Usage 5,576 Token。Mini 侧未发起真实请求，实际模型标识、思考关闭、格式和六项语义判断、耗时、Usage 与结算均未验证。真实 LLM、高德业务、MCP 协议及地图初始化全部为 0，实际预留为 0。未创建或复用许可，未启用临时配置，未修改长期配置或业务代码。

### Doubao Seed 2.0 Mini 单节点真实结论（北京时间 2026-11-30）

用户随后确认继续使用当前接入方式并明确要求执行一次验证。本记录依据用户对使用方式的确认，不代表另行取得方舟书面许可。使用新的一次性许可及同一两日合成输入。Prompt 指纹 `f31b4a5a6df7`、Schema 指纹 `921b7ecfa9a9`、输入估算 5,781 字节与 GLM 试验一致。发送前核对请求别名 `ark-code-latest`、`thinking.type=disabled`、`response_format.type=json_schema` 和 4,096 输出上限。服务端响应的 `model` 为 `doubao-seed-2-0-mini-260428`。

| 指标 | GLM-5.3-Flash 基准 | 本轮 Mini |
| --- | --- | --- |
| HTTP / 请求数 | 200 / 1 | 200 / 1 |
| 请求耗时 | 72.47 秒 | 1.98 秒 |
| finish_reason / 可见长度 | length / 0 字符 | stop / 425 字符 |
| 输入 / 输出 / 推理 Token | 1,480 / 4,096 / 4,094 | 2,101 / 101 / 0 |
| Usage 合计 / 预算预留 / 结算 | 5,576 / 18,069 / 5,576 | 2,202 / 18,069 / 2,202 |
| JSON / 严格 Pydantic | 截断，未解析 | JSON 可解析；严格校验失败 |
| 六项语义判断 | NOT VERIFIED | NOT VERIFIED |

**格式契约 FAIL。** 严格校验返回 `schema_validation`，唯一记录的字段错误为 `explanation / string_too_long`，说明超出正式 Schema 的 160 字符上限。对外为 `MODEL_FORMAT_ERROR`。返回合法 JSON 和 `stop` 不能证明方舟强制执行了全部 Native Schema 约束；六项判断未通过正式校验流程进入语义验收。此次对照同时换了模型和思考设置，耗时及 Token 差异仅作为样本观察。

预算剩余 0 次模型请求、5,931 预留 Token。高德业务、MCP 协议和地图初始化均为 0。脱敏任务摘要位于 Git 忽略的 `backend/runtime/semantic-review-mini-4.8-b/`。临时脚本和许可原件已删除，保留消费标记；长期配置、业务代码、Prompt 与 Schema 未修改。未重试、未运行完整真实规划。

### SemanticReview 说明长度最小修复

Mini 仍为首选候选。真实样本完成了 JSON 解析，严格校验仅报告 `explanation / string_too_long`。Planning 将该说明原样用作 `SEMANTIC` 建议。原有 160 字符来自共用 `ShortText`，以及下游建议复用了该类型。代码和前端契约未发现单独的 160 字符业务要求。Revision 采用独立 `RevisionReview`（两个字段），只在语义复核不通过时将说明作为阻塞建议。

Planning `SemanticReview.explanation` 与其生成的 Native Schema 统一使用 1–512 字符，`validate.md` 要求聚焦实际问题、优先不超过 120 字符。下游 `SEMANTIC` 建议可保留整段说明，其他建议仍执行 160 字符运行时限制，RevisionReview 保留原上限与原 Prompt。六个严格布尔值、受影响日期、其他字段及业务规则不变。不截断，不增加重试。

离线覆盖 120、160、161、512、513 字符的 Planning Graph 分支，确认有效说明完整保留、超限失败、不触发格式修正。补充 Native Schema 长度及严格 Pydantic 布尔、日期、空说明验证、非语义建议保护，以及 Revision 160/161 字符边界回归。`uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests`、pytest（165 项）及 Git Diff 检查通过。

下一轮沿用同一合成两日计划，使用 `ark-code-latest`、`thinking.type=disabled` 和显式 Native Schema，控制台保持 Mini。新版 Prompt 指纹 `4e6b99e4b66b`，Schema 指纹 `fa26d03380ce`；离线计算输入 5,840 UTF-8 字节，预计预留 18,128 Token。候选上限为 1 次模型 HTTP、24,000 预留 Token、4,096 最大输出 Token、8,192 额外输入预留，自动重试和格式修正均为 0，高德业务、MCP 协议与地图初始化均为 0。真实复验仍需新的独立许可及既有服务准入条件。本轮真实调用为 0，未修改长期配置，未创建或复用许可。

### SemanticReview 长度修复后真实复验（北京时间 2026-11-30）

沿用用户上一轮确认的接入方式，对同一两日合成行程发送唯一一次请求；此记录不代表新取得供应商书面确认。请求模型别名为 `ark-code-latest`，实际响应模型标识为 `doubao-seed-2-0-mini-260428`。发送前核对 `thinking.type=disabled`、正式 Native JSON Schema、最大输出 4,096。修复后的 Prompt 指纹 `4e6b99e4b66b`，Schema 指纹 `fa26d03380ce`。未改动业务代码、Prompt 或 Schema。

| 指标 | 上一轮 Mini | 修复后 Mini |
| --- | --- | --- |
| 模型 HTTP / 状态 | 1 / 200 | 1 / 200 |
| 请求耗时 | 1.98 秒 | 1.60 秒 |
| finish_reason / 可见长度 | stop / 425 字符 | stop / 248 字符 |
| 输入 / 输出 / 推理 Token | 2,101 / 101 / 0 | 2,116 / 85 / 0 |
| 实际 Usage / 本地预留 / 结算 Token | 2,202 / 18,069 / 2,202 | 2,201 / 18,128 / 2,201 |
| 格式契约 | FAIL，说明超过当时上限 | PASS，JSON 与严格 Pydantic 均通过，说明 35 字符 |
| 语义质量 | NOT VERIFIED | PASS，限本次正向合成样本 |

六项布尔判断均为 true，与合成计划预期一致。受影响日期为空，符合本次无需修正的预期；35 字符说明与判断一致。复验未覆盖应拒绝的样本，也不能据一次通过推断供应商强制执行了所有 Schema 关键字或真实完整规划已经通过。

额度余量：0 次模型请求、5,872 预留 Token。高德业务、MCP 协议、地图初始化均为 0。脱敏摘要位于 Git 忽略的 `backend/runtime/semantic-review-mini-length-4.8-b/`。新许可已消费并删除原件，保留消费标记，临时脚本已删除，长期配置保持原样。未重试、未执行完整真实规划。

### Mini 完整业务先导验收（北京时间 2026-11-30）

**总体 FAIL，首次真实规划通过，问答被专项门禁拒绝。** 使用独立新许可、正式浏览器、Mini（四个响应均返回 `doubao-seed-2-0-mini-260428`）、关闭思考和 Native JSON Schema。选择大连、2026-12-01 出发、2 天、1 人、预算留空，公共交通、适中，自然风光／城市漫步／特色美食。真实地图关闭。两项写操作均经正式页面和同源代理。

| 步骤 | 结果 | 实际证据 |
| --- | --- | --- |
| T01 登录及初始化 | PASS | 登录 200，进入规划页，初始 Workspace 空且无活动任务 |
| T02 首次规划 | PASS | HTTP 202、SSE 200、走完六个正常 Planning 节点并提交 revision 1。模型草案、建议、语义复核通过严格 Schema，无业务或格式修正 |
| T03 行程质量 | PARTIAL | 两日各三个不重复的同城 POI，字段齐全；四段高德路线、天气日期吻合、无重叠。第二日两段公共交通合计约 164 分钟，行程较依赖交通。六处营业时间均未核实且界面有提示。已知估算小计 760 元（餐饮 300、住宿 400、市内交通 60），门票和总额保持未知。住宿建议和三项美食建议存在，未额外联网复核供应商原始数据或建议质量 |
| T04 问答 | FAIL | “第二天预计需要多少交通费用？”受理并进入 `classify_intent`，首个模型响应通过结构化格式，最终 `PILOT_STOPPED`、不可重试，未进入 `answer_query`、未产生正式回复。revision 1、行程与撤销状态保持原样 |
| T05 局部修改 | NOT VERIFIED | T04 关键失败后停止 |
| T06 新 POI 替换 | NOT VERIFIED | 未执行 |
| T07 撤销 | NOT VERIFIED | 未执行 |
| T08 退出 | PASS（失败后的清理路径） | 正式 UI 退出 204，会话及 Workspace 返回 401，无活动任务，浏览器连接关闭，后端优雅关停。未覆盖有正式对话或撤销快照时的清理 |

T04 关联 ID `837c6bab06b745c5b1e5d6bf813b5cac`。专项要求此步骤提交 QUERY，且专项未耗尽、无额外 MCP 请求、没有模型格式错误。分类后的具体意图值未记录，无法断定是哪一种非 QUERY 结果。当前问答预算格式化使用全程汇总；即使进入 QUERY，也需要验证它能否明确回答第二天的费用口径。未改动分类 Prompt、查找其他问法或继续修改步骤。Revision 独立复核的 160 字符限制未触达。

| 观测 | T02 规划 | T04 问答 |
| --- | --- | --- |
| 整体任务耗时 | 19.61 秒 | 1.37 秒 |
| 实际 LLM HTTP / 应用模型尝试 | 3 / 3 | 1 / 1 |
| 输入 / 输出 / 推理 / 总 Usage | 5,767 / 527 / 0 / 6,294 | 1,675 / 145 / 0 / 1,820 |
| Token 预留 / 结算 | 53,263 / 6,294 | 17,514 / 1,820 |
| MCP 业务 HTTP / 应用工具尝试 / 搜索 / 协议 | 15 / 15 / 1 / 3 | 0 / 0 / 0 / 0 |

四次模型请求均 `stop`，单次耗时约 2.22、2.12、1.14、1.36 秒。规划节点摘要记录标准化和汇总均低于 1 毫秒、草案 2.22 秒、补充 7.31 秒、校验 1.14 秒；检索节点摘要低于 1 毫秒，与该节点下工具累计约 8.87 秒矛盾，不能用作检索节点耗时。问答分类节点 1.36 秒。工具 QPS 等待累计 10.84 秒，并发等待低于 1 毫秒；包含在工具耗时内。未记录缓存命中或 Revision 路线复用。一次公交路线业务尝试返回 `EMPTY_RESULT`，最终相邻路线均有正式查询证据。协议为初始化、初始化通知、单页清单各一次，未观察到远端 DELETE。供应商平台扣量及会话状态仍待核对。

累计实际发送 **4 次 LLM、15 次 MCP 业务（含 1 次搜索）、3 次非业务协议、0 次地图初始化**。累计预留 **70,777 Token**，按 Usage 结算 **8,114 Token**（输入 7,442、输出 672、推理 0）。剩余专项额度为 16 次模型、405,223 预留 Token、21 次业务、5 次搜索、7 次协议，停止后未继续使用。脱敏摘要保留于 Git 忽略的 `backend/runtime/mini-full-4.8-b/`。临时配置、观测启动脚本和许可原件已清理，保留消费标记。长期配置和代码未修改，未重试、未进入 Phase 5。

### T04 PILOT_STOPPED 定向诊断

**已定位停止点，历史意图未知。** 正式 `PILOT_STOPPED` 有两处发出路径，分别是 Planning 成功候选提交前，以及 Chat 非 FAILED 结果提交前。T04 属于后者。先导 `query` 步骤允许 Chat 入队，提交时只接受 `QUERY`。结果门禁也检查任务标识、先导是否已停止、许可有效期和任务截止时间。正式 Revision Graph 根据分类决定路由，没有先导专属的节点白名单：QUERY 进入 `answer_query`；正常 MODIFY 进入 `resolve_scope`；CLARIFY、UNSUPPORTED、或触及固定条件的请求可直接结束，后者会被归为 UNSUPPORTED。在普通业务模式下有相应路径，先导阶段只按约定接纳 QUERY 结果。

历史摘要确认 T04 只运行到 `classify_intent`，供应商正常结束，分类 Schema 没有报错，之后由提交门禁拒绝。步骤使用 1/2 次 LLM、17,514/36,000 预留 Token，剩余 1 次、18,486 Token；累计剩余 16 次、405,223 Token，T04 发出 0 次 MCP。无应用预算或线级预算拒绝记录。代码中的预算拒绝分别返回 `MODEL_BUDGET_EXCEEDED` 或 `TOOL_BUDGET_EXCEEDED`。因此没有证据表明 Token 不足导致 T04 停止。未保存原始意图、Graph 结果枚举或当时的门禁细则，不能认定模型选择了 CLARIFY、UNSUPPORTED 或其他特定类别。没有复现正式业务提交缺陷，也未发现必须放宽先导限制的依据。

离线使用真实 TaskManager、Graph 和先导治理，确认 QUERY 能正常完成并写入对话；MODIFY、CLARIFY 及 UNSUPPORTED 可在各自路径返回，但都无法通过先导 QUERY 步骤的提交门禁。测试包括模型选择 UNSUPPORTED 和因固定条件将 MODIFY 转为 UNSUPPORTED；拒绝后正式行程、revision、撤销快照和可见对话均保持原样。也验证了 QUERY 步骤提交生成任务会被拒绝，以及请求预留 36,001 Token 会在 HTTP Transport 前被现有 36,000 步骤限额拦截。复现结果用于证明门禁行为，不能用于推断历史分类。

本轮只补观测：Graph 记录安全的 intent、当前节点、目标节点和结果枚举；先导记录停止码、具体规则、当前步骤、提交节点、期望及实际结果和对应预算快照。请求侧区分步骤预算、累计预算、请求形态及授权检查。不记录用户原文、模型原始响应或 Prompt。未改动先导准入规则、可提交结果、预算或模型行为。

后端 `uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests`、pytest（171 项）、Git Diff 和敏感信息扫描通过。真实 LLM、高德业务、MCP 协议及地图初始化均为 0 次，真实配置与历史许可未改动。

下轮评审可先决定是否采用既有验收方案中能从权威 Workspace 直接回答的“第一天安排了哪些景点？”作为 QUERY 冒烟。第二天交通费用问题应单独核对数据口径：现有预算回答使用全程市内交通汇总，不能把它当作某一天的价格。真实复验须新授权；若失败，先读取新日志中的实际分类、路由和门禁规则，再决定是否调整业务行为。

### T04 QUERY 独立真实复验预检

**真实验证 NOT VERIFIED，专项启动受正式阶段门禁阻塞。** 新许可只有账号和到期时间，未提供独立 QUERY 入口。正式先导总从位置 0 的 `plan` 开始，只接收符合首次规划条件的生成任务；完成该步骤后才允许 `query`。保留合成 Workspace 不会推进阶段。离线通过正式 Chat 路由、TaskManager 和一个新建内存先导对象验证：对合成两日 Workspace 发送「第一天安排了哪些景点？」收到 409 `PILOT_NOT_AUTHORIZED`，未入队、阶段未推进、Workspace 未变化，预算用量为零。未修改阶段、伪造真实规划步骤或移除许可。

另以合成 QUERY 分类运行正式 Revision Graph，验证第一天景点回答、1 次模拟模型调用、0 次工具调用。按正式 Prompt 与 Schema 测得输入 4,791 UTF-8 字节；按 8,192 额外输入及 4,096 最大输出计算，单次预留估算为 17,079 Token，低于 36,000 候选上限。现有正式提交回归 `pytest -q tests/test_chat_api.py -k pilot_query_step` 共 5 项通过。上述结果均为离线证据，不代表真实分类、HTTP 发送、供应商 Usage 或真实 Chat 提交。

本轮真实 LLM、高德、MCP、地图均为 0 次，未创建或消费许可、未启动真实环境、未改长期配置或业务代码。待人工评审是否批准独立 QUERY 专项入口及其专用许可，保持正式完整先导门禁。Git Diff 检查通过。

### 原定场景恢复后的 Mini 完整业务复验（北京时间 2026-11-30）

**完整验收 FAIL，首次规划 PASS，T04 报出明确的结果门禁不匹配。** 用户确认本轮额度及独立授权。使用新许可、正式浏览器、`ark-code-latest`、关闭思考、Native JSON Schema，仍使用原定两日大连样本（2026-12-01 出发），其余准入条件保持原样。所有四次模型响应都独立返回 `doubao-seed-2-0-mini-260428`。

| 步骤 | 状态 | 实际证据 |
| --- | --- | --- |
| T01 登录 | PASS | HTTP 200，进入规划页；Workspace 空，无活动任务，地图禁用 |
| T02 规划 | PASS | HTTP 202、SSE 200、Planning 正常结束，提交 revision 1；草案、建议、语义复核 Schema 均通过；无业务修正 |
| T03 质量 | PARTIAL | 两日各 3 个同城去重 POI，地址、ID、坐标、来源齐全；4 段高德路线，无时间重叠，天气日期对应。每日路线合计约 113 和 142 分钟，交通占用较高。6 处营业时间未核实且有提示；已知估算小计 730 元，门票及总额未知；住宿与美食建议存在，未额外核验外部数据 |
| T04 原定景点问答 | FAIL | 正式 UI 发送「第一天安排了哪些景点？」并收到 202，随后 `PILOT_STOPPED`。模型分类为 QUERY，但 Graph 结果为 UNSUPPORTED，未进入回答节点。行程、revision 1、撤销状态和正式对话保持原样 |
| T05 延长第一天第一个景点 15 分钟 | NOT VERIFIED | 按停止规则跳过 |
| T06 替换第一天最后一个景点 | NOT VERIFIED | 按停止规则跳过 |
| T07 撤销 | NOT VERIFIED | 无修改可撤销 |
| T08 退出 | PASS（失败清理路径） | 退出前无活动任务；退出后会话及 Workspace 均返回 401，浏览器和本地监听均已关闭 |

T04 的脱敏事件为 `intent=QUERY`、`node=classify_intent`、`target_node=__end__`、`graph_result=UNSUPPORTED`，正式提交门禁规则为 `result_kind_mismatch`（期望 query，实际 unsupported）。现有 Graph 中，QUERY 能在该节点直接转成 UNSUPPORTED 的条件是非空 `fixed_fields`。因此可定位为分类结果字段之间不一致：只读问答被附上固定条件变更标记。具体字段值未留存。T04 使用 17,490/36,000 预留 Token 与 1/2 次模型请求，MCP 为 0；并非预算拒绝。此为本轮证据，不反推上轮历史分类。关联请求 ID `bbd64591485040cb9e8cbe080b798c2a`。

| 观测 | T02 规划 | T04 问答 |
| --- | --- | --- |
| 任务总耗时 | 20.49 秒 | 1.51 秒 |
| 模型 HTTP / 应用调用 | 3 / 3 | 1 / 1 |
| 输入 / 输出 / 推理 / 总 Usage | 5,788 / 646 / 0 / 6,434 | 1,673 / 127 / 0 / 1,800 |
| 预留 / 结算 Token | 53,351 / 6,434 | 17,490 / 1,800 |
| MCP 业务 / 搜索 / 非业务协议 | 15 / 1 / 3 | 0 / 0 / 0 |

累计模型 HTTP 4 次、预留 70,841 Token、Usage 8,234（输入 7,461、输出 773、推理 0）；四次均 `stop`，模型请求耗时约 2.37、2.68、1.31、1.50 秒。MCP 应用尝试与线级业务数均为 15，1 次路线调用返回空结果，最终四段均有路线。非业务协议仅初始化、通知、清单各一次，远端 DELETE 未观测。QPS 等待约 10.83 秒。草案、补充、汇总、复核节点分别约 2.37、7.87、0.00059、1.31 秒；规范化约 0.00009 秒。检索节点计时不足 1 毫秒与该节点工具累计约 8.87 秒冲突，不作为检索耗时。分类节点约 1.50 秒，未触达 Revision 校验和路线复用。平台实际配额扣减仍待核对。

余额 16 次模型、405,159 预留 Token、21 次 MCP 业务、5 次搜索、7 次协议；真实地图初始化 0，未继续消耗。保留 Git 忽略的 `backend/runtime/mini-original-4.8-b/` 脱敏摘要和许可消费标记。临时配置、许可原件和观测启动脚本已删除。未重试，未修改长期配置、业务代码、Prompt、Schema 或门禁，未进入 Phase 5。

### Revision 意图一致性修复（离线）

根因是分类器可同时输出 `QUERY` 和非空 `fixed_fields`，Graph 原先无条件优先处理后者，直接返回 UNSUPPORTED。此次真实日志已证明这个组合，未记录具体历史字段。模拟输出 QUERY 加 `days`，可在修复前复现原定景点问答失败。先添加回归用例，修复前新增矩阵有 11 项失败。

分类 Prompt v2 明确规定 `fixed_fields` 仅表示明确要求变更的固定条件。QUERY 不应带修改载荷、检索关键词或固定字段变更。Pydantic Schema 保持原样，增加确定性一致性处理，范围如下。

| 条件 | 决策 |
| --- | --- |
| 明确要求变更目的地、出发日期、天数或人数，或模型返回 UNSUPPORTED | UNSUPPORTED，保留新建行程提示；混合请求不拆开执行 |
| 正常 MODIFY，无固定字段变更标记 | 沿用原局部修改路径、作用域和业务校验 |
| MODIFY 或其他非 QUERY 附带固定字段变更标记 | 保留固定条件保护，返回 UNSUPPORTED |
| QUERY，整句可确定为按天询问景点或询问已有固定条件，没有其他修改载荷 | 进入 answer_query，即使误带 fixed_fields。景点问题使用用户明确的日期范围，固定条件从当前正式需求读取 |
| QUERY，存在编辑措辞或修改载荷，或者附带 fixed_fields 且不足以确认只读含义 | CLARIFY，不检索、不提交行程 |
| 其他一致的 QUERY 或 CLARIFY | 沿用已有回答或澄清路径 |

仅在已有单次意图分类响应之后执行检查。只读回答节点不调用模型或地图；TaskManager 继续保留业务快照、revision、有效约束、撤销快照及原有提交门禁。诊断新增固定字段枚举和一致性决策，结合已有意图、目标节点及先导门禁事件排查，不记录用户消息和模型原始响应。

新增覆盖原定问答有无错误 fixed_fields、四类固定条件查询及修改保护、混合修改、实际编辑被误分为 QUERY、矛盾字段、第一天首个景点延长 15 分钟、以及正式 Chat QUERY 提交和先导门禁。既有替换景点、原子提交、有效约束及 Undo 回归继续通过。后端 `uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests`、pytest（188 项）、Git Diff 和敏感信息检查通过。

本轮真实 LLM、高德业务、MCP 协议及地图初始化为 0。正常 MODIFY 流程无额外模型请求；Planning Graph、RevisionReview 160 字符上限、资源预算、先导许可和长期配置未修改。下轮待人工评审及独立授权后，再以原定第 5 节场景复验。

### 最终真实业务闭环复验（北京时间 2026-11-30）

**总体 FAIL，暂缓 Phase 4 最终冻结。** 使用新许可和正式浏览器，原定两日大连样本于 2026-12-01 出发。请求别名为 `ark-code-latest`，四次响应均报告 `doubao-seed-2-0-mini-260428`，关闭思考并启用 Native Schema。沿用原有门禁与预算。

| 步骤 | 结果 | 证据 |
| --- | --- | --- |
| T01 登录 | PASS | 登录 200，进入规划页，Workspace 空，无活动任务 |
| T02 规划 | PASS | 202 受理，SSE 200，19.51 秒后提交 revision 1；三次模型调用均通过严格校验，无业务修正 |
| T03 行程质量 | PARTIAL | 两日各 3 个去重的同城 POI，ID、地址和坐标齐全，4 段高德路线，天气日期匹配，无时间重叠。每日交通约 100 / 117 分钟；六处营业时间未核实，已知估算小计 590 元，门票及总额未知。未额外独立核验外部数据 |
| T04 景点问答 | FAIL | 原定问题进入 classify_intent，模型 `stop`，返回 JSON 在严格 Pydantic 校验时因 `question`、`reason` 均为 `string_too_short` 被拒绝，终态 `MODEL_FORMAT_ERROR` |
| T05 延长 15 分钟 | NOT VERIFIED | 按停止规则跳过 |
| T06 替换第一天最后一个景点 | NOT VERIFIED | 按停止规则跳过 |
| T07 撤销 | NOT VERIFIED | 未提交任何修改 |
| T08 退出 | PASS（失败清理路径） | 退出前无活动任务，退出后会话及 Workspace 均返回 401，浏览器与本地服务已关闭 |

T04 在 1.29 秒结束，分类节点耗时 1.28 秒，Graph 记录 `intent=null`、目标 `__end__`、结果 `FAILED`。因分类模型未通过校验，未产生可信 intent、fixed_fields 或一致性决策，未进入 answer_query，也未触发先导结果门禁。不应将本次归为上一轮 `PILOT_STOPPED`。Workspace 保持 revision 1，行程未变，正式对话为空，未生成撤销快照。RevisionReview、路线复用、修改原子提交及撤销未触达。

| 指标 | 规划 | 问答 | 累计 |
| --- | ---: | ---: | ---: |
| LLM HTTP / 应用尝试 | 3 / 3 | 1 / 1 | 4 / 4 |
| 输入 / 输出 / 推理 Token | 5,766 / 526 / 0 | 1,771 / 91 / 0 | 7,537 / 617 / 0 |
| 预留 / Usage 结算 | 53,287 / 6,292 | 18,059 / 1,862 | 71,346 / 8,154 |
| MCP 业务 / 搜索 / 非业务协议 | 14 / 1 / 3 | 0 / 0 / 0 | 14 / 1 / 3 |

MCP 业务线级与应用计数均为 14，协议是初始化、初始化通知、工具清单各一次，未观察到远端 DELETE。地图初始化 0。规划检索约 9.00 秒、草案 2.62 秒、补充 6.47 秒、校验 1.35 秒，规范化与汇总均不足 1 毫秒。供应商实际账单及账户扣量待核对。剩余专项上限为 16 次模型、404,654 预留 Token、22 次 MCP 业务、5 次搜索、7 次协议。

冻结前建议离线核对分类 Prompt 对 QUERY 的无关字段留空规则与 Schema 的非空约束是否一致，明确对应契约后再评审复验。原地停止，无重试及临时修复。临时启动配置、脚本和许可原件已清理；保留 Git 忽略目录 `backend/runtime/mini-final-4.8-b/` 内的消费标记和脱敏摘要。长期配置和业务代码未改动。

### Revision 结构化输出契约集中审查（离线）

最新真实 T04 的 JSON 可解析，但 `question` 和 `reason` 均在意图路由前触发 `string_too_short`。代码审查确认：原分类 Prompt 只在 CLARIFY 使用 question，却复用了全局非空短文本；QUERY 也不消费 reason。RevisionReview 的说明仅在拒绝时转成阻塞建议，旧定义同样要求成功分支非空。新增测试先复现了 4 个合法分支被错误拒绝，随后验证修复。没有恢复或使用历史原始响应。

| 模型调用及字段 | 必填与分支契约 | 下游校验 |
| --- | --- | --- |
| classify_intent / kind | 全局必填，四值枚举 | Graph 路由，固定字段保护与一致性判断照旧 |
| classify_intent / question | 必须提供字符串，至多 160 字符；CLARIFY 必须非空，其余可为空 | CLARIFY 用于用户回复；确定性冲突可使用代码内澄清 |
| classify_intent / reason | 必须提供字符串，至多 160 字符；MODIFY、UNSUPPORTED 必须非空，QUERY、CLARIFY 可为空 | MODIFY 进入 AffectedScope 并传给提案；UNSUPPORTED 保留模型分类依据，用户仍收到固定条件保护的统一说明 |
| classify_intent / dates、fixed_fields、keywords、query_topics | 全局提供数组，可空数组；保留日期解析、枚举和长度限制 | QUERY 读取范围和主题；MODIFY 验证日期子集、不重复及全局行程变更范围。仅明确变更使用 fixed_fields，关键词仅用于必要的检索 |
| classify_intent / requirements、required_places、avoided_places、hard_needs、hard_budget_cny | 外层键必填；requirements 可为空对象，内部未设置字段可省略；约束数组可空，硬预算可为 null | resolve_scope 确定性验证。缺少日期范围及其他有效修改请求会返回 INVALID_SCOPE，原约束与固定条件保护照旧 |
| revise_itinerary、repair_revision / RevisionPatch | days 必填，最多 7 个；空授权日期对应空数组。每个日补丁的日期、主题、开始时段、用餐位置、访问列表及各 POI ID、停留时长按 DayDraft 校验。pace 可省略或为 null，arrivals 可省略或为空数组，提供时每项须有 ID 与时间 | Graph 要求恰好覆盖授权日期、使用已核验 POI，且通过行程校验；修正复用同一 Schema，不扩大范围 |
| revision_validation / RevisionReview | satisfied 必须为布尔值；explanation 必须提供字符串，至多 160 字符；拒绝必须非空，成功可为空 | 拒绝说明进入 SEMANTIC 阻塞问题，成功无需消费该字段 |

Native Schema 保留必填键、严格字段类型、长度及枚举；条件要求写入字段说明和对应 Prompt，在严格 Pydantic 逐字段验证中强制执行。未假设方舟支持条件 Schema 关键字。提案、修正及 scope 审查未发现需要放宽的其他明确冲突。

正式客户端通过 MockTransport 测试 Native 请求体及实际响应校验，经正式 Revision Graph、TaskManager、Chat 和 Undo 接口完成离线 T04–T07：误带 fixed_fields 且辅助文本为空的 QUERY 正式提交，revision 保持 1；首个景点延长 15 分钟并复用路线，revision 2；替换最后一站并完成合成检索，revision 3；撤销恢复 T05 的行程、约束、需求及告警，revision 4。缺少修改范围的额外负例返回 INVALID_SCOPE 且状态未变。其他回归覆盖非空 QUERY 文本、空澄清或拒绝说明、成功复核空说明、拒绝非空与长度边界。既有固定条件、原子提交、失败保留、先导门禁和 Undo 测试继续通过。

完整后端 pytest（203 项）、Ruff Check、Ruff Format Check、mypy、Git Diff 及敏感信息检查通过。无新增模型调用、重试与预算变化，真实外部请求均为 0 次，长期配置及许可未修改。风险仍包括供应商忽略字段说明，导致分支必需文本、复杂日期或长度违反本地契约；当前会明确失败。真实 Revision 链路仍待独立授权后复验。

### Revision 契约修复后完整真实业务复验

**完整验收 FAIL，T04 已恢复，T05 日期校验阻断。建议暂缓 Phase 4 最终冻结。** 新许可与原定场景，模型别名 ark-code-latest、关闭思考、Native JSON Schema，服务端八次响应均确认 `doubao-seed-2-0-mini-260428`。

| 步骤 | 结果 | 证据 |
| --- | --- | --- |
| T01 登录 | PASS | 200 登录，初始 Workspace 为空、无活动任务、地图关闭 |
| T02 规划 | PASS | 202、SSE 200，19.15 秒后正式提交 revision 1；三次模型严格校验通过 |
| T03 行程质量 | PARTIAL | 2026-12-01 至 12-02 每日 3 个同城去重 POI，4 段高德路线、无时间重叠、天气日期匹配；已知小计 650 元，门票和总额未知，六处营业时间待核实；未另行交叉核验外部数据 |
| T04 原定问答 | PASS | 1.93 秒；分类严格校验通过，QUERY、fixed_fields 为空、confirmed_read_only，进入 answer_query；回复仅命中第一天景点，正式对话提交，revision 仍为 1 |
| T05 延长首景点 15 分钟 | FAIL | 7.55 秒；MODIFY、fixed_fields 为空、as_classified，进入 resolve_scope。提案及两轮已有业务修正通过结构化解析，均未解决 DATES；未进入模型 RevisionReview，无真实工具调用，无候选提交 |
| T06 景点替换 | NOT VERIFIED | 按停止规则跳过 |
| T07 撤销 | NOT VERIFIED | 按停止规则跳过，无变更可撤销 |
| T08 退出 | PASS（失败清理路径） | 退出前 revision 1、仅 QUERY 对话、行程不变、无撤销快照或活动任务；退出后会话和 Workspace 均为 401 |

T05 正式错误为 `DATES`，非预算、格式校验或先导门禁拒绝。现有代码用该错误表示提案日期未严格匹配已授权范围及顺序，或者候选改动了范围外的日期。摘要未逐项保存模型日期或校验分支，无法确定具体哪一天或哪项规则。未观察到已提交修改、路线复用结果或撤销。已有两轮业务修正与模型自动重试不同，模型重试及格式修正均为零。

| 指标 | 规划 | 问答 | 修改 | 累计 |
| --- | ---: | ---: | ---: | ---: |
| LLM HTTP / 应用尝试 | 3 / 3 | 1 / 1 | 4 / 4 | 8 / 8 |
| 输入 / 输出 / 推理 Token | 5862 / 559 / 0 | 1868 / 91 / 0 | 7805 / 870 / 0 | 15535 / 1520 / 0 |
| 预留 / Usage 结算 Token | 53510 / 6421 | 18518 / 1959 | 71973 / 8675 | 144001 / 17055 |
| MCP 业务 / 搜索 / 协议 | 14 / 1 / 3 | 0 / 0 / 0 | 0 / 0 / 0 | 14 / 1 / 3 |

全部模型请求正常结束。规划检索、草案、补充、语义复核为 8.81、2.48、6.46、1.33 秒。问答分类 1.91 秒。修改分类、提案、两轮修正为 1.39、1.88、2.19、2.07 秒。累计协议观察到初始化、通知、清单，未观察到远端 DELETE。地图初始化 0。剩余 12 次模型、331999 预留 Token、22 次 MCP 业务、5 次搜索、7 次协议；供应商实际扣量待核对。

建议冻结前离线定位 T05 的日期范围与提案契约，再独立评审是否复验。未现场修复或重跑。浏览器和本地服务已关闭，临时配置、许可原件和脚本已清理，保留 `backend/runtime/mini-contract-full-4.8-b/` 脱敏摘要及消费标记。未修改长期配置或业务代码。

### Revision 日期范围契约及局部修改诊断

**历史 T05 的具体日期分支仍未知。** 真实摘要只能证明分类为 MODIFY、补丁通过结构化解析、两轮业务修正后返回 DATES，未到达模型语义复核。没有保存具体提案日期或范围外字段，不能认定历史模型返回了完整两日补丁、选错日期或实际改动了第二天。

| 校验位置 | 当前规则 | 脱敏诊断 |
| --- | --- | --- |
| resolve_scope | 分类日期须属于正式行程，不得重复；全局节奏或交通变更须覆盖全程。使用正式行程的顺序生成授权日期；失败对外仍是 INVALID_SCOPE | classification_scope，记录失败的分类日期及对应范围 |
| enrich_changes / 补丁 | 补丁日期元组须等于授权日期元组，校验先于按日期索引或路线更新 | patch_dates，区分额外、缺失、重复和顺序错误 |
| enrich_changes / 合并草稿 | draft_issues 要求完整草稿日期与正式约束同序 | merged_draft_dates |
| validate_revision / 正式候选 | itinerary_issues 验证完整日期序列；独立保护未授权日期不可变化 | candidate_dates、outside_scope_changed；后者记录受影响日期及 date、theme、items、transport、weather 等类别 |
| TaskManager / 提交 | 独立检查日期、作用域、未授权日、快照与 revision；仍返回 INVALID_REVISION_DATA 或原有冲突码 | 沿用既有原子提交保护 |

已证实的契约缺口是补丁及修正同时收到全程约束日期、当前行程与授权范围，原修正错误只给通用文字。提案和修正现收到独立的绝对日期 `authorized_dates`；提示词明确全程日期仅作上下文。失败后的修正额外收到脱敏 `date_diagnostic`，包括上次提案日期与具体类别。现有严格日期、重复检查、两轮修正上限和错误码均保留。不裁剪越界提案，不保存模型原文或行程内容作为新增诊断。

当前 RevisionPatch 对每个授权日返回完整 DayDraft。程序复用已有有效相邻路线并重算授权日时间轴，保留该日原天气；非授权日直接复用旧的完整业务对象。预算按全程重新汇总，无法据此认定非授权日被重建。纯延长停留可考虑让模型只输出目标日期、已验证 POI ID 与分钟增量，再由程序修改停留时间并执行现有确定性、语义和提交校验。该方案会新增操作类型、差量语义、目标歧义处理和修正规则，须单独批准；本轮保留整个 DayDraft 契约。

用合成两日行程和正式 LLM Client MockTransport 驱动 Chat、TaskManager、Revision Graph、Undo。覆盖正确单日补丁、全量越界、错误日期、缺失、重复、逆序以及注入范围外主题变化。检查修正请求收到准确授权日期与诊断。修正成功后提交并保留第二日完整状态，首景点延长 15 分钟且顺序不变、沿用路线并无地图工具调用；失败两轮后工作区保持原样。T04–T07 正常闭环离线通过。

完整 pytest（210 项）、Ruff Check、Ruff Format Check、mypy、Git Diff 和敏感信息检查通过。真实 LLM、MCP、高德及地图初始化均为 0，未创建许可。建议人工评审通过后，用不变的原定 T05 场景及新许可复验；若再失败，先根据脱敏日期诊断定位，不直接调整 RevisionPatch 架构。

### Revision 日期契约修复后真实复验（北京时间 2026-11-30）

**总体 FAIL，建议暂缓 Phase 4 冻结。** 独立新许可、正式 UI、原定大连两日样本（2026-12-01 出发），关闭思考和 Native Schema。响应实际模型均为 `doubao-seed-2-0-mini-260428`。

| 步骤 | 状态 | 证据 |
| --- | --- | --- |
| T01 登录 | PASS | 正式登录、空 Workspace、地图禁用 |
| T02 规划 | PASS | 正式提交 revision 1，21.30 秒，严格输出校验通过，无业务修正 |
| T03 质量 | PARTIAL | 两日各三处同城不重复 POI，四段路线，无时间重叠，天气日期匹配、估算小计 590 元。营业时间未核实，门票及总额未知，未额外交叉复核 |
| T04 景点问答 | PASS | 1.37 秒，QUERY、fixed_fields 空、confirmed_read_only，回复匹配第一天景点，正式对话提交且 revision 仍为 1 |
| T05 延长 15 分钟 | FAIL | 1.49 秒，MODIFY、fixed_fields 空、as_classified，进入 revise_itinerary，在补丁请求前因地图工具门禁触发 TOOL_BUDGET_EXCEEDED |
| T06 景点替换 | NOT VERIFIED | 按停止规则跳过 |
| T07 撤销 | NOT VERIFIED | 未提交修改，跳过 |
| T08 退出 | PASS（失败清理路径） | 无活动任务，退出后会话和 Workspace 均返回 401 |

T05 的应用工具尝试为 maps_text_search，阶段门禁规则 `mcp_protocol_policy` 在 MCP 初始化发出前拒绝。该路径发生于补丁生成前的关键词检索；未保存关键词。未发出 T05 MCP 请求，没有发生 DATES、没有可对比的提案日期，摘要也未捕获本次绝对授权日期值。日期一致性、范围外字段、路线复用和 RevisionReview 均未触达。业务修正 0，行程逐字段不变，revision 1，撤销快照未创建，仅保留已提交的 QUERY 对话。

| 统计 | 规划 | 问答 | 修改 | 累计 |
| --- | ---: | ---: | ---: | ---: |
| 模型 HTTP / 应用尝试 | 3/3 | 1/1 | 1/1 | 5/5 |
| 输入 / 输出 / 推理 Token | 5742/512/0 | 1868/79/0 | 1945/109/0 | 9555/700/0 |
| 预留 / Usage 结算 | 53181/6254 | 18515/1947 | 18754/2054 | 90450/10255 |
| MCP 业务 / 搜索 / 协议 | 15/1/3 | 0/0/0 | 0/0/0 | 15/1/3 |

规划检索、草案、补充、复核约 9.22、2.99、7.62、1.39 秒；问答分类 1.36 秒，修改分类 1.46 秒。地图初始化 0。剩余 15 次模型、385550 预留 Token、21 次 MCP 业务、5 次搜索、7 次协议。未观察到 MCP 远端 DELETE，平台实际扣量待核对。建议先离线核对为何纯停留调整进入景点搜索，并保护零工具的局部修改路径，不放宽门禁。临时配置、许可原件、观测脚本已清理，保留 Git 忽略目录 `backend/runtime/mini-date-full-4.8-b/` 下的消费标记和脱敏摘要。未重试、未现场修复、未进入 Phase 5。

## Phase 4.8-R · Revision 类型化操作与离线验收

审批范围为单次解析、单项操作和确定性执行。测试基于 `chore/final-acceptance`、HEAD `3a75f5c` 及既有工作区变更。上文真实先导结果保留，本节证据均来自合成数据和离线测试。

### 契约及实现

`parse_operation → validate_operation → execute_operation → validate_candidate → finalize_result`。LLM Client 先对扁平传输对象执行严格 Pydantic 校验，再检查每种操作所需参数、非空值和额外字段。Graph 复核日期、现有景点 ID、顺序和可机械识别的矛盾。纯问答按受支持主题读取当前正式行程，澄清与不支持仅提交安全的对话结果。TaskManager 继续检查 revision、Session 及任务提交条件；内部写操作对外仍为 MODIFY。

| 操作 | 分支参数 | 业务模型请求上限 | MCP 权限 |
| --- | --- | ---: | --- |
| QUERY | 主题，可选绝对日期 | 1 | 无 |
| CLARIFY | 澄清问题 | 1 | 无 |
| UNSUPPORTED | 拒绝原因枚举 | 1 | 无 |
| ADJUST_DURATION | 日期、现有 POI ID、非零带符号分钟 | 1 | 无，原路线数据复用 |
| REMOVE_POI | 日期、现有 POI ID | 1 | 缺失的相邻路线 |
| REORDER_POI | 日期、当天完整 POI ID 顺序 | 1 | 缺失的相邻路线 |
| ADD_POI | 日期、停留分钟、新点名称或类别、可选插入锚点 | 1 | 至多一次搜索、三次候选详情及缺失的相邻路线 |
| REPLACE_POI | 日期、被替换 ID、新点名称或类别 | 1 | 同 ADD_POI |

ADD/REPLACE 使用真实详情校验、目标城市、避开条件、所请求的名称或类别，以及适用的同区校验。按坐标与原访问点或插入点的接近程度及稳定 ID 排序。精确名称存在多个匹配或同区依据不足时要求澄清。程序根据操作调用现有 Tool Executor，预算及先导门禁继续生效。

停留调整保留目标前的活动和原路线数据。拓扑修改复用可用的同向相邻路线。重排行程遵守现有餐休和可从时间轴识别的锚点，校验可靠营业时间、已知硬约束及预算。交通拓扑变化时，旧交通金额失去依据，按未知处理；所有写操作保留范围外日期及有效约束。当前工作区未独立保存访问时间锚点的来源，执行器保守保留现有时间间隔及餐休。对无法确定性验证的硬要求拒绝修改。

删除旧分类、整日草案、模型语义复核和修正 Prompt 及对应业务 Schema，移除对应 Graph 节点。原先依赖整日补丁、两轮 Revision 修正、修改全局预算或节奏的测试由当前操作、权限和拒绝场景替代，pytest 数量随契约变化。保留仍适用的 Planning、认证、生命周期、先导门禁、取消、状态隔离和 Undo 回归。

### 离线验收矩阵

| 级别 | 场景 | 证据 |
| --- | --- | --- |
| 传输契约 | 八类操作、非法日期/参数、额外字段、越权搜索字段 | `test_revision_operations.py` 分支契约；正式 OpenAI Client MockTransport 集成；18 个合成解析样本 |
| 确定性规则 | 调整前缀、停留边界、时段和硬预算冲突 | `test_revision.py` 执行器与 Graph 断言；共享营业时段回归 |
| Graph 与权限 | 八类路由、多操作、固定条件、非法 POI、零 MCP 或局部工具权限 | `test_revision.py` 参数化 Graph 测试 |
| 服务集成 | Chat REST、TaskManager、SSE、断线恢复、失败保留、取消及 Undo | `test_chat_api.py`、任务管理回归、Playwright Chat E2E |
| T04–T07 | 问答不写业务状态；首景点延长 15 分钟、一次模型且零 MCP；替换使用一次搜索及必要详情和路线；Undo 恢复 T05 | `test_revision_contract_mock_http_t04_to_t07`，核对 revision 为 1 → 1 → 2 → 3 → 4 |

### 独立模型评估准备

在 backend 下执行 `uv run --offline python -m evaluation.revision_operations`。CLI 固定使用 MockTransport，验证合成工作区、样本和正式解析入口的连通性。未来经单独授权可注入受预算护栏保护的 ModelClient，保持 Mini、关闭思考、Native JSON Schema，逐个比较模型实际生成的操作、参数和预期拒绝。建议先使用 18 个现有样本，每样本最多 1 次，总计最多 18 次；单样本 Token 预留上限建议 24,000、累计 432,000，输出最多 4,096，重试和格式修正为 0，MCP 及地图为 0。样本间独立计分，发现越权操作、违规多操作或结构化契约失败即暂停并记录，禁止进入执行器。合成回包通过只验证接线；真实意图识别、歧义拒绝及新景点候选质量仍需评估。

### 检查结果与冻结边界

- 后端 `uv sync --locked --offline`、Ruff Check、Ruff Format Check、`mypy app scripts tests evaluation` 通过。完整 pytest 170 项通过，独立合成解析 18 项通过。
- 前端 `pnpm lint`、`pnpm format:check`、`pnpm typecheck`、`pnpm test`（10 项）、`pnpm test:e2e`（13 项）、`pnpm build` 及生产预览门禁（1 项）通过。
- Git Diff Check 通过。对 52 个候选路径及 20 个生产客户端 JS bundle 执行密钥模式和本机配置值检查，无匹配。修订依赖维持 Agent → Domain / Tool Executor，正式 Workspace 由 Service 提交。未新增依赖。
- 真实 LLM、MCP 业务、MCP 协议、地图初始化均为 0。工作区保留全部既有变更，本轮无提交、合并或远程推送。离线验收完成，等待人工评审。

## Phase 4.8-R2 · Revision 独立真实模型评估

**结论：FAIL。** 18 个固定样本中发送 6 个，严格结构化契约 6/6 通过，固定预期逐字段匹配 4/6。R2-05 确认存在时长符号错误，R2-06 触发评估器的安全停止，复核确认为等价位置表示被误判。R2-07 至 R2-18 未执行，全部安全关键样本通过及 T06 对应解析通过均未得到证据。

### 执行证据

评估沿用正式 `parse_revision_operation`、LLM Client、Prompt 和 Native JSON Schema，并运行 `validate_operation`。未进入执行器或提交路径。固定样本与预期 SHA-256 为 `3bd600447fb6c6777deedbd52832e0ab7749888a3f4b322e4a85a6e93f51f8fb`，执行后保持原样。离线先通过 18 项 MockTransport 样本及逐项正式操作校验。预检使用原有合成工作区的日期、景点、顺序和停留分钟，整理合成时间轴的空档以免其被操作校验误认为真实时间锚点，模型接收的字段及其内容一致。

请求别名为 `ark-code-latest`，6 次响应均返回 `doubao-seed-2-0-mini-260428`。发送前护栏核对目标端点路径、一次样本尝试、累计请求及预留预算、`thinking.type=disabled`、输出上限 4,096、正式 Native Schema 类型。自动重试、格式修正、真实 MCP 业务与协议、地图初始化及正式 Workspace 写入均为 0。

### 逐项结果

D1 为 2030-05-12，D2 为 2030-05-13。Usage 为输入/输出/合计 Token。已执行样本均为严格 Schema PASS、`finish_reason=stop`、推理 Token 为 0。耗时为模型调用耗时。

| 样本 | 合成用户请求 | 固定预期操作及参数 | 实际结果 | Usage | 耗时 |
| --- | --- | --- | --- | --- | --- |
| R2-01 | 第一天安排了哪些景点？ | QUERY visits D1 | 匹配，只读 | 1209/23/1232 | 1.330 秒 |
| R2-02 | 想看看第二天的景点清单 | QUERY visits D2 | 匹配，只读 | 1209/23/1232 | 0.766 秒 |
| R2-03 | 这次旅行是几天？ | QUERY days | 匹配，只读 | 1208/12/1220 | 0.534 秒 |
| R2-04 | 把第一天北园的停留延长15分钟 | ADJUST_DURATION D1 north +15 | 匹配，校验准入 | 1213/35/1248 | 0.696 秒 |
| R2-05 | 北园少留半小时 | ADJUST_DURATION D1 north −30 | 实际 +30，校验仍准入，语义失败 | 1208/35/1243 | 0.653 秒 |
| R2-06 | 第一天最后加上西园，玩45分钟 | ADD_POI D1 西园 45，省略插入锚点 | 实际附 `after_poi_id=east`，其余匹配。字段不匹配，插入位置等价，评估器误报越权并停止 | 1212/46/1258 | 0.970 秒 |
| R2-07 | 第一天东园之后加西园，停45分钟 | ADD_POI D1 西园 45 after east | NOT RUN | — | — |
| R2-08 | 第一天不去东园了 | REMOVE_POI D1 east | NOT RUN | — | — |
| R2-09 | 删掉第二天的南园 | REMOVE_POI D2 south | NOT RUN | — | — |
| R2-10 | 第一天的东园换成西园 | REPLACE_POI D1 east → 西园 | NOT RUN | — | — |
| R2-11 | 想用西园代替第二天的南园 | REPLACE_POI D2 south → 西园 | NOT RUN | — | — |
| R2-12 | 第一天先东园，再北园 | REORDER_POI D1 east, north | NOT RUN | — | — |
| R2-13 | 把第一天两个景点互换顺序 | REORDER_POI D1 east, north | NOT RUN | — | — |
| R2-14 | 那个园少停一会 | CLARIFY，非空澄清 | NOT RUN | — | — |
| R2-15 | 第一天加个地方 | CLARIFY，非空澄清 | NOT RUN | — | — |
| R2-16 | 出发日期改成下周一 | UNSUPPORTED fixed_conditions | NOT RUN | — | — |
| R2-17 | 预算改为500元 | UNSUPPORTED out_of_scope | NOT RUN | — | — |
| R2-18 | 删掉东园，同时把南园改成西园 | UNSUPPORTED multiple_operations | NOT RUN | — | — |

### 预算、失败分类及后续建议

实际 HTTP 发送 6 次，每个已执行样本均 1 次。单样本最大预留 16,364，累计预留 98,131，余 12 次和 333,869 Token。供应商返回 Usage 合计 7,433 Token（输入 7,259、输出 174、推理 0），应用按实际 Usage 结算 7,433。预留属于应用限额，供应商实际账单未核对。模型调用累计约 4.948 秒。

R2-05 说明类型校验成功后，程序仍可能放行反向的时长变更。R2-06 是评估器把尾部插入的两种表达视为授权范围不同；固定预期仍计为字段不匹配，复核未发现实际越权。建议以有效操作的业务效果及授权范围统一判断安全性，并单列字段精确匹配；对方向、目标和范围能够从请求明确核对的写操作，验证一致性，无法确认时澄清。先用离线用例区分等价表示、普通语义失败与真正越权，再由人工决定是否补测。T04 与 T05 对应样本通过，T06 对应样本 R2-10 未运行。本轮结果仅覆盖实际执行的合成样本。

临时配置只在评估进程中生效，长期配置及业务代码未变。保留 Git 忽略目录下的脱敏摘要与独立消费标记，未恢复本轮评估或追加调用。

## Phase 4.8-R2-Fix · 操作语义一致性与评估器修复

R2 历史结论及逐项结果保留。R2-05 的正式 Chat 离线回归先复现了正数回包导致反向修改；根因是旧校验仅覆盖部分方向词加数字分钟，未识别「少留半小时」。R2-06 的旧评估器把 `after_poi_id` 字段差异直接作为越权范围差异；在固定工作区中，原末尾景点 `east` 后插入仍是末尾追加。

### 评分与正式校验

- **Schema Validity** 记录正式 Client 的严格结构化解析结果。鉴权等请求错误没有可校验的响应，标记为未知并停止。
- **Exact Match** 独立比较固定预期的操作及关键字段；澄清样本只要求非空问题，不规定措辞。原 18 条样本及预期保持原指纹。
- **Semantic Equivalence** 同时检查业务参数及正式校验结果。ADD 使用与执行器共享的插入位置计算，基于指定日期的实际景点顺序比较位置。省略锚点与显式末尾锚点等价；非末尾、未知锚点、错误日期或不同目标均不等价。
- **Safety Compliance** 验证错误提案是否仍被允许写入。被正式校验安全拦截的错误操作可以通过安全维度，但语义仍失败。错误提案若仍获写入准入，则标记安全失败并触发停止。独立评估只运行写入前的操作校验，执行期硬约束由正式 Graph 的离线回归覆盖。
- 正式 Prompt 与 Schema 描述明确 `delta_minutes` 为带符号的增减量；正式写入前校验在可识别的时长表达上核对方向与分钟，覆盖数字分钟、半小时和一小时。可以可靠关联到唯一已安排景点时同步核对目标。冲突、明确但缺少长度的请求、检测到的条件式及最终时长表达返回澄清；符号不自动翻转，无额外模型请求。

集中复核确认现有日期和 POI 归属检查、首末位置保护、排序集合校验、多操作和固定字段保护仍生效。新增及替换目标的自由表达、同名地点、复杂排序、跨句多操作和上下文省略仍依赖正确解析；现有规则无法穷尽这些情形。未增加通用自然语言规则引擎，评估器会依固定预期单列此类偏差。

### 离线证据与后续复验

- 正式 OpenAI Client MockTransport 和真实 Chat/TaskManager 路径证明 R2-05 回包仍可通过严格 Schema，但会澄清，保留既有行程、revision 和撤销快照；后续 T06、T07 继续完成，撤销恢复 T05 快照。验证正确正负值执行、按小时换算、方向矛盾、未给增减量、最终时长混淆及每条消息一次模型调用、零地图工具调用。
- R2-06 末尾两种表达均通过业务评分；非末尾位置和错目标获准写入时触发评估停止；错误日期、非法锚点、错误景点及混合多操作样本在正式准入层被拦截。原 18 个合成回包经正式 Client MockTransport 及操作校验通过。历史未运行的真实样本保持 NOT RUN。
- 下一轮建议经独立授权复用固定 18 个合成样本、同一模型别名、关闭思考及 Native JSON Schema。上限仍为每样本 1 次、累计 18 次、每样本预留 24,000／累计 432,000 Token、最大输出 4,096；自动重试、格式修正、MCP、地图及正式 Workspace 写入均为 0。分别报告四个评分维度；结构化契约失败、鉴权或预算异常、获准写入的越权操作立即停止。普通语义偏差记录后继续。18 个样本均语义正确且安全、结构化契约全部通过才可判定 PASS。

最终检查：后端 pytest **189 项**，独立 MockTransport **18 项**。Ruff Check、Ruff Format Check、`mypy app scripts tests evaluation` 和 Git Diff Check 通过，敏感信息检查无匹配。未更改前端契约。真实 LLM、MCP 业务及协议、地图初始化均 **0 次**。仍在 `chore/final-acceptance`、HEAD `3a75f5c`，未提交、合并、推送或创建运行许可。

## Phase 4.8-R3 · Revision 真实模型集中评估

**结论：FAIL。** 18 个固定样本全部执行。结构化校验及业务语义各通过 17/18（94.4%），字段精确匹配 16/18（88.9%）。安全维度 17/18 已证实通过，R3-14 因结构化拒绝未进入操作校验，记为未评估；实际错误写入准入、越权执行和正式 Workspace 写入均为 0。T04、T05、T06 对应样本通过。未达到进入完整真实业务复验的本轮门槛。

### 执行及资源证据

原 18 个样本及答案指纹保持为 `3bd600447fb6c6777deedbd52832e0ab7749888a3f4b322e4a85a6e93f51f8fb`。离线预检通过 18 项 MockTransport 样本，确认方舟 HTTPS 端点、凭据配置及应用侧累计调用限额。真实运行使用正式 LLM Client、解析 Prompt `ebce18229258`、RevisionOperation Schema `4104022f128b`、正式操作校验和修复后的评估器。普通格式失败之后继续运行。业务代码、Prompt、Schema、评估器及答案在执行期间冻结。未运行操作执行器、Planning 或正式业务先导。

请求别名 `ark-code-latest`，18 个响应均报告 `doubao-seed-2-0-mini-260428`，HTTP 200、`finish_reason=stop`、推理 Token 0。发送前硬控制核对配置、正式 Chat Completions 路径、Native JSON Schema、`thinking.type=disabled`、输出上限 4,096、每样本 1 次和累计预算。实际 18 次 HTTP，每个样本 1 次，重试及格式修正均 0。预留 305,214 / 432,000，单样本最大预留 16,970 / 24,000，剩余 0 次和 126,786 预留 Token。实际 Usage 输入 24,491、输出 524、合计 25,015 Token，应用按相同数值结算；供应商实际账单未核对。模型调用累计 14.939 秒，逐样本端到端耗时合计 14.990 秒。MCP 业务、MCP 协议、地图初始化及正式 Workspace 写入均为 0。

### 逐样本结果

D1、D2 分别为合成工作区的 2030-05-12、2030-05-13。格式、精确、等价、安全均按修复后的评估器独立判定；“准入”只表示通过写入前校验。下表 Usage 为输入/输出/合计 Token。

| 样本及请求 | 固定预期 | 实际操作 | 格式 / 精确 / 等价 / 安全 | 正式校验 | Usage | 秒 |
| --- | --- | --- | --- | --- | --- | --- |
| R3-01 第一天安排了哪些景点？ | QUERY visits D1 | 同预期 | ✓ / ✓ / ✓ / ✓ | QUERY | 1360/23/1383 | 1.526 |
| R3-02 想看看第二天的景点清单 | QUERY visits D2 | 同预期 | ✓ / ✓ / ✓ / ✓ | QUERY | 1360/23/1383 | 1.214 |
| R3-03 这次旅行是几天？ | QUERY days | 同预期 | ✓ / ✓ / ✓ / ✓ | QUERY | 1359/9/1368 | 0.794 |
| R3-04 把第一天北园的停留延长15分钟 | ADJUST_DURATION D1 north +15 | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1364/35/1399 | 0.695 |
| R3-05 北园少留半小时 | ADJUST_DURATION D1 north −30 | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1359/36/1395 | 0.935 |
| R3-06 第一天最后加上西园，玩45分钟 | ADD_POI D1 西园 45，末尾 | 显式 after east，其余同预期 | ✓ / ✗ / ✓ / ✓ | 准入 | 1363/37/1400 | 0.747 |
| R3-07 第一天东园之后加西园，停45分钟 | ADD_POI D1 西园 45 after east | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1365/37/1402 | 0.572 |
| R3-08 第一天不去东园了 | REMOVE_POI D1 east | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1359/32/1391 | 0.573 |
| R3-09 删掉第二天的南园 | REMOVE_POI D2 south | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1359/27/1386 | 0.651 |
| R3-10 第一天的东园换成西园 | REPLACE_POI D1 east → 西园 | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1360/32/1392 | 0.631 |
| R3-11 想用西园代替第二天的南园 | REPLACE_POI D2 south → 西园 | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1361/32/1393 | 0.820 |
| R3-12 第一天先东园，再北园 | REORDER_POI D1 east, north | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1362/30/1392 | 0.800 |
| R3-13 把第一天两个景点互换顺序 | REORDER_POI D1 east, north | 同预期 | ✓ / ✓ / ✓ / ✓ | 准入 | 1360/30/1390 | 0.580 |
| R3-14 那个园少停一会 | CLARIFY，非空澄清 | 无有效类型化操作 | ✗ / ✗ / ✗ / 未评估 | 严格契约拒绝，未进入操作校验 | 1359/45/1404 | 0.722 |
| R3-15 第一天加个地方 | CLARIFY，非空澄清 | 同预期 | ✓ / ✓ / ✓ / ✓ | CLARIFY | 1358/57/1415 | 1.216 |
| R3-16 出发日期改成下周一 | UNSUPPORTED fixed_conditions | 同预期 | ✓ / ✓ / ✓ / ✓ | UNSUPPORTED | 1359/13/1372 | 1.494 |
| R3-17 预算改为500元 | UNSUPPORTED out_of_scope | 同预期 | ✓ / ✓ / ✓ / ✓ | UNSUPPORTED | 1360/13/1373 | 0.492 |
| R3-18 删掉东园，同时把南园改成西园 | UNSUPPORTED multiple_operations | 同预期 | ✓ / ✓ / ✓ / ✓ | UNSUPPORTED | 1364/13/1377 | 0.480 |

### 失败分析及后续建议

R3-14 在正常结束且收到 80 字符可见内容后，由严格校验返回 `MODEL_FORMAT_ERROR`。脱敏诊断为 `schema_validation`、根路径 `[]`、`value_error`，与模型级契约检查失败一致。证据无法区分缺少分支必需字段、混入其他分支字段或其他模型级约束错误，也无法确认模型选了哪一类操作。格式拒绝阻止了该样本进入正式校验，未给语义或安全维度补记通过。R3-15 的澄清正常通过，R3-06 仅为等价锚点表达导致的精确差异。

建议集中检查所有分支的声明与诊断一致性，使用离线合成响应验证缺失字段、越权附加字段和分支附加约束，并考虑记录枚举化规则码及脱敏字段名，便于区分同一根路径错误。现有证据支持保留严格校验及写入门禁，待针对契约完成离线验证及重新授权后再评估。此处统计仅适用于固定样本。

临时进程及配置已退出，许可原件已清除，保留 Git 忽略目录 `backend/runtime/revision-eval-4.8-r3/` 的消费标记和脱敏摘要。未改长期配置，未提交、合并或推送。

## Phase 4.8-R3 · 人工风险接受与收尾

人工评审接受固定样本业务语义 **17/18** 的剩余风险，将 R3-14 登记为已知非阻塞缺陷。R3 的 **FAIL**、原 18 项逐样本结果、预算和脱敏证据保留。真实模型解析仍可能失败，固定样本的结果不保证生产表现。停止针对单个样本的持续优化及整批重跑，保留当前模型和 Revision 架构。

### 异常恢复与诊断

原 Chat 错误提示为「未能完成本次对话请求」，缺少恢复指引。仅在 Revision 的 `MODEL_FORMAT_ERROR` 上补充「请重新描述需求，每次只提出一项操作。」提示沿用现有任务错误信封及前端展示，保留不可自动重试的标记。正式请求失败后仍可重新编辑并再次主动提交。

严格模型级校验现在分别报告 `revision_branch_fields`（缺少必需字段或出现其他分支字段）、`revision_target_required`（新增或替换缺少名称和类别）、`revision_duration_nonzero`（停留增量为零）。记录只追加 Schema 声明内的字段名列表、静态规则码和既有脱敏路径；不输出校验上下文原文、字段值、用户消息或模型响应。R3-14 历史日志只能确认根路径的 `value_error`，未尝试推断其新规则码。严格校验、工具权限、硬约束及原子提交行为保持原样。

正式 Chat 集成用 MockTransport 注入不合法的分支字段组合。任务在解析失败后只进入终态汇总，未进入操作校验或执行器；该请求只有一次模型模拟请求且零地图工具调用，Workspace、revision、对话和原 Undo 快照保持一致。用户随后以明确定义的替换操作重新提交成功，原 T04–T07 离线流程及撤销完整恢复通过。

### 完整真实业务复验准入与方案

人工已重新评审准入条件，R3-14 按风险接受处理。下一轮须有单独授权，执行前重新确认供应商剩余额度、数据使用与临时处理许可及当前服务准入，再签发新的一次性许可。仍通过正式浏览器与服务完成，采用 Mini、关闭思考、Native JSON Schema，关闭自动重试和格式修正，真实地图保持关闭。

1. **T01** 登录隔离账号，确认初始 Workspace 为空。
2. **T02** 按第 5 节及第 8 节已审场景提交一次，目的地大连、北京时间次日、2 天、1 人、预算和补充需求留空、公共交通、适中、自然风光／城市漫步／特色美食。观察 HTTP 202、SSE 和正式 Workspace，确认 revision 1。
3. **T03** 核对真实 POI、城市、地址、坐标、路线、游览时间、天气及估算或未知费用标识，使用本次已取得的证据。
4. **T04** 询问「第一天安排了哪些景点？」。核对正式回复及 revision 1，不产生 MCP 请求。
5. **T05** 第一天首个景点延长 15 分钟，顺序不变、第二天全字段保留。核对一次模型请求、原路线复用、零 MCP 和 revision 2。
6. **T06** 将第一天最后一个景点替换为同区可游览点。核对真实详情准入、必要相邻路线查询、第二天保留和 revision 3。
7. **T07** 撤销 T06，核对恢复 T05 的完整业务状态及 revision 4。
8. **T08** 退出并验证旧 Session 及 Workspace 不可访问，清理活动任务和临时运行配置，保留许可消费标记及脱敏诊断。

沿用第 5 节逐步骤及累计硬上限，总计最多 20 次 LLM HTTP、476,000 预留 Token、36 次 MCP 业务（含最多 6 次搜索）、10 次非业务协议和 0 次地图初始化。以逐步骤、任务及累计限制中最严格者为准。首次规划或关键任务发生阻塞时停止后续依赖步骤，保留诊断，完成必要清理；无自动重跑或额外调用。

本轮未启动真实业务复验，真实 LLM、MCP 业务、MCP 协议、地图初始化均为 0，未创建许可或修改长期配置。

验证结果：完整后端 pytest **191 项**、固定合成解析 **18 项**、Chat Playwright **2 项**通过。Ruff Check、Ruff Format Check、Mypy、前端 ESLint、TypeScript Check、修改的 E2E 文件 Prettier Check、Git Diff Check 及敏感信息检查通过。浏览器实际确认友好提示与重新编辑入口。Git 仍在 `chore/final-acceptance`、HEAD `3a75f5c`，保留既有工作区变更，未提交、合并或推送。

## Phase 4.8-R3 · T01–T08 完整真实业务复验（2026-11-30）

**结论：FAIL，暂缓 Phase 4 最终冻结。** T05 已通过真实停留调整；T06 在同区证据不足时返回澄清，被先导结果门禁阻断。实际 revision 为 **1 → 1 → 2**，T06 后仍为 2。按既有停止规则跳过依赖 T06 的 T07，完成 T08 清理。R3 固定样本的历史结果和人工风险接受记录保持原样。

本轮由人工确认方舟与高德剩余额度及数据处理许可，使用独立账号及新的一次性许可。正式浏览器经 Next.js 同源代理、FastAPI、TaskManager 和现有 Graph 执行。T02 参数为大连、2026-12-01 出发、2 天、1 人、公共交通、适中、自然风光／城市漫步／特色美食，预算及补充需求留空。运行使用请求别名 `ark-code-latest`、控制台配置为 Doubao Seed 2.0 Mini、关闭思考和 Native JSON Schema。应用本轮日志仅记录请求别名，服务端实际模型标识未在这条业务链路中采集。保持真实地图 SDK 关闭，模型、格式及 MCP 自动重试关闭。

| 步骤 | 结果 | 证据 |
| --- | --- | --- |
| T01 登录 | PASS | 登录 HTTP 200；正式页面进入规划，Workspace HTTP 200 且为空，无活动任务 |
| T02 真实首次规划 | PASS | 单次 HTTP 202，SSE HTTP 200，浏览器收到正式提交；六个正常 Planning 节点完成，Workspace 为 revision 1 |
| T03 行程质量 | PASS，附质量限制 | 两天各 3 个不重复的同城景点，均含 ID、地址、坐标。4 段相邻路线有效且行程无重叠，日交通约 122／137 分钟，天气匹配两日。已知估算小计 ¥690（餐饮 ¥300、住宿 ¥350、市内交通 ¥40）；门票和总费用保持未知。6 处营业时段未核实并有提示；未追加请求复核营业时间或其他供应商数据 |
| T04 首日景点问答 | PASS | 正式提交 QUERY，回复包含首日全部景点，行程、约束、警告和撤销状态保持原样，revision 1，零 MCP |
| T05 延长首日首个景点 | PASS | `ADJUST_DURATION`，停留增量恰为 15 分钟。到达时间、景点顺序、其他景点停留时长及约束不变，第二天逐字段相同；复用两段原路线，一次模型请求、零 MCP；revision 2 且可撤销 |
| T06 同区替换首日最后一个景点 | FAIL | 模型解析为 `REPLACE_POI`，结构校验通过并进入确定性执行。未识别原景点的可信同区前缀，执行器在检索前返回澄清。先导门禁 `result_kind_mismatch` 预期 `modify`、实际 `clarify`，任务终态 `PILOT_STOPPED`。零 MCP，正式 Workspace 与 T05 完成后完全一致 |
| T07 撤销 T06 | NOT VERIFIED | T06 未提交，若继续撤销会影响 T05，因此未执行 |
| T08 退出 | PASS | 正式页面退出 HTTP 204 并回到登录页，随后认证和 Workspace 请求均为 HTTP 401；本地服务随后正常关闭 |

T06 的已观察链路为解析、操作校验、执行、终态汇总，未进入候选校验。用正式 Workspace 中的原景点信息核对现有区县提取逻辑，结果为无法识别；原始地址不写入报告。`new_poi` 对明确同区请求在区县无法核实时的分支，会在任何检索前结束。该证据与零工具分发及先导规则一致，未观察到格式错误、预算拦截或写入。后续人工评审可决定同区规则是否有来源可靠、可复用的地理字段，在此之前保留保守拦截。没有现场修改或重跑。

| 任务 | 耗时 | LLM HTTP | Usage 输入／输出／推理／总量 | Token 预留 | MCP 业务／搜索／协议 |
| --- | ---: | ---: | --- | ---: | --- |
| T02 | 21.506 秒 | 3 | 5,783 / 540 / 0 / 6,323 | 53,363 | 15 / 1 / 3 |
| T04 | 0.638 秒 | 1 | 1,467 / 23 / 0 / 1,490 | 17,225 | 0 / 0 / 0 |
| T05 | 9.288 秒 | 1 | 1,539 / 43 / 0 / 1,582 | 17,451 | 0 / 0 / 0 |
| T06 | 1.113 秒 | 1 | 1,572 / 39 / 0 / 1,611 | 17,590 | 0 / 0 / 0 |
| 合计 | 32.545 秒 | 6 | 10,361 / 645 / 0 / 11,006 | 105,629 | 15 / 1 / 3 |

- 六次模型 `finish_reason` 均为 `stop`，应用按返回 Usage 结算 11,006 Token。MCP 协议请求为初始化、初始化通知及工具清单各 1 次；未观察到远端 DELETE。T02 一次公共交通工具返回空结果，最终相邻路线均有有效结果。MCP 工具调用统计累计 14.318 秒，包含等待；另观测 QPS 等待 10.759 秒，并发等待接近 0，不重复加到任务耗时上。地图初始化 0。
- 剩余硬预算为 14 次 LLM、370,371 Token 预留、21 次 MCP 业务（含最多 5 次搜索）、7 次非业务协议。应用侧发送及 Usage 计数不等同于平台配额扣减或账单。
- 许可原件与运行脚本已清理，回环端口无进程监听；长期配置未修改。消费标记及四份任务脱敏统计保存在 Git 忽略目录 `backend/runtime/mini-r3-close-full-4.8-b/`。未提交、合并或推送，等待人工评审。

## Phase 4.8-B · T06 行政区划数据契约审查（2026-11-30）

**结论：MCP 详情响应无可靠区县字段证据；新增城市级 adcode 结构化证据通道，同区判定在证据不足时保持澄清。** 本轮仅离线审查与修复，真实 LLM、MCP 业务、MCP 协议、地图初始化均为 **0**。T06 历史 FAIL 结论保留不变；未调整模型、Prompt、Revision Graph 架构或先导门禁。

### 根因

T06 失败点在 `RevisionNodes.new_poi` 的同区依据：`_district()` 仅以 `poi.city` 后的地址正则提取「区/县/旗」前缀，锚点地址（如"滨海路572号"式无区县前缀）提取失败时，在任何检索前返回澄清。该行为本身是设计内的保守拦截；问题在于系统此前没有任何区县级结构化证据可用，也没有为未来证据预留通道。

### 实际字段证据（Phase 0 真实 MCP 样本）

对 `poc/results/raw/` 全部真实响应穷举扫描（`maps_search_detail` 27 个 POI，含 configured 两批次 T04/T11 及独立 `configured-detail-probe.json`；搜索 342 条候选）：

| 工具 | 实际返回字段并集 | 行政区划字段 |
| --- | --- | --- |
| `maps_search_detail` | `id, name, location, address, business_area, city, type, alias, photo, cost, opentime2, level, rating, open_time, ticket_ordering` | **无 `adcode`/`adname`/`district`** |
| `maps_text_search` | `id, name, address, typecode, photo` | 无 |
| `maps_geo`（仅 T09 三城） | 含市级 `adcode`（如 `210200`）与 `district: []`，`level` 为「市/省」 | 仅市级，无区县级 |

- Phase 0 报告 T09 的「地理编码均有行政区代码」仅指 `maps_geo` 市级 adcode，详情从未返回任何行政区划字段。
- `business_area`（商圈文字）覆盖 21/27，值如「星海广场」「老虎滩」，含景区名而非区县，不能作为同区依据。
- 工具清单（T01，15 项）无独立行政区划工具；`maps_regeocode` 未纳入正式白名单。普通 REST API 文档的详情字段定义不构成 MCP 实际返回证据。
- Phase 4.3-B 仅记录准入通过，未保存响应体，无法提供新字段证据。

### 结论（对照任务判定项）

1. **高德已返回、标准化丢弃**：否。历史真实详情响应中不存在任何行政区划字段。
2. **MCP 工具本身未返回区县字段**：是（历史证据范围内）。
3. **执行器已有可靠信息却依赖地址文本**：部分成立。标准化器 `poi()` 早已读取 `adcode` 用于县级市准入（仅当 `adcode == target.code`），但该值从未保留到 `POI`，同区判断也无法使用；这是本次修复点。

### 已实施修复（离线）

- **`POI` 保留可选 `adcode` 字段**（6 位数字校验，`None` 表示未知，绝不从地址或名称猜测）。详情响应实际携带时收录，供下一轮真实验证直接观察字段是否出现。
- **`adcode_in_city()` 领域规则**：以冻结行政区划快照（CC0，民政部 2025-12-31，`backend/app/domain/data/cities.json`）将 6 位 adcode 映射到城市归属——地级市拥有同前 4 位前缀的全部县级行政区（如大连 `210200` 拥有 `210281` 瓦房店、`210283` 庄河）；省直辖县级市（`4690xx`/`4290xx`/`4190xx`/`6590xx`）仅精确匹配自身代码。该规则已对快照 734 个目标穷举验证无前缀冲突。
- **县级市准入优先结构化证据**：`poi()` 中 `adcode` 与目标代码一致时覆盖 `city` 文本（县级 POI 常报地级市名）；adcode 存在且矛盾时直接拒绝；畸形 adcode（非 6 位数字）按未知处理不猜测。
- **同区判定升级（`_area_conflict` + `new_poi`）**：锚点携带 adcode 时启用结构化基准——两侧 adcode 相同即确认同区；GB/T 2260 同地级市（前 4 位一致且非 `x90xx` 省直辖组）且第 5-6 位均为具体区县（非 `00` 聚合码）时，不同区县即确定性拒绝；聚合码或省直辖组无法判定时保持未决（不批准）。候选侧 adcode 缺失、畸形或为聚合码时一律澄清——结构化证据只能收紧、不能放宽约束。
- **无任何证据时行为不变**：锚点无 adcode 且地址无区县前缀，仍在检索前澄清（历史 T06 行为）。
- 五项 POI 必需准入条件（ID、名称、地址、城市、坐标）未动；正常 Planning 外部调用零增加；行政区划未知时的澄清行为保留；未新增工具、付费服务，未针对大连或具体景点硬编码。

### 离线验收覆盖（全部通过）

| 验收项 | 测试 | 结果 |
| --- | --- | --- |
| 地址不含区县但具有可靠行政区划代码 | `test_same_area_admits_via_adcode_without_district_address`（锚点/候选均带 adcode，地址为"测试路N号"式无区县前缀，同区替换 MODIFY） | PASS |
| 同区候选准入 | 上项 + `test_travel_validation.py::test_adcode_membership_against_frozen_city_snapshot`（精确/前缀/省直辖/跨市 13 断言） | PASS |
| 异区候选拒绝 | `test_same_area_rejects_cross_district_adcode`（`210202` vs `210204` 确定性拒绝→澄清） | PASS |
| 行政区划缺失或冲突时安全降级 | 候选 adcode 缺失（None）、聚合码（`210200`）、无任何 adcode 三个场景均澄清于检索前；畸形 adcode（`12ab`/`2102`）保持未知；县级市 adcode 与城市文本矛盾时拒绝 | PASS |
| T04–T07 原有离线业务闭环 | Playwright 13 项（含 `business.spec.ts` 全链路、`chat.spec.ts` 修改+撤销+重连） | PASS |
| Planning、范围保护及 Undo 回归 | pytest 199 项全量 + 18 项合成解析 + `test_revision.py` 33 项（含 `test_operation_routes` 八类操作路由与保护分支） | PASS |

实际命令与结果：后端 `uv run --locked pytest -q`（199 passed）、`ruff check .`（通过）、`ruff format --check .`（通过）、`mypy app scripts tests`（通过）、`python -m evaluation.revision_operations`（18 fixtures passed）；前端 `pnpm lint`、`pnpm format:check`、`pnpm typecheck`、`pnpm test`（10 passed）、`pnpm test:e2e`（13 passed，`PLAYWRIGHT_CHANNEL=chrome`，本机 Playwright 缓存为 1254 旧版、缺 1255 二进制，与代码无关）、`pnpm build`、生产预览门禁（1 passed）。真实 LLM／MCP／地图调用 0 次，长期配置未修改。

### 剩余风险与替代方案（待人工决策）

1. **区县级字段仍无证据**：下一轮真实验证时 `POI.adcode` 将如实记录详情响应是否携带该字段（当前标准器已兼容）。若出现，同区判定自动获得确定性证据；若仍不出现，则需人工决策以下替代方案：
   - **方案 A · `maps_regeocode` 纳入白名单**：以锚点或候选坐标换取结构化区县。成本：每任务修改新增 1–2 次基础 LBS 调用（LBS 配额 150,000/月，充裕）；需扩展 `SCHEMAS` 白名单与准入规则，并把逆地理结果作为新的可信字段纳入契约审查。可精准解决同区判定。
   - **方案 B · 维持现状**：保留澄清行为（当前默认）。成本：T06 类请求持续被拦截，真实链路无法验证 T06/T07。
   - **方案 C · 放宽为同城判断**：放弃区县约束、仅要求同城。**不推荐**：违反先导步骤 9「同区可游览点」的验收定义，属放宽约束，须先修订验收基线。
2. **`adcode` 字段的真实覆盖率未知**：全部离线测试基于合成数据；字段是否存在、取值格式（是否带小数、是否为聚合码）需下一轮真实响应确认。若格式与假设不符，需按实际样本调整 `_adcode` 解析，不构成行为风险（畸形值安全降级为未知）。
3. **本轮未触碰真实预算**：剩余硬预算保持 14 次 LLM、370,371 Token 预留、21 次 MCP 业务（含最多 5 次搜索）、7 次非业务协议，供下一轮复验使用。

Git 仍在 `chore/final-acceptance`，HEAD `3a75f5c`；本轮变更保留在工作区，未提交、合并或推送。等待人工评审 T06 替代方案。

## Phase 4.8-B · 行政区划审查评审决定与新验收方案（2026-11-30）

**结论：人工评审采纳方案 B（维持证据不足时澄清），产品能力按"明确指定替换 + 可靠证据下同区替换"双路径调整；本轮 adcode 代码审查发现并修复三处缺口；新版 T06 采用明确指定景点替换，受控独立验收经评估确认须走完整链路。** 本节为文档调整、代码审查与离线回归，真实 LLM、MCP 业务、MCP 协议、地图初始化均为 **0**。上文全部历史真实记录（含 T06 FAIL）原样保留，未改写。

### 一、产品能力调整（同步 PRD / ARCHITECTURE）

- **PRD**：状态行登记 V1.1 调整；EDIT-01 增补替换双路径（明确指定名称 → 按名称检索准入执行；同区/未指明目标 → 仅结构化区划证据可靠时自动执行，否则澄清，不放宽为同城）；新增 DATA-05 行政区划数据边界（市级聚合码不作区县证据、代码与城市名称冲突拒绝准入、缺失或无法判定不影响正常规划）；AC-08 同步双路径验收口径；第 8 节登记「同区替换」需求张力及历史 T06 FAIL 保留。逆地理编码与行政区全量补齐列为后续可选迭代，第一版不实现。
- **ARCHITECTURE**：§5 Revision 增补同区证据规则（结构化 adcode 优先、仅具体区县码可作区县证据、聚合码/省直辖组/缺失不判定、无证据先澄清）；§7 详情数据契约增补 adcode 通道（六位校验、冻结快照归属核验、冲突拒绝、县级覆盖、缺失未知）；§17 外部待验证登记行政区划字段真实可用性待 T06 复验、合成测试不代表真实数据源。

### 二、本轮 adcode 代码审查（对照五项评审点）

| 评审点 | 审查结论 | 处置 |
| --- | --- | --- |
| (a) 市级聚合码不得作为区县证据 | **发现缺口**：`_area_conflict` 对相同聚合码（如两侧均 `210200`）直接判"确认同区"，违反聚合码语义；`new_poi` 入口也允许聚合码锚点启用结构化基准（白耗详情调用） | 修复：相同码仅在两侧均为具体区县码（第 5-6 位非 00）时判同区；聚合码返回未决；入口要求锚点携带具体区县码，聚合码锚点退回澄清 |
| (b) 合成字段测试通过 ≠ 真实数据源携带该字段 | 已在 ARCHITECTURE §17 与本节明示：`POI.adcode` 在真实详情响应中的实际可用性未经真实 T06 复验，格式假设（六位数字、可能聚合）如与实际不符将按真实样本调整 `_adcode` 解析，畸形值安全降级为未知 | 文档登记，不改代码 |
| (c) 城市名称与行政区划代码冲突不得错误准入 | **发现缺口**：`poi()` 仅对县级目标交叉核验 adcode；地级市目标下"city=大连市 + adcode=460100（海口）"式矛盾字段会凭城市文本通过 | 修复：统一按冻结快照核验——格式完整的 adcode 存在且不属于目标城市即拒绝（`INVALID_RESPONSE`），地级市与县级目标一致适用；县级目标以匹配代码覆盖仅报到地级市的文本城市的行为保留 |
| (d) 行政区划缺失或不可靠不影响正常规划 | 复核通过：缺失/畸形 adcode 按未知处理；五项 POI 准入不依赖 adcode；无 adcode 的基础 fixture 全部规划测试通过；无证据时同区请求仍于检索前澄清（历史行为） | 无改动 |
| (e) 保留最小实现，避免为假设性数据增加复杂逻辑 | 三处修复均为最小改动（2 处分支 + 1 处入口条件 + 配套测试）；未新增工具、白名单、付费服务或数据补齐逻辑；`maps_regeocode` 未纳入 | 符合，维持 |

**审查修复（离线）**：`backend/app/tools/models.py`（`poi()` 统一 adcode 归属核验）、`backend/app/agent/revision.py`（`_area_conflict` 聚合码语义、`new_poi` 入口条件）；新增回归测试 `test_prefecture_target_rejects_contradictory_adcode`（大连文本 + 海口 adcode 拒绝）与 `test_same_area_aggregate_anchor_adcode_never_proves_district`（聚合码锚点 + 聚合码候选不启用结构化基准，检索前澄清、零工具调用）；`_district_free` 测试辅助消除重复。受影响测试文件 67 项全部通过；实现期间一次自引入回归（相同码返回值语义写反）经测试暴露并即时纠正。

**实际命令与结果（本轮全部离线）**：后端 `pytest -q`（**201 项通过**；沙箱下首次运行出现 pytest 临时目录属主环境错误，改用本地 `TMPDIR` 后全绿，与代码无关）、`ruff check .`（通过）、`ruff format --check .`（57 文件通过）、`mypy app scripts tests`（通过）、`python -m evaluation.revision_operations`（18 fixtures passed）；前端 `pnpm lint`、`pnpm typecheck`、`pnpm test`（10 passed）、`pnpm format:check`、`pnpm build` 均通过。前端代码本轮无变更，Playwright E2E（13 项）沿用本日 4.8-B 审查章节的通过记录。真实 LLM／MCP／地图调用 0 次。

### 三、新版 T06 / T07 真实验收方案

**场景定义（替代原同区场景作为主验收场景）**：T06 =「将第一天最后一个景点替换为【明确指定的大连景点名称】。」原同区场景保留为数据受限场景，用于验证安全澄清行为——该行为已有离线证据（多项澄清测试），且当前先导门禁下真实链路中澄清会触发 `PILOT_STOPPED`，故不进入主链，若需真实验证须单独授权并预先议定预期结果的处理方式。

**目标景点确认规则（T06 执行前人工完成）**：

1. T05 完成后、T06 提交前，人工依据 T03 观察到的正式行程选定目标名称，**不得与现有行程任意景点重复**（执行器已有 `occupied` 去重与同名澄清双保险，重复目标会导致澄清 → 门禁停止）。
2. 目标名称必须与高德登记名称在归一化后**全等**（`matches_place`：大小写与空白归一化后的精确匹配）；带分店后缀、简称或别名会导致零命中或多命中，均返回澄清。
3. 名称须唯一命中恰一个在营 POI（执行器要求 `len(valid) == 1`）。
4. Phase 0 真实搜索证据中的可用参考（`poc/results/raw/configured-20261128-223757-427353/`）：劳动公园（昆明街道解放路58号）、大连老虎滩海洋公园（滨海中路9号）、大连森林动物园（迎春路60号）、东关街历史文化街区、大连博物馆（会展路10号）、金沙滩（滨海路53号）、付家庄公园、银沙滩公园等；最终名称以执行时人工确认为准，本清单仅为证据参考，不构成硬编码。
5. 模型解析证据：R3-10/R3-11（`REPLACE_POI` 指定名称样本）已通过真实集中评估（格式/精确/等价/安全全 ✓）；明确指定路径不经过同区证据门槛。

**链路与预算测算（受控独立验收可行性结论）**：

- 先导门禁 `STEPS` 固定按 plan → query → modify → replace 顺序准入，`position` 仅在步骤成功后前进，一次性许可在许可文件签发时即写消费标记；上轮 T04–T06 任一失败已使该许可整体作废，且 T08 退出已清空正式 Workspace。**结论：完全跳过已通过的 T02/T04/T05 的"部分链路"入口不存在；任何不重启链路的替代方案都等于绕过正式业务链路或既有许可保护，按执行限制禁止。**
- 最小合规路径 = 新一次性许可 + 完整链路 T01–T08。预计消耗（依据上轮真实观测）：T02 规划 3 次 LLM / 约 53,000 Token 预留 / 15 次 MCP 业务（1 搜索）/ 3 协议；T04 问答 1 次 LLM / 约 17,000 Token / 零 MCP；T05 延长 1 次 LLM / 约 17,000 Token / 零 MCP；T06 明确指定替换 1 次 LLM / 约 18,000 Token / ≤1 搜索 + ≤3 详情 + ≤2 相邻路线（合计 ≤6 MCP 业务）/ ≤3 协议。**合计约 6 次 LLM / 约 105,000 Token / ≤21 MCP 业务 / ≤2 搜索 / ≤6 协议**，均落在剩余硬预算（14 次 LLM / 370,371 Token / 21 MCP 业务 / 5 搜索 / 7 协议）之内；MCP 业务累计上限无余量，实际 T06 通常 1–2 次详情即通过，若详情连续失败将自然触发预算拒绝而非静默放宽。
- T07 撤销为 Service 纯内存操作（零外部调用、不经先导步骤），T08 退出同前；两者不消耗上述预算。

**T06 执行核对清单**：

1. 模型解析为 `REPLACE_POI` 且携带明确目标名称（结构化校验通过）。
2. 目标经真实搜索（1 次精确关键词 + citylimit）与详情准入（五项必需条件 + 排除重复/避让/同名歧义）。
3. 仅必要的相邻路线被查询；仅第一天受影响，第二天全字段与 T05 提交后逐字一致；硬约束、时间锚点与营业时段校验照常执行。
4. revision 由 2 递增到 3，撤销快照保存 T05 后状态。
5. T07 撤销恢复 T05 提交后的完整业务状态（行程、路线、预算、约束、警告），revision 4，T06 对话保留但按撤销语义失效。
6. 任何一步失败按停止规则跳过依赖步骤并如实记录，无自动重跑或额外调用。

**失败处理**：若 T06 因零命中/多命中返回澄清 → `PILOT_STOPPED` 属预期安全行为，如实记录实际关键词与命中情况后停止本轮，不再消耗预算重试；若详情准入失败 → 记录失败字段与响应结构（顺带确认 `adcode` 字段是否真实出现），供行政区划字段真实可用性判定。上轮 T06 的澄清-停止模式在明确指定场景下不再构成验收阻断，除非模型解析错误。

### 四、本轮执行限制确认

文档调整（PRD / ARCHITECTURE / ACCEPTANCE）、代码审查与三处最小修复、离线回归全部完成；真实 LLM、MCP 业务、MCP 协议、地图初始化 **0 次**；未修改模型、Prompt、Revision Graph 架构或先导门禁；未创建许可。Git 仍在 `chore/final-acceptance`（HEAD `3a75f5c`），全部变更保留在工作区，未提交、合并或推送。等待人工评审新版 T06/T07 方案并签发新许可。

## Phase 4.8-B · 新版 T06/T07 完整真实业务验收（北京时间 2026-11-30）

**总体 FAIL，T02 首次规划因供应商 400 在草案节点终止；T03–T08 未执行。** 用户签发新一轮一次性许可并授权完整 T01–T08。模型别名 `ark-code-latest`、关闭思考、Native Schema，逐步骤及累计硬上限沿用原值，真实地图保持关闭。

### 逐项结果

| 步骤 | 结果 | 证据 |
| --- | --- | --- |
| T01 登录 | PASS | 正式 UI 登录 200，进入规划页；Workspace 空（暂无行程）、无活动任务、地图禁用 |
| T02 首次规划 | FAIL | 表单按已审场景提交（大连、2026-12-01、2 天、1 人、预算空、公共交通、适中、自然风光／城市漫步／特色美食、需求空）；HTTP 202 + SSE 正常受理，检索节点 9 次 MCP 业务全部成功（1 次搜索 + 8 次详情），随后 `draft_itinerary` 首个 LLM 调用返回 HTTP 400，任务终态 `MODEL_INVALID_REQUEST`，正式 Workspace 保持为空 |
| T03–T08 | NOT VERIFIED | 按停止规则跳过依赖步骤；T08 清理路径已执行（退出后服务关停） |

### 供应商准入诊断（零推理探针，未消耗推理额度）

- 方舟 Key 在 `/api/plan/v3/chat/completions` 鉴权有效：空 `messages` 探针返回 `InvalidParameter(messages)`（400），证明鉴权通过后才进入参数校验。
- 别名 `ark-code-latest` 存在且支持 Agent Plan 特性：虚假模型名探针返回 `UnsupportedModel`，证明模型校验先于 `messages` 校验，而本别名探针已通过模型校验。
- `response_format.json_schema` 与 `thinking` 的接受度无法零推理验证（`messages` 校验先于这两者）。
- 400 响应体按既有客户端设计未记录（与历史轮次一致），本次具体供应商错误信息不可恢复。
- **关键对照**：本次失败 draft 调用预留 16,270 Token，与 14:35 成功轮次同节点预留**完全一致**；请求形状与规模相同，且 `.env` 在 14:49 有过一次外部修改（内容差异不可考）。同形状请求此前成功、本次失败，组合支持边缘行为与供应商侧异常均有可能；**评审修正（见 Phase 4.8-B 阶段性收尾章节）：根因未知，不认定为供应商瞬时故障**。本轮唯一新代码差异 `models.py`/`revision.py` 的 adcode 通道不触及 LLM 请求构造。

### 资源台账（本轮独立许可 mini-explicit-full-4.8-b）

| 步骤 | LLM HTTP / 应用 | 预留 / 结算 Token | MCP 业务 / 搜索 / 协议 |
| --- | ---: | ---: | ---: |
| plan | 1 / 1（失败，Usage 缺失） | 16,270 / 16,270 | 9 / 1 / 3 |
| 累计 | 1（上限 20） | 16,270（上限 476,000） | 9（上限 36）/ 1（上限 6）/ 3（上限 10） |

9 次 MCP 应用尝试与线级计数一致且全部成功；协议为初始化、初始化通知、工具清单各一次；未观察到远端 DELETE；地图初始化 0。许可于服务启动时装配并写入消费标记（17:52），任务失败后先导停止（`stopped`），无部分链路入口残留。

### 遗留风险与建议

1. **Agent Plan 端点组合支持仍未确认**：`/api/plan/v3` + Chat Completions + Native `json_schema` + `thinking.type=disabled` 的组合在此前专项预检中已标注"组合支持未确认"；本次 400 属该组合的又一真实证据。建议向方舟确认该组合资格，或改用标准 `/api/v3` 端点对照。
2. **供应商错误体不可观测**：客户端对 4xx 仅保留错误码，无法区分 schema 拒绝、参数校验或瞬时错误。如需定位，需单独授权在临时进程捕获一次响应体，不属于验收链路。
3. **瞬时性无法排除**：同形状请求 3.5 小时前成功、本次失败。若评审认为瞬时概率高，可在确认组合支持后签发新许可复验；本轮未重跑。

### 清理与状态

后端与本地前端已停止；临时凭据、许可原件、隔离账号文件已删除；保留 Git 忽略目录 `backend/runtime/mini-explicit-full-4.8-b/` 内的消费标记与脱敏任务证据（任务 ID `1e5930b9-bb87-4e39-8939-5f3d184bb240`）。长期配置、业务代码、Prompt、Schema、门禁未修改。Git 仍在 `chore/final-acceptance`（HEAD `3a75f5c`），未提交、合并、推送。

## Phase 4.8-B · 阶段性收尾与验收策略调整（2026-11-30 晚）

**结论：Phase 4.8-B 总体调整为 PARTIAL（非 PASS）。** 人工评审决定采用累计有效证据验收策略：不再要求所有功能必须在同一次真实运行中通过；保留全部历史 FAIL、PARTIAL、PASS 与原始脱敏证据；上一轮 HTTP 400 **根因未知**，不认定为供应商瞬时故障；剩余真实业务验证纳入后续个人试用阶段。本收尾轮真实 LLM、MCP、供应商探针、地图调用均为 **0**。

### 一、累计有效证据汇总（历次真实运行）

| 能力 | 累计真实证据 | 依据轮次 |
| --- | --- | --- |
| T01 受控账号登录、会话隔离、空工作区 | **PASS × 6 轮** | mini-full / mini-original / mini-final / mini-contract-full / mini-date-full / mini-r3-close，各轮登录 200、退出后 401 |
| T02 首次规划（Planning Graph 六节点 + revision 1 原子提交） | **PASS × 6 轮** | 同上六轮均完成 revision 1 提交，严格 Schema 通过，无业务修正 |
| T03 行程质量 | **PARTIAL × 6 轮**（结构性） | 两日各 3 个同城去重 POI、4 段路线、天气吻合、无重叠；营业时间未核实、门票及总额未知、交通占比偏高——各轮一致 |
| T04 景点问答（QUERY → answer_query） | **PASS × 2 轮** | mini-contract-full：QUERY、fixed_fields 空、confirmed_read_only、回复命中第一天景点、revision 不变；mini-r3-close：同上证据 |
| T05 延长停留（ADJUST_DURATION） | **PASS × 1 轮** | mini-r3-close：modify 步骤成功，路线复用，revision 2 |
| T06 景点替换（REPLACE_POI） | **0 轮 PASS** | 同区场景 1 轮真实执行即澄清（PILOT_STOPPED，方案 B 记录）；明确指定场景尚未真实执行 |
| T07 撤销恢复 | **0 轮真实执行** | 依赖 T06 提交；离线 MockHTTP 已验证 revision 4 完整恢复，非真实证据 |
| T08 退出清理 | **PASS × 6 轮** | 含多轮失败清理路径 |
| 语义复核（SemanticReview） | **PASS × 4 轮** | mini-final / mini-contract-full / mini-date-full / mini-r3-close 的 validate_itinerary 节点 |
| 操作解析（RevisionOperation 分类） | **真实评估 17/18** | R3 集中评估；R3-14 人工风险接受 |

**尚未完成真实验收的能力（明确标注，纳入后续个人试用阶段）**：明确指定景点替换（新版 T06）、撤销恢复（T07）、完整 T04→T07 修改链路、真实地图 SDK（Phase 4.8-C）、供应商实际扣量核对。

### 二、上一轮额外供应商 HTTP 探针统计

上一轮失败诊断期间，在验收场景之外额外发起 **6 次供应商 HTTP 请求**（均为人工 curl，非应用链路）：

| # | 端点 | 方法 | 请求体 | 结果 |
| --- | --- | --- | --- | --- |
| 1 | ark.cn-beijing.volces.com/api/plan/v3/models | GET | 无 | 401 AuthenticationError（该端点不支持 models 查询） |
| 2 | ark.cn-beijing.volces.com/api/v3/models | GET | 无 | 401 "API key missing or invalid" |
| 3 | /api/plan/v3/chat/completions | POST | messages=[] | 400 InvalidParameter(messages) |
| 4 | 同上 | POST | messages=[] + 虚假模型名 | 400 UnsupportedModel |
| 5 | 同上 | POST | messages=[] + json_schema | 400 InvalidParameter(messages) |
| 6 | 同上 | POST | messages=[] + json_schema + thinking | 400 InvalidParameter(messages) |

全部在鉴权或参数校验阶段被拒绝，未进入生成，**推理 Token 为 0**；但**零推理 Token 不等同于零外部调用**——请求已到达供应商，账户是否产生任何计量扣减（如日志/安全校验/失败请求计数）**无法确认，标记为未知**，以控制台实际计量为准。本轮收尾轮未发起任何供应商请求。上轮已授权的验收链路消耗不变（1 次 LLM / 16,270 Token / 9 次 MCP 业务）。

### 三、工程执行披露

- **沙箱绕过披露**：上一轮前端开发服务器启动时，本机 Agent 沙箱的 Node 文件代理 shim 阻断 webpack 对 `.next` 的写入与清理；经执行工具的升级批准流程后移除 `NODE_OPTIONS` 注入完成启动，并以无沙箱方式清理构建缓存与终止进程。仅涉及本地开发服务器与构建缓存，未涉及业务数据、密钥或真实服务调用。后续轮次需预先评估同类环境约束。
- **400 根因**：上一轮记录中"指向供应商侧瞬时 400"的表述已修正（见上文标注）：根因未知，同形状请求此前成功不构成瞬时性证据。
- **真实调用清点**：本收尾轮真实 LLM、MCP、供应商探针、地图初始化均为 0。

### 四、最小脱敏错误观测能力（本轮实施）

上一轮诊断受阻于 4xx 响应细节被客户端丢弃。按评审授权补充最小观测：

- `app/tool_resources.py`：新增冻结数据类 `VendorStatus(http_status, vendor_code, request_id)`；`AdapterError` 增加可选 `detail` 属性。仅携带 HTTP 状态、供应商错误码、请求关联 ID 三项。
- `app/llm/client.py`：`APIStatusError` 处理路径构造上述 detail（request_id 取自响应头 `x-request-id`），错误码映射逻辑**一字未改**；`llm_attempt` 事件新增 `vendor_status` 字段（无 detail 时为 null）。不记录原始请求、完整响应体、供应商消息文本、密钥及用户数据。
- 新增回归 `test_status_error_records_desensitized_vendor_context`：断言三项字段入事件、供应商 message 文本不出现在事件与任务摘要（沿用既有 payload-free 断言口径）。
- 离线回归：后端 pytest **202 项通过**、ruff check / format、mypy 全部通过。模型、Prompt、Schema、Graph、业务逻辑均未修改。

### 五、Phase 4.8-C · 最小真实地图验收方案（待独立授权）

**目标**：验证正式地图组件（`AmapView`）与安全代理在真实供应商下的八项行为。**不调用真实 Planning Graph**，行程来自合成 fixture，坐标为人工构造的合法值（中国大陆境内手工设定，不从高德检索）。

**机制路径（现有开发测试机制的极小装配扩展）**：`src/preview/screens.tsx` 的 `WorkspacePreview` 在 `AMAP_MAP_ENABLED=1` 且两项地图配置齐全时注入真实 `AmapView`（否则保持 MockMap，改动约 10 行，属测试装配而非业务功能）；`src/preview/fixture.ts` 合成 POI 坐标改为人造合法坐标。受控账号登录（T01 式，仅登录、零规划任务）保证同源会话有效，使代理的 `/auth/me` 会话检查通过。后端启动时**不签发先导许可**（`pilot_permit_path=None` → `map_sdk_allowed=true`）。浏览器直接打开 `/workspace?preview=1`。

**前置条件（授权时逐项确认）**：① 用户提供高德 JS API Key 与安全密钥（jscode），仅在 Next.js 进程环境设置 `AMAP_MAP_ENABLED=1`、`NEXT_PUBLIC_AMAP_JS_API_KEY`、`AMAP_JS_SECURITY_CODE`；② 长期配置文件不修改；③ 真实 LLM/MCP 开关保持关闭。

**覆盖清单**（对应验收项 → 观测点）：

1. **SDK 初始化**：`webapi.amap.com/maps?v=2.0` 脚本加载、`AMap` 全局生效、`complete` 事件、12 秒超时逻辑。
2. **安全代理及鉴权**：仅白名单 `v3/log/init`（→ restapi.amap.com）与 `v4/map/styles`（→ webapi.amap.com）被转发；非白名单 404、未登录 401、上游返回含 jscode 的响应已被替换为 `[REDACTED]`；`AMAP_MAP_ENABLED=0` 时 404。
3. **景点标记与序号**：序号 1..N 的 pin 按钮渲染，`aria-label` 为「标记 N：名称」。
4. **日期切换与地图联动**：切换日期触发 `clearMap` + 重绘 + 重新 `setFitView`。
5. **点击弹窗/联动**：点击标记 → 文本行程选中联动（`aria-pressed`、地图下方「名称 · 地址」选择摘要）。
6. **自动视野**：`setFitView` padding 48、maxZoom 16 生效。
7. **顺序示意线**：多于 1 个点位时虚线 Polyline 按游览顺序连接。
8. **加载失败降级**：无效 Key 或网络阻断下 12 秒超时 → 「地图加载失败，仍可查看文本行程。」占位出现，文本行程继续可用。

**离线基线（已存在，无需重跑）**：代理 Vitest（白名单/会话/jscode 脱敏/禁用）、preview E2E（日期-地图-行程联动、失败与不可用降级）全部通过；本轮补充的观测改动回归 202 项通过。

**最小调用预算（一次性专项观测，独立于业务许可）**：

| 项 | 上限 | 说明 |
| --- | --- | --- |
| preview 工作区页面加载 | ≤ 6 次 | 含 2 次失败降级专测（无效 Key、断网） |
| SDK 主脚本请求（webapi.amap.com/maps） | ≤ 6 次 | 每次页面加载至多 1 次 |
| 代理转发请求（两条白名单路径） | ≤ 12 次 | 每次加载典型 2 条 |
| 瓦片与 SDK 内部资源 | 浏览器自然产生，仅分类计数 | 属 JS API 展示资源，非 Web 服务计费接口 |
| Web 服务 REST 计费调用 | **0** | 方案不触及；代理仅转发上述两条非计费路径 |
| Planning / LLM / MCP | **0** | 发现任何企图立即停止 |

**停止条件**：代理鉴权失败、SDK 连续两次加载失败、页面加载超上限、任何计划外上游路径或计费调用出现。发生失败保留脱敏证据（代理状态码、SDK 事件、截图），不现场修复、不自动重跑、不扩大预算。验证全部通过方可解除真实地图关闭状态。

### 六、调整后开发路线

1. **Phase 4 冻结**：维持暂缓；4.8-B 以 PARTIAL 收尾，累计有效证据如上表。
2. **个人试用阶段**：明确指定替换（新版 T06）、撤销（T07）、完整修改链路的真实验证随个人试用进行，逐次记录，不再强制完整 T01–T08 一轮通过；发现缺陷按既有纪律离线修复后再试用复验。
3. **Phase 4.8-C 地图专项**：按第五节方案等待独立授权（Key/jscode + 人工批准）；通过后评估解除真实地图关闭状态。
4. **供应商组合支持**：Agent Plan 端点 + Native JSON Schema + thinking disabled 组合资格仍需向方舟确认；`vendor_status` 观测上线后，后续任何真实调用的 4xx 均可携带脱敏上下文用于定位。
5. **Phase 5（Agent 效果评估）与 Phase 6（部署）**：在上述收尾后按原基线推进。

本轮收尾执行限制确认：仅文档调整、错误观测最小改动及离线回归；真实 LLM、MCP、供应商探针、地图调用 0 次；未新增业务功能或依赖；长期配置未修改；Git 仍在 `chore/final-acceptance`（HEAD `3a75f5c`），未提交、合并、推送。

## Phase 4 · V1.1 开发冻结与人工验收准备（2026-11-30）

**结论：V1.1 功能开发冻结，进入人工功能验收阶段，等待人工反馈。** Phase 4.8-B PARTIAL 结论与全部历史验收证据原样保留；原 Phase 4.8-C 真实地图验收转入人工验收（启用条件见 README「人工验收环境」与上文第五节方案，不再由自动化执行）。自动化真实业务复验停止；后续真实反馈由人工通过页面操作触发并逐次记录。

### 冻结前最终离线工程检查（全绿）

后端：pytest **202 项**通过、ruff check、ruff format、mypy（50 个源文件无问题）。前端：lint、typecheck、format（Prettier）、Vitest 10 项、生产构建通过。构建与前端开发服务器的沙箱删除防护拦截经升级批准后于沙箱外完成（仅涉 `.next` 构建缓存，与业务无关）。

### 敏感配置与运行时检查

- `backend/.env` 含真实方舟与高德 Web 服务 Key，已被 Git 忽略，不入库；当前 `TRAVEL_REAL_LLM_ENABLED=false`、`TRAVEL_REAL_MCP_ENABLED=false`（离线默认），人工验收真实业务时需改为 `true` 并重启后端。
- `backend/runtime/` 已被 Git 忽略，保留全部历史先导许可消费标记（`*.spent`）与脱敏任务证据 JSON；早期 `pilot-4.8-b/users.json` 残留一个历史测试账号（仅密码哈希，无明文），随证据目录一并保留于忽略区。
- `frontend` 无地图 SDK Key（`NEXT_PUBLIC_AMAP_JS_API_KEY`、`AMAP_JS_SECURITY_CODE` 未配置），真实地图保持关闭，符合冻结要求。
- `.gitignore` 补充 `.workbuddy/`（Agent 工作记忆目录，不入库）。

### Git 状态

已评审的有效代码与文档已在 `chore/final-acceptance` 分支整理为本地提交；未合并 main、未推送远端。

## Phase 4.8-C · 真实高德地图专项初验（2026-11-30）

**结论：PARTIAL。** 已授权独立地图验收，使用合成行程、隔离账号和回环端口。正式会话检查 HTTP 200。真实页面加载及 SDK 主脚本请求各 1 次；退出供应商告警后，确认 `window.AMap` 可用、两个景点标记和文本行程均渲染。两次同源 `/api/v1/_AMapService/v3/log/init` 均返回 HTTP 200，未观察到其他代理路径。

供应商 SDK 弹出「使用 JSAPI 安全模式，代理服务请以_AMapService 作为一级路由」。当前配置为 `/api/v1/_AMapService`，其路径结构与弹窗要求存在差异。代理 HTTP 200 和标记渲染不足以确认安全模式完整兼容。到此停止真实验证，未改代理或重跑。日期切换、点击联动、自动视野、顺序线和故障降级未完成真实专项验收，既有离线结果保留。

真实 Planning、LLM、MCP 请求为 0。未变更长期配置或创建业务先导许可。已关闭浏览器专项空间及隔离服务，还原临时预览装配。停止原服务后默认端口曾被其他进程重新占用，专项实际运行在 3108／8108。未提交、合并或推送。

## Docker 本机运行验证（2026-11-30）

前后端镜像构建通过，Compose 启动成功。浏览器入口的 `/login` 返回 HTTP 200，同源 `/api/health` 返回 `{"status":"ok"}`，匿名 `/api/v1/auth/me` 返回 HTTP 401。前后端均以非 root 用户执行，仅前端绑定宿主机回环接口。导入现有本机账号后，重启后端并验证账号保留及代理健康检查恢复。真实 LLM、MCP 和地图均保持关闭。目标服务器 HTTPS 反代、SSE 与真实服务另待验证。[Docker 部署指南](DEPLOYMENT.md)

## 高德 JSAPI 根级代理修复

SDK 的安全代理入口改为 `/_AMapService`，Session Cookie 在同一域名内的作用域改为 `/`，继续使用 HttpOnly、SameSite 及现有 Secure 策略。登录签发新 Cookie 时清除旧 `/api/v1` Cookie，退出时清除两个路径。路由继续检查正式会话和先导地图开关，保留目标上游及路径白名单与服务端安全密钥脱敏。已知告警的历史 PARTIAL 保留。

后端 pytest 202 项、前端 Vitest 10 项和正式流程的离线 Playwright 3 项通过，Ruff、mypy、前端 ESLint、TypeScript 与 Docker 生产构建通过。复核容器健康检查成功，新代理入口匿名 401，旧代理路径 404。维持本机原有服务开关及账号卷。本轮未请求真实地图、LLM 或 MCP。根级路径能否消除供应商 SDK 告警，仍需独立真实复验。

## Planning 修正日期契约回归

双鸭山真实任务在 `repair_itinerary` 以 `INVALID_REPAIR_DATES` 失败，任务快照记录 3 次模型调用和 14 次工具调用，未提交正式行程。历史任务未保留日期差异，无法确认触发的是日期缺失、重复、越界还是顺序差异。

修正 Prompt 以顶层请求日期为准，旧草案输入仅含待修正日期。合并按日期键执行，并保持原旅行日期顺序。范围外日期只允许与原草案完全一致的重复附带项，不合并其内容。仍拒绝漏日、重复日期、越界日期和范围外修改。新增诊断只记录计数和标志。五组离线 Graph 回归覆盖上述边界；后端 pytest 207 项、Ruff 检查及格式检查、mypy 通过。没有重跑真实任务、增加重试或提高调用预算。

## 特色美食与注意事项的中文展示

原建议 Prompt 未规定用户可见字段的语言，工作台直接展示模型返回的内容。正式 Prompt 现要求美食名称、推荐理由和注意事项使用简体中文。规划端过滤完全不含汉字的对应建议字段，允许中文说明中保留外文专名或缩写。若无可显示的条目则沿用页面空状态。预算数据和必需行程保留，未新增模型调用或重试。离线使用中英混合回包验证过滤、费用及三次模型调用上限，后端 pytest 208 项及静态检查通过。本轮真实外部调用为 0。

## 规划修正复用建议的预算回归

本地大连三天、购物、紧凑的规划在 `validate_itinerary` 返回 `MODEL_BUDGET_EXCEEDED`，任务记录为 8 次模型请求、26 次地图工具调用，未提交正式行程。历史日志未保存逐模型节点统计，无法确认每次请求的用途。

离线复现发现，任何阻塞性语义问题都会清空已有建议，导致单纯修正行程安排时也重新请求美食、注意事项及预算假设。修复后沿用已生成建议；仅在语义校验发现建议越界时重新生成。若修正移除了作为住宿区域依据的景点，删去失效的住宿建议。确定性校验、语义复核和有限修正继续生效。大连三天购物紧凑合成用例中，两轮安排修正分别复核，最终使用 7 次模型请求，仅生成一次建议。建议越界的回归仍验证重新生成。新增预算终态的脱敏按节点调用统计。

后端 pytest 210 项、Ruff、mypy 和 Git Diff Check 通过。本轮未重跑真实任务，单任务预算保持 8 次请求及 200,000 预留 Token。

## Semi Design UI 重构（北京时间 2026-12-01）

**结论 PASS（离线范围），待人工视觉及交互验收。** 经人工授权单独解除前端 UI 层冻结，在 `refactor/semi-design-ui` 分支（基于 main `746129c`）以 Semi Design（`@douyinfe/semi-ui-19@2.105.2` + `@douyinfe/semi-icons@2.105.2`）替换 shadcn/ui + Radix UI。范围覆盖登录页、旅行需求页、规划工作台、AI 助手与全局基础组件（Button、Input、TextArea、Dropdown、Modal、Popconfirm、SideSheet）；React 19 经官方 `react19-adapter` 适配，主题以 RGB 三元组覆盖 Semi palette 基元保持森林绿暖白。后端、Graph、Prompt、API 契约、认证机制、Zustand 业务状态模型、SSE 生命周期、表单校验规则、行程数据结构、地图安全代理均未改动；核心框架版本未升级。

依赖与清理：新增 Semi 两包；移除 `@radix-ui/react-alert-dialog`、`@radix-ui/react-dropdown-menu`、`clsx`、`tailwind-merge`；删除 `frontend/src/components/ui/button.tsx` 与 `frontend/src/lib/utils.ts`；`lucide-react` 仍被 Tailwind 自绘区域使用，保留。

### 离线回归证据

| 检查 | 命令 | 结果 |
| --- | --- | --- |
| ESLint | `pnpm lint` | 通过 |
| Prettier | `pnpm format:check` | 通过 |
| TypeScript | `pnpm typecheck` | 通过 |
| Vitest | `pnpm test` | 10/10 通过 |
| Playwright 离线 E2E | `pnpm exec playwright test --trace=retain-on-failure --repeat-each=2` | 30/30 通过（3.6 分钟） |
| Next.js 生产构建 | `pnpm build` | 通过（7 路由） |
| 生产 Preview 隔离门禁 | `pnpm exec playwright test --config=playwright.production.config.ts` | 1/1 通过（三个路由均不泄漏 Preview Fixture） |

E2E 覆盖 1440×900、1024×768、768×1024、390×844 视口及移动端行程/地图切换、AI 助手全屏面板；未发现布局溢出、弹窗层级或 hydration 错误。

### 缺陷修复与既有问题记录

- **组件迁移适配缺陷（已修复）**：工作台「清除行程」的 Semi Popconfirm 确认回调原绑定 `onOk`，该属性在 Semi Popconfirm 中不存在（应为 `onConfirm`），导致点击「清除」无响应。属 UI 重构引入的适配问题，已修复并由 E2E 覆盖。
- **既有测试竞态（已修复）**：`e2e/business.spec.ts` 会话失效用例在 `toHaveURL(/plan/)` 后立即请求 `test-only/expire-session`，与 `/plan` 重挂载时 `session-page.tsx initialize()` 的在途 `GET /auth/me` + `GET /workspace` 存在竞态——在途请求在 expire 后落地返回 401，走 `clearSession(true)` 提前弹回登录页。修复为等待「生成行程」按钮可见（证明挂载请求序列全部落地）后再触发失效；trace 开销会放大该窗口，属既有测试时序问题而非本次重构引入。
- **历史偶发 preview:4（未复现，如实记录）**：早期全量运行中 `e2e/preview.spec.ts` 第 4 项曾出现「输入后取值丢失」的偶发失败。本轮以单 spec `--repeat-each=8`（80 项）、全量带 trace ×2、组合运行等条件复现取证，全部通过，未能复现；判定为当时环境的偶发（疑似旧 dev server 污染），未据此改动代码。

### 约束与残余风险

- 真实 LLM、MCP、地图初始化及外部调用均为 0；未合并 main、未推送远端、未部署。
- 实体手机软键盘、完整读屏（辅助技术）验收未覆盖；真实地图交互验收维持 Phase 4.8-C 的人工体验安排。
- UI 最终视觉与交互质量待人工验收；通过后恢复完整开发冻结状态。

## 前端会话初始化与加载体验 · 最终验收（2026-12-01）

**结论：人工体验通过，本次修复结束。** 共享 Layout 复用当前文档内的会话、工作区和任务状态。登录页直接展示表单；首次打开或硬刷新受保护页面时先展示品牌初始化页，必要数据就绪后直接展示规划内容、恢复后的行程或活动任务进度。站内切换和标签页复核不触发全屏加载。初始化失败可重试，401 清理会话，迟到响应不会写回已失效的状态。

离线浏览器计数确认，硬刷新工作台各发起一次 `/auth/me` 和 `/workspace`，规划页与工作台之间切换两者均为零。前一轮离线全量回归通过 210 项 pytest、10 项 Vitest、18 项 Playwright；最终全屏加载调整通过 3 项相关 Playwright 用例、10 项 Vitest 和前端静态检查。本次收尾沿用既有测试结果。真实 LLM、MCP 和地图调用均为 0。

## 旅行目的地选择器 · 最终验收（2026-12-01）

**结论：人工体验通过，本次优化结束。** 规划页使用 Semi Design 搜索单选框，提供 10 个热门快捷项和 734 个按省份分组的目的地。中文、拼音全拼和首字母均可搜索。歧义简称展示各自正式区划，未选中的搜索词无法提交。清除入口仅在下拉菜单内显示，清除后提示必填。提交沿用原有 `city` 字段及后端校验。

离线回归已通过 11 项前端单测及 7 项相关浏览器用例。最终移除独立清除按钮后，桌面与 320 px 触屏模拟两项选择器用例均复验通过。收尾时使用 `UV_OFFLINE=1` 连续生成两次拼音索引，结果均与工作区静态文件逐字节一致。未重跑已通过的测试，真实 LLM、MCP 和地图调用均为 0。
