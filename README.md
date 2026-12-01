# Travel Agent Assistant

基于 LLM 与高德地图的 AI 旅行规划助手：输入城市与日期，自动生成国内单城市 1～7 天行程，并通过 AI 对话完成问答与局部修改。个人作品集项目，V1.1 已开发冻结。

工程案例与实现说明另见静态文档站：<https://showcase.example.invalid>。文档站只发布 `website/` 的静态构建产物，不运行本仓库的业务应用，也不调用真实 LLM、MCP 或地图服务。正式方案为托管平台 Nginx 静态托管。部署与回滚见 [发布记录](docs/showcase/PHASE-5-RELEASE.md)。

## 项目定位

面向出发前安排国内单城市短途旅行的个人用户。通过表单提交城市、出发日期、天数与偏好，系统调用真实地图数据生成包含每日景点、交通、住宿、天气与预算的行程，在工作台查看后用自然语言调整，例如「第二天下午多停留一小时」「把鼓楼换成南锣鼓巷」。设计目标：单机可运行、真实数据可验证、外部调用有预算、失败与取消可恢复，技术选型与边界见 [技术架构](docs/ARCHITECTURE.md)。

## 核心功能

- **预置账号登录**：Argon2id 口令散列与 HttpOnly 会话 Cookie，无开放注册
- **行程规划**：国内单城市 1～7 天，输出每日时间轴（景点、餐饮、休息）、真实 POI 与路线、天气、住宿建议及预算汇总
- **AI 行程助手**：自然语言问答、澄清、延长停留、增删景点、景点替换、调整顺序与时长，修改只影响目标日期
- **单次撤销**：恢复最近一次成功修改前的完整业务状态，保留聊天记录
- **任务管理**：SSE 实时进度、主动取消、断线重连（Last-Event-ID）、刷新后恢复活动任务
- **真实/离线双模式**：默认离线合成数据，真实 LLM 与高德 MCP 须显式开启

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Next.js 15（App Router）、React 19、TypeScript、Semi Design + Tailwind CSS 4、Zustand、React Hook Form + Zod、Vitest、Playwright |
| 后端 | Python 3.12、FastAPI、LangGraph、MCP SDK、OpenAI SDK、Pydantic v2、uvicorn |
| 存储 | JSON 账号文件（Argon2id）、进程内状态 Store，无外部数据库 |
| 质量 | Ruff、mypy（strict）、pytest、ESLint、Prettier、Playwright E2E |
| 外部服务 | 方舟（OpenAI 兼容）LLM、高德 MCP、高德 JS API 2.0 |

## 技术架构

```mermaid
flowchart LR
    UI["Next.js 前端<br/>登录 · 表单 · 工作台"] -->|"同源 /api/v1 · /_AMapService"| API
    subgraph BE["FastAPI 后端"]
        API["REST + SSE"] --> TM["TaskManager"]
        TM --> PG["Planning Graph"]
        TM --> RG["Revision Graph"]
        PG --> MC["ModelClient"] & EX["Tool Executor"]
        RG --> MC & EX
    end
    MC --> ARK["方舟 LLM"]
    EX --> AMAP["高德 MCP"]
```

- **Planning Graph**（首次或整程生成）：`normalize_requirements → retrieve_pois → draft_itinerary → enrich_itinerary → finalize_itinerary → validate_itinerary → repair_itinerary`，修正最多 2 轮；Graph 只返回候选，由 TaskManager 原子提交到工作区。
- **Revision Graph**（对话修改）：`parse_operation → validate_operation → execute_operation → validate_candidate → finalize_result`。LLM 只负责把一句话解析为一个严格校验的类型化操作，执行、校验与提交全部确定性完成。
- 浏览器业务请求与高德 JS SDK 请求均走前端同源代理，安全密钥仅存于服务端。

## 核心技术亮点

1. **结构化操作解析与确定性执行**：Revision 将用户消息解析为 8 种类型化操作（QUERY、CLARIFY、UNSUPPORTED、ADJUST_DURATION、ADD_POI、REMOVE_POI、REPLACE_POI、REORDER_POI），全部经 Pydantic 校验；问答由程序直接从正式工作区渲染，不调用模型与地图。
2. **统一资源治理**：模型与地图调用共享任务级截止时间；Tool Executor 提供调用预算、限流、超时与重试，高德侧仅开放 6 个白名单工具并核对请求 Schema。
3. **数据诚实性**：区分已验证、估算与未知三类数据；无来源的门票价格保持未知而非编造，硬预算无法验证时阻止交付。
4. **状态一致性**：单 Worker 执行槽（每账号 1、全局 2），工作区级锁与提交前复核（用户、会话、任务、revision），失败与取消保留原状态，支持单次撤销快照。
5. **地图安全代理**：根级 `/_AMapService` 同源代理校验 Session 与路径白名单后转发 SDK 请求，响应中脱敏安全密钥。
6. **离线优先测试链路**：默认注入合成 LLM 与地图传输，E2E 覆盖登录、规划、SSE、修改、撤销完整链路，测试不消耗真实额度。

## 快速开始

### 运行模式

| 模式 | 启动方式 | 外部服务 |
| --- | --- | --- |
| 默认 | `docker compose up` | 真实 LLM、MCP 与地图默认关闭，使用注入的合成传输 |
| 开发 | `docker compose -f compose.yaml -f compose.dev.yaml up` | 真实 LLM、MCP 与高德地图开启，须自备密钥 |
| 离线测试 | `docker compose -f compose.test.yaml up` | 无网络命名空间，合成上游，不产生真实调用 |

开发模式会实际调用方舟 LLM、高德 MCP 与高德 JS API，费用由对应供应商账户按实际用量结算。未配置密钥时启动会直接失败，不会回退到合成数据。是否启用真实服务由使用者自行决定，本仓库不附带任何作者凭据。

### Docker 运行

```sh
docker compose up -d --build --wait
curl -fsS http://localhost:3000/api/health
docker compose exec backend python -m scripts.manage_users add <用户名>
```

访问 http://localhost:3000/login 。真实服务默认关闭；服务器部署、HTTPS 与账号导入见 [部署指南](docs/DEPLOYMENT.md)。

### 本地开发

依赖：Node.js 20.19+（或 22.12+）、pnpm 9、Python 3.12、uv。

```sh
# 后端（backend/）
cp -n .env.example .env
uv sync --locked --python 3.12
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers

# 前端（frontend/）
cp -n .env.example .env.local
pnpm install --frozen-lockfile
pnpm dev
```

质量检查在各自目录内执行：后端为 `ruff check`、`ruff format --check`、`mypy`、`pytest`；前端为 `pnpm lint`、`pnpm typecheck`、`pnpm test`、`pnpm build`。E2E 用 `pnpm test:e2e`，仅使用本地服务，不消耗真实额度。

### 环境变量与真实服务配置

真实 LLM 与高德 MCP 默认关闭，须显式开启并配置密钥（写入 `backend/.env` 或启动前导出）：

```dotenv
TRAVEL_REAL_LLM_ENABLED=true
TRAVEL_LLM_BASE_URL=<OpenAI 兼容端点>
TRAVEL_LLM_API_KEY=<密钥>
TRAVEL_LLM_MODEL=<模型名>          # 代码默认 glm-5.3-flash；已真实验证为 doubao-seed-2.0-mini（方舟 Agent Plan 端点）
TRAVEL_REAL_MCP_ENABLED=true      # 高德 MCP，另需 TRAVEL_AMAP_WEB_SERVICE_KEY
```

完整变量及预算项见 [backend/.env.example](backend/.env.example)。

### 创建登录账号

```sh
cd backend
uv run --locked python -m scripts.manage_users add <用户名>   # 交互式输入两次密码
uv run --locked python -m scripts.manage_users list
```

用户名 3～32 个 ASCII 字符，密码 12～1024 个字符；账号文件默认 `runtime/users.json`（权限 0600，已 Git 忽略）。

### 应用访问地址

- 前端：http://localhost:3000 （登录后进入规划页与工作台）
- 后端健康检查：http://127.0.0.1:8000/health

## 项目目录结构

```
frontend/                    # Next.js 前端（页面、工作台、地图视图、同源代理）
backend/
  app/agent/                 # Planning / Revision Graph 节点与 Prompt（prompts/ 独立管理）
  app/domain/                # 行程领域模型、城市数据与确定性规则
  app/tools/                 # Tool Executor 与高德 MCP Client
  app/services/              # TaskManager 与状态服务
  app/llm/                   # ModelClient（OpenAI 兼容）
  scripts/                   # 账号管理等 CLI
  tests/                     # pytest 测试
docs/                        # 需求、架构、验收、UI 设计与部署文档
poc/                         # Phase 0 高德能力实测
compose.yaml                 # Docker Compose
```

## 项目文档导航

| 文档 | 内容 |
| --- | --- |
| [docs/PRD.md](docs/PRD.md) | 产品需求、功能范围与验收标准（V1.1 冻结） |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 技术架构、模块边界与状态契约 |
| [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) | 全部验收轮次记录（PASS / PARTIAL / FAIL / NOT VERIFIED） |
| [docs/UI-DESIGN.md](docs/UI-DESIGN.md) | UI 设计 Token 与页面设计说明 |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Docker 部署、服务器部署与回滚 |
| [AGENTS.md](AGENTS.md) | 工程规范与冻结期工作约束 |
| [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) | 第三方依赖、数据与素材的许可证及来源说明 |
| [poc/results/report.md](poc/results/report.md) | Phase 0 高德能力实测报告 |

## 当前版本状态及已知限制

**V1.1 开发冻结（2026-11-30）**：功能开发、架构调整与 Prompt 调优已停止，进入人工体验验收阶段。

- 已通过累计真实验证：登录/退出、首次规划、行程问答、延长停留、工作区状态恢复
- 待人工体验验收：明确指定景点替换、单次撤销、完整修改链路、真实地图交互
- 供应商风险：方舟 Agent Plan 端点与原生 JSON Schema、关闭思考的组合支持未获供应商确认
- 数据源边界：营业时间未核实、门票与总价可能未知、交通占比可能偏高
- 详细验收证据与残余风险见 [验收记录](docs/ACCEPTANCE.md)

## 使用声明

本项目为个人学习、技术研究及项目成果展示而开发，不涉及任何商业运营行为。

本项目源码公开仅用于技术展示与交流。除适用法律及 GitHub 平台服务条款允许的行为外，未经作者明确授权，不得擅自复制、修改、分发或将本项目用于商业用途。本项目未采用开源许可证，公开源码不构成对上述权利的授予。

项目涉及的第三方依赖、模型服务、地图服务及相关数据，均应遵守其各自的许可证、服务协议及授权范围。第三方组件已有的许可证与版权声明予以保留，详见 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

Copyright © 2026 Leo Chen. All rights reserved.
