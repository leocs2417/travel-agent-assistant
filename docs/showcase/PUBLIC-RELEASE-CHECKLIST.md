# 原仓库公开与静态文档发布审查计划

**最终部署方案更新。** GitHub Pages 及其域名、Actions 工作流方案已取消。下文记录保留为历史审核证据；实际部署与更新请以 [托管平台独立静态站发布记录](PHASE-5-RELEASE.md) 为准。

本期只制定计划。**待执行**表示尚未完成检查，**待确认**表示需人工决定或获得授权，两者均未放行。另行保存脱敏的检查结果和签核，不把敏感证据贴进公开分支。

2026-12-01 Step 9 依项目所有人的最终发布决策更新执行状态（见文末《Step 9 执行记录》）。本地整改与 Agent 验证已完成；推送、合并、仓库公开、Pages 设置、DNS 与部署等远程操作仍须逐项人工授权，未执行项不标记为通过。

## 敏感信息与 Git 历史

- **R01 当前树及工作区｜待执行｜异常由人工复核**。分别盘点已跟踪、未跟踪和忽略文件，检查秘密、环境示例、Docker 上下文、运行卷和缓存。风险为工作区洁净或已忽略的文件仍曾入库。门槛为公开树只含允许的示例和素材，运行文件及构建副本未入库。
- **R02 全历史和托管内容｜待执行｜发现项需人工决策**。在受控克隆内扫描所有计划公开的分支和标签、历史提交、删除文件及大对象。另审查 PR、Issue、Release、Actions 配置及构建日志。检查 Key、Token、私钥和个人标识。门槛为覆盖全部拟公开 refs 和入口，疑似项完成复核。确认泄露则停止公开，撤销或历史处置另行审批。
- **R03 配置与账号｜待执行｜人工核对**。检查各环境文件及历史、账号配置和散列、测试凭据、镜像构建参数和前端资源。风险是放入前端或镜像层的凭据可被访问。门槛为真实凭据、账号、密码哈希和令牌全部隔离，测试凭据仅限合成测试。
- **R04 个人及内部信息｜待执行｜人工定稿**。检索私人服务地址、内部路径、账号标识和研发记录中的个人信息。门槛为公开材料仅保留通用拓扑、脱敏标识和审核后的公开地址。

## 数据、日志与许可

- **R05 数据与日志｜待执行｜人工审核摘录**。审查验收记录、运行时任务数据、MCP 原始响应、模型请求与响应、Fixture 及历史研发文档。风险包括第三方数据再分发、个人信息和敏感提示。门槛为仅公开审定结论和必要的脱敏证据，历史 FAIL、PARTIAL 与未知根因保留。
- **R06 截图、录屏与资源｜待执行｜人工批准版本**。检查来源、合成标记、音轨、EXIF、SVG 文本及文件名。风险是凭据和第三方数据藏于帧、元数据或源码。门槛为使用审定素材副本，账号、路径、日志和个人信息已清理。
- **R07 第三方服务展示｜待确认｜需人工核准许可**。查阅模型协议和高德地图、SDK、图标、瓦片、POI、路线及天气的公开展示条件。门槛为每份真实素材有可记录的授权与归属；未获确认时用合成数据或示意图。
- **R08 区划和第三方依赖｜待执行｜人工确认归属**。核对城市数据文件记录的冻结来源和 CC0-1.0 声明、再分发和索引归属；从锁文件及素材清单检查依赖、图标、字体和图片许可。风险是单个数据集许可无法覆盖其他资源。门槛为形成第三方清单，满足实际归属及 NOTICE 条件。
- **R09 项目源码许可｜待确认｜所有人决定**。核对原创与第三方文件的权属，再明确源码的适用许可和保留权利。当前使用声明不能证明开源授权。门槛为发布前人工选定并审核许可证，范围与素材许可明确。

## 仓库公开与站点发布

- **R10 README 与默认配置｜待执行｜人工决定对外默认值**。对照 Compose 核查 README、环境示例、运行步骤、安全默认和局限。当前个人 Development 打开真实 LLM、MCP 与地图，Test 为无网络入口。风险是第三方误触真实调用或误以为默认离线。门槛为运行说明明确区分三种模式，给出清楚的离线入口及真实服务前置条件，个人配置不随发布。
- **R11 公开入口｜待确认｜人工授权公开**。复核 README 在线文档链接、About、Topics、Website、Issue 和旧 Release 资产。门槛为内容与真实能力一致，无未审核素材，所有拟公开 refs 与托管入口完成检查。仓库可见性由用户决定。
- **R12 Actions 权限与构建｜待执行｜人工批准权限**。限于 website 的构建范围，明确触发分支和部署环境，审核 Actions 固定版本与最小权限。风险是构建复制业务或敏感文件、部署凭据过宽。门槛为 CI 不注入业务密钥，仅发布静态站点构建产物。
- **R13 静态产物｜待执行｜人工抽查发布包**。在预发布检查 HTML、JS、搜索索引、源码映射、媒体及构建日志。风险是内部研发资料、环境文件或真实响应被静态搜索索引收录。门槛为产物与审核内容清单一致，确认无敏感文件和未授权第三方数据。
- **R14 Pages、二级域名与 HTTPS｜待确认｜域名所有人审批**。核对 Pages 来源、域名所有权、DNS、证书和 HTTPS 强制，检查遗留 DNS 接管风险。门槛为站点归属可验证、HTTPS 正常、R13 已放行。当前阶段不改 GitHub 设置或 DNS。

依次进行内容与素材准入、仓库可见性审批、静态站发布审批。任何阻断项在处理和复核前保留待定。

## 审查结果与放行状态（2026-12-01）

基线：`docs/project-showcase`，业务冻结 `2d12678`，远程仅 `origin/main`（`2d12678`），无标签。取证命令与证据仅记录结论，真实凭据值不进入本文件。

| 项 | 状态 | 结论与依据 |
| --- | --- | --- |
| R01 当前树及工作区 | PASS | 已跟踪文件中敏感类仅 4 个 `.env.example`、`backend/pilot.env.example`、`users.example.json`（内容为空数组）。本地 `.env`、`backend/.env`、`.env.docker.local`、`backend/runtime/`、`node_modules`、`dist`、`poc/results/raw` 均被忽略并经 `git check-ignore` 复核。工作区仅 Phase 3 网站素材与文案改动。 |
| R02 全历史和托管内容 | PASS（人工确认远程） | Agent：本地全部提交、refs 与 0 个标签已扫描，无真实 `.env`、无密钥正则命中、无图片/视频/压缩包等二进制大对象，最大对象为 `cities.json`（282 KB）。远程 PR、Issue、Release 及 Actions 内容由项目所有人人工检查并确认未发现敏感信息；**不是 Agent 独立完成的远程扫描**。 |
| R03 配置与账号 | PASS | 仅合成测试凭据出现在测试代码（`synthetic-test-key` 等）。示例文件密钥行均为空值或注释。镜像构建参数不含真实 Key。 |
| R04 个人及内部信息 | PASS | 全仓检索无 `/Users/...` 本机路径、无 RFC1918 私网地址、无个人邮箱或 SSH 信息。`docs/ACCEPTANCE.md` 中的供应商域名属公开服务地址，见 R05。 |
| R05 数据与日志 | PASS（人工决策原样公开） | 无原始日志、任务数据或第三方原始响应入库（`poc/results/raw` 已忽略）。项目所有人决定研发文档经安全与授权审查后原样公开，保留真实失败案例、`NOT VERIFIED`/`PARTIAL` 结论与账号级配额（不含账号身份与凭据）。Agent 抽检 `docs/ACCEPTANCE.md`、`poc/results/report.md`、`docs/showcase/EVIDENCE-MATRIX.md`，未发现有效凭据或私人账号信息。 |
| R06 截图、录屏与资源 | PASS | 6 张 WebP 均为离线合成界面截图，无 EXIF、无 XMP，无账号、地址栏、密钥或真实地图瓦片；界面已标注合成地图。 |
| R07 第三方服务展示 | 待人工确认 | 站点未使用真实地图瓦片、真实模型输出或高德原始数据，仅文字提及供应商。若后续替换为真实素材，须逐项取得展示授权。 |
| R08 区划和第三方依赖 | PASS | `cities.json` 源文件声明来源（yescallop/areacodes，2025 版）、权威链接、`CC0-1.0` 与 sha256。`website` 依赖 1032 个包、`frontend` 2075 个包、后端 74 个发行版均已扫描许可：以 MIT/ISC/Apache-2.0/BSD 为主；MPL-2.0（lightningcss、axe-core）与 LGPL-3.0（sharp 的 libvips）仅作构建期依赖，不进入静态站点产物。 |
| R09 项目源码许可 | PASS（人工决策已完成） | 项目所有人决定不采用 MIT、Apache-2.0、GPL 或其他开源许可证，保留源码权利，公开源码仅用于个人学习、技术研究及成果展示；发布不新增 LICENSE。README 与 `THIRD-PARTY-NOTICES.md` 已写明该声明及第三方依赖与素材的既有许可归属。**无 LICENSE 不再构成公开阻塞项。** |
| R10 README 与默认配置 | PASS | README 已补充三种运行模式、真实调用费用与“须自备密钥、默认不启用”说明；`compose.dev.yaml` 保持显式开发入口并要求密钥，缺失即启动失败。是否再加二次确认开关列为建议，未改代码。 |
| R11 公开入口 | PARTIAL | README 与 `website/README.md` 的在线文档入口已统一为 `https://showcase.example.invalid`。About、Topics、Website 字段及仓库可见性由人工在 GitHub 设置（拟用 Description「AI-powered travel planning assistant built with LangGraph, MCP, FastAPI, and Next.js…」、Website 同上、11 个 topics）。仓库可见性切换与推送须人工授权。 |
| R12 Actions 权限与构建 | PASS | `.github/workflows/deploy-website.yml`：`workflow_dispatch` + main 分支且限 `website/**` 与工作流自身路径触发，仅构建 `website/`，`--frozen-lockfile`、`pnpm check`、`pnpm build`，上传 `website/dist`，job 级最小权限，`pages` 并发组与 `github-pages` 环境，无业务密钥、不构建 `frontend`/`backend`。6 个 Action 均经 `git ls-remote` 核实后固定完整 commit SHA 并保留版本注释：checkout v4 `11d5960a326750d5838078e36cf38b85af677262`、setup-node v4 `49933ea5288caeca8642d1e84afbd3f7d6820020`、pnpm/action-setup v4 `b906affcce14559ad1aafd4ab0e942779e9f58b1`、configure-pages v5 `983d7736d9b0ae728b81ab479565c72886d7745b`、upload-pages-artifact v3 `56afc609e74202658d3ffba0e8f6dda462b719fa`、deploy-pages v5 `368f82528645a54fb793d4d04e342629a3f51346`（由 v4 升至 v5，对齐官方 `pages/static.yml`）。 |
| R13 静态产物 | PASS | 2026-12-01 重新构建（`pnpm install --frozen-lockfile`、`pnpm check` 0 errors/0 warnings/0 hints、`pnpm build` 15 pages、Pagefind 索引 15 个 HTML）：`website/dist` 共 71 个文件、1.6 MB、15 个 HTML，新增 `sitemap-index.xml` 与 `sitemap-0.xml`；根路径链接 313 条、缺失 0；产物检索无密钥正则命中、无内部文档、无本机路径或私网地址（`sk-lifecycle` 为图表文件名误报）。 |
| R14 Pages、二级域名与 HTTPS | PARTIAL | 域名已确认 `https://showcase.example.invalid`，`astro.config.mjs` 已设 `site`（根路径、不设 `base`），构建已生成 sitemap 且各页输出该域名的 canonical。Pages 未启用（匿名 API `has_pages: false`）；`showcase.example.invalid` 现有 A 记录指向 `192.0.2.1`（该服务器 nginx 默认页），需人工确认用途后才能改为 `CNAME → leocs2417.github.io`；TXT 验证、证书与 Enforce HTTPS 未执行。 |

放行条件：R09 已由人工决策完成，不再阻塞；R02 远程入口由项目所有人人工确认通过；R05 由人工决定研发文档原样公开。剩余阻塞项仅 R07（如后续替换真实素材）与 R14（Pages/DNS/HTTPS 待执行）。公开仓库、推送与部署须逐项取得人工远程操作批准，见文末《Step 9 执行记录》。

## 域名与站点配置（Step 6 建议 → Step 9.5 已落地部分）

域名已由项目所有人确定为 `https://showcase.example.invalid`。`website/astro.config.mjs` 的 `site` 已按该地址配置并重新构建验证；GitHub Settings 与 DNS 操作仍未执行。

- **站点路径（已执行）**。`website/dist` 的链接与 Pagefind 均使用根路径绝对地址（`/_astro/`、`/pagefind/`），因此自定义域名指向域名根（`https://showcase.example.invalid/`）。`astro.config.mjs` 已设 `site: 'https://showcase.example.invalid'`，`base` 保持默认未设；不复用 GitHub 项目路径 `/<repo>/`。README、`website/README.md` 中的文档站入口均已统一为该正式域名，产物中无旧项目子路径残留。
- **CNAME**。采用仓库 Settings → Pages → Custom domain 直接填写的方式（GitHub Actions 自定义部署下不额外维护 `website/public/CNAME`）。
- **DNS（未执行）**。二级域名建立 `CNAME` 记录：主机记录 `travel-agent`，记录值 `leocs2417.github.io`，TTL 默认或 600 秒。若使用 CDN 代理（如 Cloudflare 橙云），绑定首次验证与证书签发期间应临时关闭代理，避免 GitHub 校验失败。
- **域名归属验证与接管防护（未执行）**。按 GitHub 账号级 Pages 域名验证流程添加 `_github-pages-challenge-<账号>` TXT 记录，记录名称与值以 GitHub 页面实际显示为准，不得自行编造；完成后锁定该子域名。若该子域名此前存在 A/CNAME/其他解析记录，须先确认用途与冲突再绑定。
- **HTTPS（未执行）**。绑定成功后勾选 Enforce HTTPS，等待 GitHub 为自定义域名签发证书。
- **Sitemap 与 canonical（已验证）**。设置 `site` 后构建已生成 `sitemap-index.xml` + `sitemap-0.xml`，各页（含 404）输出以正式域名为基的 canonical。
- **robots.txt**。当前产物无 `robots.txt`，GitHub Pages 默认允许抓取；如需显式声明可在 `website/public/` 增加，属可选优化。
- **禁止改动**。不得改动个人 Blog、根域名 `@`、`www`、其他既有业务子域解析、现有服务器解析及域名 NS 配置；DNS 与 GitHub 域名绑定操作须人工确认后执行。

## Step 9 执行记录（2026-12-01）

状态图例：**AGENT VERIFIED**＝Agent 实际执行并取得证据；**HUMAN CONFIRMED**＝项目所有人人工确认；**NOT EXECUTED**＝需人工授权或远程权限，未执行；**NOT VERIFIED**＝未取得证据。

### 9.1 最终发布基线｜AGENT VERIFIED

- 当前分支 `docs/project-showcase`，HEAD `d1a171d`（上一次报告 HEAD，未变化）。
- `main` = `origin/main` = `2d12678`；`docs/project-showcase` 相对 `main` 领先 3 个提交（`d7334b9`、`be2ddbf`、`d1a171d`），无落后提交。
- 工作区改动：已跟踪 9 个修改（`README.md`、`docs/showcase/PUBLIC-RELEASE-CHECKLIST.md`、`website/README.md`、`website/astro.config.mjs`、`website/src/content/docs/{demo,index,revision,task-state}`、`website/src/styles/showcase.css`）；未跟踪 `.github/`、`THIRD-PARTY-NOTICES.md`、`website/src/assets/product/`。
- 历史基线 `2d12678`（业务冻结）、`d7334b9`（Phase 1 文档计划）、`be2ddbf`（Phase 2 文档站）与实测一致，未出现未识别的用户改动被覆盖。

### 9.2 版权及使用声明｜AGENT VERIFIED + HUMAN DECISION

- `README.md` 使用声明已含：个人学习/技术研究/成果展示定位、不涉商业运营、未经授权不得复制修改分发或商用、第三方依赖与服务遵守各自许可、`Copyright © 2026 Leo Chen. All rights reserved.`、明确「本项目未采用开源许可证」。
- 未新增 `LICENSE`；未编写自定义许可证；未将项目表述为采用开源许可证的开源项目；描述为公开源码项目。
- 新建 `THIRD-PARTY-NOTICES.md`，仅列实证条目：运行时第三方依赖（后端/业务前端/文档站三表）、仅构建或测试期依赖（MPL-2.0 的 lightningcss 与 axe-core、LGPL-3.0 的 libvips，均不随产物分发）、第三方数据（`cities.json` CC0-1.0、来源 yescallop/areacodes、民政部权威链接、date 2025-12-31、sha256）、自制图片与图表、第三方服务默认不启用。

### 9.3 研发文档及第三方授权最终确认｜AGENT VERIFIED（抽检）+ HUMAN DECISION

- 抽检 `docs/ACCEPTANCE.md`、`poc/results/report.md`、`docs/showcase/EVIDENCE-MATRIX.md`：无有效凭据、无真实账号、无 Key 或 Security Code；仅通用配额（如 90 秒超时、4,096 输出上限）、匿名化调用次数与耗时、`NOT VERIFIED`/`PARTIAL`/`BLOCKER` 结论、供应商公开文档链接。
- 6 张产品截图（`website/src/assets/product/`）均为离线合成演示界面（WebP），确认无真实地图瓦片、无高德原始数据、无真实账号、无未授权模型输出；页面已标注离线演示/合成数据。
- `poc/results/summary.json` 未被跟踪（`.gitignore` 忽略，注释为机器元数据与本地请求元数据），其内容仅含 `external_tool_calls` 统计、性能均值、`auth_diagnostics`、`manual_review` 与 `paid_services=false`，无密钥值。
- **待报告发现（未自行修复）**：`AGENTS.md`、`docs/PRD.md`、`docs/ARCHITECTURE.md`、`poc/README.md` 均链接到 `poc/results/summary.json`，该文件被忽略且未跟踪，公开后为断链。属文档一致性缺陷，按冻结期约束只记录、不擅自修改。

### 9.4 公开仓库默认运行配置｜AGENT VERIFIED（未启动容器、未真实调用）

- 公开默认值在 `compose.yaml` 中即为安全关闭：`TRAVEL_REAL_LLM_ENABLED: ${TRAVEL_DOCKER_REAL_LLM_ENABLED:-false}`、`TRAVEL_REAL_MCP_ENABLED: ${TRAVEL_DOCKER_REAL_MCP_ENABLED:-false}`、`AMAP_MAP_ENABLED: ${AMAP_MAP_ENABLED:-0}`，地图 Key 与 Security Code 默认空串。
- Docker Compose 变量优先级实测（Compose v5.6.1，仅查看非敏感开关）：
  - `--env-file /dev/null` → `false` / `false` / `0`（公开默认安全）。
  - `--env-file` 指向含覆盖值的临时文件 → `true` / `true` / `1`（本地覆盖生效）。
  - 不带 `--env-file` 自动读取根 `.env` → 仍 `false` / `false` / `0`（作者根 `.env` 未开启真实服务）。
  - 双 `--env-file`（先 false 后 true）→ 后列文件覆盖前列，与 `docs/DEPLOYMENT.md` 的用法一致。
  - 结论：`environment:` 的插值只由 shell/`--env-file`/根 `.env` 提供；服务内 `env_file:`（`./backend/.env`）不参与插值，且 `environment:` 显式键优先。
- 本机 `.env`、`.env.docker.local`、`backend/.env` 均存在且全部被 `.gitignore` 忽略；作者继续用 `docker compose --env-file .env --env-file .env.docker.local up -d --build --wait` 启用真实服务，无需修改已跟踪文件。
- 离线测试与 `compose.dev.yaml` 未改；未新增二次确认 UI；未修改业务逻辑与 API 契约。

### 9.5 正式域名及 Astro 配置｜AGENT VERIFIED

- `website/astro.config.mjs` 已设 `site: 'https://showcase.example.invalid'`，`base` 未设（根路径）。
- README 与 `website/README.md` 文档站入口已统一为 `https://showcase.example.invalid`；产物中无 `leocs2417.github.io/travel-agent-assistant/` 残留。
- 未新增 `website/public/CNAME`（改用 Settings → Pages → Custom domain）。

### 9.6 GitHub Actions 最终配置｜AGENT VERIFIED

- `deploy-website.yml` 保留 `workflow_dispatch`、main push 触发、`website/**` 与工作流自身路径过滤、job 级最小权限、`github-pages` 环境、`pages` 并发组、Node 24.12.0（`node-version-file: website/.nvmrc`）、pnpm 9.6.0、`--frozen-lockfile`、`pnpm check`、`pnpm build`、`website/dist` Artifact、官方 Pages 部署 Action。
- 6 个 Action 已由 `git ls-remote` 解析 tag 核实并固定完整 commit SHA（附版本注释），`deploy-pages` 由 v4 升至 v5 对齐官方 `pages/static.yml`。
- 未注入业务密钥、未构建 `frontend`/`backend`、未启动业务容器、未上传整个仓库或内部 `docs/`、未引入第三方服务。

### 9.7 最终本地验收｜AGENT VERIFIED

- Node `24.12.0`（`.nvmrc`）与 pnpm `9.6.0`；`pnpm install --frozen-lockfile`（Already up to date）；`pnpm check` 0 errors / 0 warnings / 0 hints（3 files）；`pnpm build` 15 pages + Pagefind 索引 15 个 HTML + `sitemap-index.xml created` + 7 个图片全部缓存命中。
- 产物 `website/dist`：71 个文件、1.6 MB、15 个 HTML，含 `sitemap-index.xml`、`sitemap-0.xml`、`404.html`；无旧项目子路径残留；313 条根路径链接缺失 0；canonical 首页 `https://showcase.example.invalid/`、404 页 `https://showcase.example.invalid/404/`；sitemap `<loc>` 全部为新域名。
- `pnpm preview` + Playwright 抽查：首页浅色、demo 页深色、390×844 移动端、demo 页 3 张截图 `naturalWidth=1440` 正常渲染；Pagefind 搜索「行程」12 条、「LangGraph」3 条。
- 产物检索：无密钥正则命中（唯一命中 `sk-lifecycle` 为图表文件名误报）、无内部文档、无本机路径或私网地址、无 `node_modules`/`dist`/缓存/临时文件进入待提交范围。
- 未调用真实 LLM、MCP 或地图服务；未重新执行完整业务测试（复用历史验收证据）。

### 9.8 本地提交及合并准备｜AGENT VERIFIED（已获人工授权）

- 按职责拆分为 3 个提交（`docs/project-showcase`）：`188113e docs: finalize project showcase release`、`dd42ca9 docs: add third-party notices and usage declaration`、`89ed9e2 ci: configure GitHub Pages deployment`；提交前工作区仅含预期改动，密钥与本机路径扫描无命中。
- `main` 与 `origin/main` 合并前同为 `2d12678`，采用 `git merge --ff-only` 快进到 `89ed9e2`，无冲突、未改写历史。

### 9.9 仓库正式公开｜AGENT VERIFIED（远程实测）

- `git push origin main`：`2d12678..89ed9e2  main -> main`；`git ls-remote origin refs/heads/main` = `89ed9e2a433fea66f3e14778d1a262fe62d51a7a`，与本地 HEAD 一致。
- 仓库实际可见性经匿名 API 核实：`"private": false`、`"visibility": "public"`、`default_branch: main`、`has_pages: false`、`license: null`。仓库页匿名访问 HTTP 200；匿名单文件核查 `docs/ACCEPTANCE.md`、`.github/workflows/deploy-website.yml`、`THIRD-PARTY-NOTICES.md`、`website/astro.config.mjs` 均 200。
- 因此无需再执行「Private → Public」切换；可见性已是 Public，本次推送内容即对第三方可见。
- 说明：本机 `gh` 未安装，按约束不为自动化安装；远程内容审查仍为项目所有人人工确认（见 R02）。

### 9.10 GitHub Pages 配置｜NOT EXECUTED

匿名 API `has_pages: false`，Pages 尚未启用。需人工在 Settings → Pages → Source = GitHub Actions，确认 `github-pages` 环境、main 分支部署权限、工作流权限，并填写 Custom domain = `showcase.example.invalid`。

### 9.11 域名验证与 DNS｜NOT EXECUTED（发现既有解析冲突）

- DNS 实测（`dig`，2026-12-01）：`showcase.example.invalid` **已存在 A 记录指向 `192.0.2.1`**（与 `example.invalid` 根域同一服务器 IP），HTTP 返回该服务器 nginx 默认页；无 `/` 级 CNAME。随机子域探测无结果，说明不是通配解析，而是该子域独立的既有记录。**必须先由所有人确认该记录用途，才能改为 `CNAME → leocs2417.github.io`；不得擅自删除既有解析。**
- `_github-pages-challenge-*` TXT 记录尚不存在，域名所有权验证未执行；记录名称与值须以 GitHub 页面实际显示为准，不得编造。
- NS 为 `candice.dnspod.net` / `gopher.dnspod.net`（DNSPod）；未修改根域 `@`、`www`、Blog 及其他子域。
- HTTPS 绑定、证书签发与 Enforce HTTPS 均未执行，状态为 NOT VERIFIED。

### 9.12 首次正式部署｜NOT EXECUTED

Pages 未启用前无法触发。启用后以 `workflow_dispatch` 手动触发 main，逐项检查 checkout、Node、pnpm、安装、`pnpm check`、build、Artifact 上传与 Pages 部署。

### 9.13 正式环境验收｜NOT EXECUTED

正式域名下检查 DNS/HTTPS/HTTP 跳转/混合内容、14 个页面与 404、导航与目录、上下篇、截图与图表、深浅色与移动端、Pagefind 中英搜索、Sitemap、canonical、源码链接、仓库公开可访问、产物无敏感信息。

### 9.14 GitHub 项目信息｜NOT EXECUTED

Description、Website `https://showcase.example.invalid`、11 个 topics 待取得权限后在 GitHub 设置；个人 Blog 作品集卡片不在本次范围。

### 汇总

| 步骤 | 状态 |
| --- | --- |
| 9.1 基线 | AGENT VERIFIED |
| 9.2 版权声明 | AGENT VERIFIED + HUMAN DECISION |
| 9.3 研发文档与授权 | AGENT VERIFIED（抽检）+ HUMAN DECISION |
| 9.4 默认运行配置 | AGENT VERIFIED |
| 9.5 域名与 Astro | AGENT VERIFIED |
| 9.6 Actions | AGENT VERIFIED |
| 9.7 本地验收 | AGENT VERIFIED |
| 9.8 提交与合并 | AGENT VERIFIED |
| 9.9 公开仓库 | AGENT VERIFIED（已为 Public，推送完成） |
| 9.10 Pages 设置 | NOT EXECUTED |
| 9.11 DNS 与 HTTPS | NOT EXECUTED（既有 A 记录冲突待人工确认） |
| 9.12 首次部署 | NOT EXECUTED |
| 9.13 正式验收 | NOT EXECUTED |
| 9.14 About/Topics | NOT EXECUTED |


## 托管平台静态站发布结果（2026-12-01）

正式站 [showcase.example.invalid](https://showcase.example.invalid/) 已上线，采用独立 Nginx 配置及免费 HTTPS 证书。GitHub About 的 Description、Website 和 11 个 Topics 已通过 API 复核，Pages 仍关闭。详见 [实际发布记录](PHASE-5-RELEASE.md)。上述历史 Pages 流程取消；第三方授权及许可证未确认项仍保留原有结论。
