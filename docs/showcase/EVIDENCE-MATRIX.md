# 展示内容证据矩阵

源码依据以 `2d12678` 为准。下列「可公开候选」表示可起草一般性文字，仍等待仓库公开前审查。带真实结果的段落属脱敏候选。路径为仓库相对路径，原始数据不随规划复制。页面编号对应 [内容规划](CONTENT-PLAN.md)。

## 产品与系统

- **E01 · P01–P03 · 单城市工作台（当前，离线及累计真实先导，需脱敏）**。实现见 `frontend/src/features/travel-form/schema.ts`、`frontend/src/features/workspace/workspace.tsx`、`backend/app/domain/planning.py`。产品见 PRD `FORM-01`、`VIEW-01`，验证见 `frontend/e2e/business.spec.ts` 与 ACCEPTANCE「4.8-B 阶段性收尾」。历史两日样本有生成成功记录，票价或总额可能未知，不能推广为所有目的地完整覆盖。
- **E02 · P03/P13 · 搜索选择（当前，离线及人工验收，可公开候选）**。`frontend/src/features/travel-form/destination-select.tsx`、`cities.ts`、`backend/scripts/generate_destination_index.py`、`backend/app/domain/data/cities.json`。PRD `FORM-01`、UI-DESIGN「目的地选择」、`frontend/e2e/destination.spec.ts` 与 ACCEPTANCE「旅行目的地选择器」。734 个支持条目、10 个快捷项；同一数据源验证，索引预生成。名单长度不代表第三方 POI 覆盖。行政区划来源和授权另核。
- **E03 · P04/P05 · 实际技术栈与边界（当前，清单及离线构建，可公开候选）**。`frontend/package.json`、`backend/pyproject.toml`、`frontend/next.config.mjs`、`backend/app/main.py`。依据 ARCHITECTURE §2–3、ACCEPTANCE「Semi Design UI 重构」。前端是 Next.js App Router、React、TypeScript、Semi Design、Tailwind、React Hook Form/Zod、Zustand；后端是 Python、FastAPI、LangGraph、Pydantic、OpenAI SDK 与 MCP SDK。对外无需列私人模型账号或端点实例。

## 工作流与任务

- **E04 · P06/P08 · Planning（当前，离线及累计真实先导，需脱敏）**。`backend/app/agent/planning.py` 的 `plan_trip` 和 `PlanningNodes`，`backend/app/domain/planning.py`。依据 ARCHITECTURE §4、`backend/tests/test_planning.py` 及 ACCEPTANCE「4.8-B 阶段性收尾」「规划修正复用建议的预算回归」。主线七个已注册节点，成功可在六阶段完成，失败可走有限修正；修正按补充候选与否返回检索或补齐。产出候选由服务层提交。
- **E05 · P06/P09 · Revision 职责（当前，离线与部分真实，需脱敏）**。`backend/app/agent/revision.py` 的 `revise_trip`、`RevisionNodes`，`backend/app/domain/revision.py`、`revision_execution.py`。ARCHITECTURE §5、ACCEPTANCE「4.8-R 类型化操作」及 `backend/tests/test_revision{,_operations}.py`。一次模型请求预算将输入解析为一项类型化操作，禁模型重试和格式修正。程序阅读正式状态回答支持的主题，写分支验证授权日期和候选；澄清及不支持分支可短路。新增或替换才可按权限检索候选，删除或排序只补必要相邻路线。
- **E06 · P09/P11 · Revision 演进（历史与当前对照，离线与部分真实，需脱敏）**。历史 `3a75f5c` 与 `f02886c` 的修订模块，ACCEPTANCE「最终真实业务闭环复验」「Revision 日期契约修复后真实复验」「4.8-R 类型化操作」。历史整日草案、模型语义复核和修正节点后来移除。当前用单项类型操作和程序执行缩小写入面。没有可对照的生产延迟或实际成本数据。
- **E07 · P07/P12 · MCP 数据与门禁（当前，离线及历史实测，需脱敏）**。`backend/app/tools/mcp_client.py` 的 `TaskMcpClient`、`real_session`，`executor.py` 的 `ToolExecutor`、`DomainTools`，`models.py` 的 `poi`、`adcode_in_city`。ARCHITECTURE §7、`backend/tests/test_mcp_tools.py`、Phase 0 报告与 4.3-B 报告。限定调用和参数，搜索只产生候选，详情需验证 ID、城市、地址和坐标；路线及天气正常化，缺失保持未知。真实搜索/详情样本缺少可直接复用的区县字段，同区策略优先可靠具体 adcode，证据不足先澄清。
- **E08 · P09/P10 · 提交、取消与撤销（当前，离线与部分真实，需脱敏）**。`backend/app/services/task_manager.py` 的 `TaskManager.commit`、`backend/app/task_api.py`、`backend/app/state.py`。ARCHITECTURE §8–10、`backend/tests/test_task_management.py`、`test_chat_api.py`、`frontend/e2e/chat.spec.ts`。核对 Session、任务资格和基线 revision 后原子提交；撤销恢复最近可撤销修改前的业务状态，保留对话记录。明确指定替换及撤销没有完整真实链路通过记录。
- **E09 · P10 · SSE 和会话体验（当前，离线及人工验收，可公开候选）**。`backend/app/task_api.py` 的 `event_stream`、`backend/app/state.py`，前端 `frontend/src/features/session/session-lifecycle.tsx`、`session-state.ts`、`use-task-stream.ts` 和 `frontend/src/components/app-loading.tsx`。ARCHITECTURE §8–10、UI-DESIGN §5、`frontend/e2e/session.spec.ts`、`business.spec.ts`、ACCEPTANCE「前端会话初始化」。工作区可发现活动任务；SSE 处理序号、断线游标与回放，布局共享内存会话并去重，硬刷新初始化一次。浏览器请求次数只按已记录的离线环境披露。

## 评估、可靠性与发布边界

- **E10 · P05/P11/P12 · 模型契约（当前，离线及特定真实场景，需脱敏）**。`backend/app/llm/client.py` 的 `OpenAITransport`、`ModelClient`、`backend/app/tool_settings.py`、`backend/tests/test_llm_client.py`。ARCHITECTURE §6、ACCEPTANCE 的 SemanticReview 复核和 R3。按设置使用原生 Schema 或提示内 JSON 契约，再严格校验；重试和格式修正受任务配置约束。原生 Schema 被明确拒绝时不能概括为自动降级重发。独立评估结果不能外推所有端点和模型。
- **E11 · P11/P14 · 评估案例（历史实验与当前回归，真实与离线分列，需脱敏）**。`backend/evaluation/revision_operations.py`、`backend/tests/test_revision_operations.py`、`test_planning.py`。ACCEPTANCE「4.8-R3」及人工风险接受章节记录固定样本语义 17/18，原判 FAIL 保留；R3-14 根路径模型级校验失败，具体缺项未确认。「规划修正复用建议的预算回归」记录离线修正结果；历史真实任务缺少逐节点开销，无法确认每次调用用途。4.8-B 整体 PARTIAL，后续 HTTP 400 根因未确认。
- **E12 · P12/P13 · 预算、认证和隔离（当前，离线及历史真实先导，需脱敏）**。`backend/app/tool_resources.py`、`tool_settings.py`、`pilot.py`、`users.py`、`auth.py`、`main.py`，`backend/tests/test_contract_budget.py`、`test_tool_resources.py`、`test_auth.py`。ARCHITECTURE §8–11、§14、ACCEPTANCE 资源台账。区分预留与实际用量、任务与累计约束、MCP 业务与协议。Argon2id 和 HttpOnly Cookie 等为实现事实；公网强制策略与账单一致性无结论。
- **E13 · P13 · Docker 和测试（当前，离线，可公开候选）**。`compose.yaml`、`compose.dev.yaml`、`compose.test.yaml` 及两端 Dockerfile、`backend/tests/browser_app.py`。开发覆盖启用真实服务且要求运行时配置，前端 Fast Refresh 与后端 reload；独立 Test 禁用网络，运行合成模型与工具传输。生产基线为构建产物与单 Worker，无远程环境验收证据。验收次数按各自记录版本引用。
- **E14 · P04/P07/P14 · 地图（当前实现与历史专项，离线＋真实 PARTIAL，公开授权待确认）**。`frontend/src/features/workspace/amap-view.tsx`、`frontend/src/app/%5FAMapService/[...path]/route.ts`、`frontend/tests/map-proxy.test.ts`、`frontend/e2e/business.spec.ts`。ACCEPTANCE「真实高德地图专项初验」「高德 JSAPI 根级代理修复」。旧入口曾真实渲染标记并触发告警；现根级入口有离线证据，真实 SDK 告警消除和完整真实交互尚未确认。
- **E15 · P01/P14 · 静态展示站与公开源码（未来规划，未验证，待确认）**。以本期内容规划和公开审查计划为依据。Astro Starlight、Pages、域名、仓库公开和项目许可证目前均待后续准入。源码公开前不对外承诺授权方式或站点链接。

## 文档与实现差异

- **D01 运行模式**。README「核心功能」「本地开发」仍以默认离线与宿主机步骤概括。实际 `compose.dev.yaml` 打开真实 LLM、MCP、地图，`compose.test.yaml` 才是隔离的无网络测试入口。DEPLOYMENT「本地启动」侧重基础 Compose，应区分两套启动语境。
- **D02 问答的模型成本**。README「核心技术亮点」的问答零模型表述只能用于程序生成答案这一步。`revise_trip` 默认仍先进行一次受预算约束的模型解析，QUERY 回答和该分支无 MCP。
- **D03 反代与地图**。ARCHITECTURE §14 的 Nginx 说明属于部署方案。当前 Compose 由 Next.js 同源代理连 FastAPI，地图位于根级代理路径。历史真实地图记录测的是旧路径，不能用于证明根级路径已真实验证。
- **D04 阶段记录**。历史测试计数、模型参数和规划节点数量各有时间范围。Planning 成功路径六阶段与七个注册节点可以同时成立。4.8-C 的早期待测描述之后已有受限 PARTIAL，不能抹去现存缺口。
