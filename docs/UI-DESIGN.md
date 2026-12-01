# Travel Agent Assistant · 前端设计

Phase 4.6-A · 人工评审通过 · 2026-12-01 完成 Semi Design UI 重构（见文末章节）

依据：[PRD](PRD.md) · [技术架构](ARCHITECTURE.md) · [API](../backend/app/task_api.py) · [契约](../backend/app/task_models.py) · [行程模型](../backend/app/domain/planning.py)

本文档第 1–7 节为 Phase 4.6/4.7 时期的设计决策记录，布局结构、信息层级与状态语义仍然有效；组件实现已从 shadcn/ui 迁移到 Semi Design，当前最终视觉规范以文末「Semi Design UI 重构」章节为准。

## 1. 研究与视觉定位

实际运行本地 UI-UX-PRO-MAX 的 `scripts/search.py`。综合查询为 `AI travel planner itinerary workspace map-centric SaaS dashboard calm minimal`，使用 `--design-system --motion 2 --density 6`，另查 UX、style、Next.js、HTML/Tailwind 和 shadcn 栈。

- 综合查询返回 Aurora UI、滚动叙事和橙／青色。采用已确认的森林绿暖白方案。风格补查命中的 Minimalism & Swiss Style 提供可采用的规则，包括网格、清晰字号层级和细边界。
- 表单查询命中错误摘要、字段内联校验、可见标签和可见焦点；响应式查询命中移动优先、避免横向溢出及长文本换行。
- 地图联动专题及宽化的地图产品搜索无直接命中。地图设计依据 PRD 和实际 POI 契约。
- 栈查询采用 shadcn 的 Field/Tabs 组织、Tailwind 的共享间距与 `focus-visible` 和 Next.js 根布局字体约定。栈结果包含较新的 Next.js 版本，只采纳与当前工程兼容的通用模式。

工作台以简体中文呈现，保留英文产品名。用森林绿标出主操作和地图选中项，暖白承载正文。地图、每日时间轴及真实进度优先，主要靠留白与分隔线组织内容。仅设计浅色，避免渐变、玻璃拟态、过度阴影及营销大图区。

## 2. Design Tokens

CSS Variables 映射到 Tailwind 和 shadcn 语义色。控件引用语义名。

| Token | 值 | 用途 |
| --- | --- | --- |
| background / surface | `#F7F8F5` / `#FFFFFF` | 页面底色／输入与地图 |
| foreground / muted-foreground | `#202923` / `#58665C` | 正文／地址与说明 |
| primary / primary-foreground | `#315C48` / `#FFFFFF` | 主操作 |
| secondary / selected | `#72957D` / `#E2EBE1` | 装饰辅助色／选中底 |
| border / input-border | `#E1E6DF` / `#78877C` | 分隔线／输入边界 |
| ring | `#315C48` | 2px 焦点环，留 2px 间隔 |
| danger / danger-bg | `#9B3832` / `#FCEEEB` | 错误 |
| warning / warning-bg | `#725115` / `#FFF4DC` | 缺失、重连 |
| success / success-bg | `#28634B` / `#EAF4ED` | 已提交 |

sRGB 计算显示正文对暖白 14.04:1，辅助文字对暖白 5.68:1，白字对主色 7.62:1，主色对选中底 6.24:1，输入边界对暖白 3.55:1。原辅助色 `#78817A` 对暖白仅 3.77:1，因此加深。错误、警告、成功文字对各自底色均超过 6:1。浅分隔线只用于装饰，地图及组件实际对比度实施时复测。

- **字体** Geist 加苹方、微软雅黑及系统 sans-serif 回退。正文 16/24px，辅助 14/20px，页标题 28/36px（手机 24/32px），区标题 20/28px。输入至少 16px，时间与金额用等宽数字。
- **间距与形态** 4、8、12、16、24、32、48px。控件圆角 8px，主要面板 12px，常态平面，弹窗与地图浮层用单层轻阴影。
- **图标与状态** Lucide 线性图标，尺寸 16/20/24px，功能图标无 Emoji。移动触点至少 44×44 CSS px。选中结合颜色、文字或图标及 ARIA 状态，禁用明确原因，焦点无遮挡。
- **响应与动效** 移动页边 16px，中等屏 24px，桌面 32px；768px 展开表单字段组，1024px 工作台双栏，1280px 增加留白，容器上限 1440px。仅用 120–180ms 的颜色或透明度过渡为主。尊重减弱动效，关闭地图飞行和平滑滚动。保持页面可缩放。

Semi Design 接入后品牌色板与对比度结论保持不变；Semi 侧的主题映射见文末重构章节，Lucide 图标仅在 Tailwind 自绘区域继续使用，Semi 控件内统一使用 `@douyinfe/semi-icons`。

## 3. 三页低保真

### 登录 · `/login`

```text
桌面 [Travel Agent Assistant       | 本地旅行示意与一句产品说明]
     [登录、用户名、密码及眼睛按钮 ]
     [表单错误                    ]
     [登录                        ]
手机 [产品名 → 登录表单 → 登录按钮]   视觉区隐藏
```

右栏为本地 CSS 几何旅途示意，作为装饰，无图片服务依赖。支持密码管理器与粘贴；切换密码时保持焦点，按钮名称在「显示密码／隐藏密码」间更新。提交锁定按钮并显示「正在登录」。凭据失败与限流分别提示，保留用户名。已登录且有活动任务或正式行程进入工作台，空工作区进入规划页。

### 旅行规划 · `/plan`

```text
[产品名                         用户菜单]
             [规划一次旅行]
             [目的地                  ]
             [出发日期] [天数] [人数   ]
             [预算及范围说明          ]
             [交通偏好] [行程节奏      ]
             [兴趣标签多选            ]
             [其他需求                ]
             [错误摘要／生成行程      ]
```

居中单页宽约 720px。日期采用原生日期控件，天数／人数可键入或加减，交通／节奏为明确分组的单选，兴趣为标签式复选框，其他需求为多行文本。手机顺排或按空间并排。字段有可见标签，提交失败聚焦可定位字段的错误摘要，同时保留字段错误。

- 默认人数 1、公共交通、适中。天数 1–7，人数为正整数，当前无人数上限。出发日按北京时间判断。目的地从支持名单中单选，使用本地索引搜索。兴趣可空，备注最多 1000 字符。
- 预算选填，为正的人民币整团估算，最多 10 位十进制数字、两位小数。范围包含门票、餐饮、住宿及市内交通，排除城际往返。可在备注表达硬上限。
- 已有正式行程时用 AlertDialog 确认。仅点击「确认生成并替换」发送 `confirm_replace: true`。取消确认保留表单。提交成功后进入工作台；生成失败或取消保留旧行程。

#### 目的地选择

目的地使用 Semi Design 可搜索单选框，初始提示「请选择旅行目的地」。展开后提供 10 个热门快捷项及按省份分组的支持名单。可输入中文、拼音全拼或首字母，搜索时仅显示匹配项。歧义简称会列出正式区划，例如云南组内的「大理市」与「大理白族自治州」。已选城市可在下拉菜单中清除，清除后立即反馈必填错误。选择值继续使用原 API 接受的城市名称。

分组与索引源自后端共用的国内行政区划文件。索引为确定性静态产物，仅生成时使用固定版本的拼音字典，无需浏览器端拼音依赖。更新权威数据后，从仓库根目录重新生成并检查差异：

```sh
tmp_index=$(mktemp)
docker compose --env-file .env --env-file .env.docker.local -f compose.yaml -f compose.dev.yaml \
  exec -T backend uv run --script scripts/generate_destination_index.py > "$tmp_index" &&
  mv "$tmp_index" frontend/src/features/travel-form/destination-index.json
```

### 行程工作台 · `/workspace`

```text
[Travel Agent Assistant                          用户／退出]
[目的地行程] 日期 · 天数 · 人数 · 交通 · 节奏   预算 [新建]
[活动任务、连接状态及取消；有旧行程时保留可见]
[日期标签                                         ]
[每日主题、时间轴、景点及地址   | 高德地图、编号与示意线]
[交通估算、用餐及休息           | 住宿、特色美食、天气  ]
[分类预算、已知小计及未知项     | 注意事项              ]
```

桌面约 45:55 双栏，时间轴至少 360px，地图建议 440–520px 高并预留空间。手机先呈现概要、日期和「行程／地图」视图切换，默认行程，建议及预算置于下方。日期标签可换行，长地址不撑宽页面。时间轴详情展开名称、地址及可用开放时间，价格缺失明确标注。预算支持查看分类明细。对话使用按需打开的面板，布局及撤销入口见 Phase 4.7-C。

## 4. 地图与行程联动

- 以工作区 revision、选中日期和当天 POI 顺序为输入。切换日期或替换行程后清除旧标记和弹窗，按新日期标记调整视野，单点使用适中缩放，空点位显示说明。
- 按当天游览项（visit）顺序编号。时间轴与地图共享 poi.id，时间轴可聚焦标记并打开信息；点击标记突出对应行程并在列表可见时定位。避免无提示地夺取键盘焦点。移动端提供「在地图查看」及「查看行程」，切换后延续选中状态。
- 虚线标为「游览顺序示意」。使用现有经纬度，不补造坐标和路线。地图失败时保留文本行程，并在地图区域提供重试。标记以数字、轮廓和状态区分，键盘可从时间轴查看等价信息。

## 5. 进度与异常

| 状态 | 界面响应 |
| --- | --- |
| Loading / PENDING | 稳定尺寸骨架或「等待启动」，提交按钮锁定并显示文字 |
| RUNNING | 按真实节点显示核对需求、检索景点、编排草案、补充路线与天气、计算时间和预算、校验、修正；修正可重复，不显示百分比。保留旧行程并提供取消 |
| Reconnecting | 保留最后进度和行程，显示「连接中断，正在重连」。可用任务查询核对状态，断线不改变任务状态 |
| Success | 关闭订阅并重新获取正式 Workspace，读取成功后切换。读取失败时保留可见行程并提供刷新 |
| Error / CANCELLED | 用安全消息区分请求错误、任务失败和主动取消。重试创建新任务；取消请求中禁止重复发送，遇到终态竞争时先查询 |
| Empty / Partial Data | 空工作区引导新建；天气、住宿依据、费用及地图缺失均就地提示，保留文本行程 |
| Session Expired | 接口或断线复核返回 401 时关闭订阅、清除内存视图并引导登录 |
| Disabled / Selected / Focus | 语义状态、文字及形态共同区分，焦点无遮挡。阶段用单一礼貌 live region，失败摘要可聚焦 |

首次恢复工作台时读取 GET /workspace，用 active_task 恢复订阅。站内切换沿用共享订阅，任务切换或会话结束时关闭旧连接。同一 EventSource 重连由浏览器携带 Last-Event-ID。接收快照时替换状态并设置序号边界，实时事件按 task_id 和 sequence 去重；序号缺口时查询快照。服务端 Workspace 是完整行程的唯一可信来源。行程、凭据及任务 ID 不写入浏览器持久存储。

### 会话初始化与内容等待

- 登录页首屏直接渲染登录表单。校验会话或确定登录后去向时锁定提交，网络错误在表单内提示并可重试。
- 当前文档首次初始化受保护页面时，全屏展示产品标识和 Semi Spin。规划页等待认证与替换确认所需的工作区状态，工作台等待工作区快照及活动任务状态。必要数据就绪即展示目标页面；地图资源和 Agent 完成状态不参与等待。
- 初始化失败或单次启动读取超过 15 秒时，在同一界面反馈并提供重试。401 清理受保护内容并转至登录。
- 站内切换复用内存会话，标签页恢复可见时在后台复核，两者均保留页面及局部加载反馈。工作台局部等待超过 250 毫秒可显示 Semi Design 骨架。提交规划后直接展示任务进度。Preview 独立使用合成数据。

## 6. 组件规划与契约

- **Semi 组件** 基础控件与交互反馈统一使用 Semi Design：Button、Input、TextArea、Dropdown、Modal、Popconfirm、SideSheet 与 `@douyinfe/semi-icons`。偏好单选、兴趣复选与日期控件为带可见标签的自绘控件（保留键盘与触达验收标准）。替换确认默认聚焦取消，关闭还原触发点焦点。
- **项目组件** AppHeader、LoginForm、TravelRequirementsForm、TaskProgress、ItineraryTimeline、ItineraryMap、BudgetSummary、TravelSuggestions、ChatDrawer、ConfirmDialog，以及空态、错误、加载视图。日期和 POI 选择是页面共享状态。

| 实际契约 | 页面映射 |
| --- | --- |
| POST /api/v1/auth/login、GET /api/v1/auth/me、POST /api/v1/auth/logout | 发送 username/password；读取 id/username；退出清理本地内存。HttpOnly Cookie 由服务端管理。认证错误仍为顶层字段 |
| POST /api/v1/agent/plan | 发送 city、departure（ISO 日期）、days、travelers、budget_cny、transport、pace、interests、notes 和必要的布尔 confirm_replace。transport 为 transit/driving/any，pace 为 relaxed/moderate/packed。兴趣六项为自然风光、历史文化、特色美食、城市漫步、休闲放松、购物。人数和天数发送 JSON 整数，金额可用 Decimal 字符串或 null。202 返回 task_id/status |
| GET /api/v1/workspace | workspace.id/revision/requirements/itinerary 为正式数据，active_task 负责恢复，支持 workspace 为 null 且有任务。总标题由目的地及旅行条件组成，无独立标题字段 |
| GET /api/v1/tasks/{task_id}、POST …/cancel、GET …/events | task_id/status/stage/message/sequence、调用数和可空错误；SSE 增 event/timestamp。处理 task_snapshot、task_started、stage_changed、task_warning、task_succeeded、task_failed、task_cancelled。业务接口为嵌套 error，422 无逐字段细节，由前端校验并在服务端拒绝时提供表单级提示 |
| itinerary.days[] | date/theme/items/transport/weather。按 start/end 合并时间轴与交通，以北京时间显示。停留取时间差，地点仅用 poi。交通读 route.mode/duration_seconds/estimated，距离可选。天气只用当天可空 weather |
| itinerary.budget、accommodation/food/notices | Decimal 按字符串解析和格式化。known_subtotal_cny 与 known_subtotal_per_person_cny 是已计入项目的估算小计。可空分类及 unknown_categories 显示「未知／未计入」。total_cny 为 null 时总额未知。住宿渲染房间、晚数、区域及理由。无可用来源票价时只展示估算与未知，金额不补零 |

业务请求使用相对路径，通过既有 Next.js 同源 rewrite 和浏览器 Origin。Workspace 无完整校验 issue 清单，SSE 只提供警告摘要，因此页面按正式行程的可空字段、notices 与任务摘要呈现。地图安全代理和真实地图尚须单独验证。

## 7. 实施顺序与已确认决定

- **4.6-B** 落地语义 Token、根布局和按需原语；完成登录、单页表单、替换确认、文本工作台及任务状态；用合成契约验证表单、会话和断线恢复。
- **4.6-C** 完成地图组件和日期／POI 联动、失败降级及响应式与键盘验收。验证 375／768／1024／1440px、横屏、缩放、减弱动效及慢网。真实地图加载须另行确认许可及安全代理；其前使用合成数据。
- **已确认** 森林绿暖白浅色，保留加深后的辅助文字。桌面双栏；移动默认行程，分段切换保留日期和景点。登录装饰仅桌面显示，采用本地 SVG/CSS。预算为二级信息，可展开明细，已计估算小计和未知费用分开。根路径保留初始化健康检查。
- **4.6-C 验收结果** 安全代理与地图适配器已通过离线验证。真实 SDK 加载、完整路径白名单和使用许可保留为后续专项。已验证 1440 × 900、1024 × 768、768 × 1024 和 390 × 844，其余视口与辅助技术场景仍待验证。

### Phase 4.6-B 人工视觉评审后的调整

- 登录页沿用原有双栏和移动端布局，更新欢迎文案。规划页采用 792px 容器，桌面端将目的地与日期、数量与预算分别同排，窄屏保留纵向阅读顺序。导航使用当前页标识，偏好控件保留独立焦点样式。
- 工作台将预算移至概览区，日期在手机上自动多行排列。时间轴以连续引导线连接景点和辅助节点，地图与时间轴顶部对齐，旅行建议在桌面分列。没有任务数据时隐藏进度区，任务失败及取消仍可呈现反馈。
- 本轮使用 UI-UX-PRO-MAX 本地检索复核触控间距、文本回流和导航定位。边界数据及任务状态继续通过开发预览验证。

### Phase 4.7-C 行程助手

- 桌面从工作台打开右侧 480px 对话抽屉，手机使用全屏面板。沿用森林绿与暖白 Token，关闭后回焦入口，后台任务继续执行。原生模态对话框负责键盘焦点范围，Esc 可关闭。
- 消息按用户、助手和工作台来源区分，以纯文本换行。任务受理的临时消息带独立状态，只有正式 Workspace 的助手消息可以显示「行程已更新」。查看历史时保持阅读位置，用户接近底部时跟随新消息。
- 修改和撤销均由服务端以 revision 保护。活动任务期间禁用冲突操作，撤销入口在概览和抽屉底部各一处。Enter 发送，Shift + Enter 换行，组合输入中的 Enter 交给输入法。手机有独立历史滚动区和自适应可视视口。

## 桌面与移动端复审

参照本地 UI-UX-PRO-MAX 的触控目标、响应式布局、视觉层级与对比度建议。在 Chromium 以 1440×900、1024×768、768×1024、390×844、320×640 核对登录、规划及行程工作台；另检查桌面与移动 AI 对话、登录验证、替换弹窗、地图联动和失败、1 天／7 天行程、长文本、预算未知及任务状态。

- **登录**：手机端表单上移，减少标题前的空白；密码显示按钮扩大到 44×44。保留桌面双栏和本地视觉素材。
- **规划**：320px 下顶部导航保持单行，触控区至少 44×44。紧窄视口去除交通单选项的装饰图标，避免「公共交通」折行；手机提交按钮占满表单宽度。占位文字复用可读性更好的辅助文字色，白底对比度约 6.05∶1。确认弹窗限制可视高度并允许内部滚动。
- **工作台**：手机端概要和操作分行，日历图标与多行日期说明对齐。已有行程的 AI 助手作为主操作，新建行程使用描边按钮。时间轴的编号和辅助圆点共用同一条轴线。保留桌面地图与行程顶部对齐、移动切换及日期自适应换行。
- **验证**：五组视口均无页面级水平溢出。桌面规划提交按钮仍在首屏内。前端 Vitest 10 项、Playwright 14 项、ESLint、TypeScript 及 Docker 生产构建通过。已更新本机前端容器，后端未重启。截取模拟数据的前后截图，真实 LLM、高德及地图调用均为 0。实体手机软键盘和完整读屏验收仍待验证。

### 人工复审修正

头像菜单的布局样式覆盖全部 Radix 菜单项，退出登录的图标与文字在同一行垂直居中。输入框、文本域、选择框与偏好控件只保留一层外框，聚焦使用边框色、背景色或文字下划线。移动端登录卡片在品牌栏下方的剩余内容区垂直居中。

## 8. Semi Design UI 重构（2026-12-01 · 最终视觉规范）

经人工授权的前端 UI 层重构：以 Semi Design（`@douyinfe/semi-ui-19@2.105.2`）替换 shadcn/ui + Radix UI 基础组件，保留 Next.js App Router、React 19、TypeScript、Tailwind CSS 4、Zustand、React Hook Form + Zod 与全部业务逻辑、API 契约、状态模型及测试锚点语义。设计定位不变：现代、轻量、精致的 AI 旅行规划工具，森林绿与暖白，控制容器层级与视觉噪音，强化信息层级。

### 技术接入

- React 19 兼容：`SemiProvider`（`components/semi-provider.tsx`）在任何 Semi 组件渲染前引入 `@douyinfe/semi-ui-19/react19-adapter`，再挂 `ConfigProvider`。Semi 组件仅出现在客户端组件内。
- 按需引入：控件来自 `@douyinfe/semi-ui-19`，图标来自 `@douyinfe/semi-icons`，不引入全量包。
- CSS 加载顺序：Semi 组件 JS 会 side-effect 引入组件级 CSS，被 Next.js 提取进 page 级 chunk，加载晚于 layout 级 `globals.css`。主题变量覆盖放在 `body` 选择器（变量继承不受加载顺序影响）；组件级覆盖（输入高度、边框等）使用高于 Semi 原选择器的特异性双类选择器。
- Tailwind Preflight 与 Semi 组件样式无冲突：Tailwind v4 preflight 的 reset 不作用于 Semi 类名，Semi 控件自带盒模型；业务布局仍由 Tailwind 工具类承担。

### 主题机制（Design Token → Semi 变量）

`globals.css` 以 RGB 三元组覆盖 Semi palette 基元（`--semi-blue-*`、`--semi-grey-*` 等），Semi 语义变量（`--semi-color-primary`、hover/active/light 派生）自动联动，避免逐个覆盖语义色：

| 语义 | 覆盖对象 | 品牌值 |
| --- | --- | --- |
| primary / link / focus | `--semi-blue-0…9` | 森林绿 `#315C48`（5 号基元） |
| secondary（苔绿） | `--semi-light-blue-0…9` | `#72957D` |
| success | `--semi-green-0…9` | `#28634B` |
| danger | `--semi-red-0…9` | `#9B3832` |
| warning | `--semi-orange-0…9` | `#725115` |
| 中性灰阶（暖调） | `--semi-grey-0…9` | 前景 `#202923`、边框 `#E1E6DF` |
| 背景层级 | `--semi-color-bg-0…4` | 页面 `#F7F8F5`、面板 `#FFFFFF` |
| 文本 | `--semi-color-text-1…3` | `#3C463E` / `#58665C` / `#8A968C` |
| 圆角 | `--semi-border-radius-*` | 4/6/8/12px，与原规范一致 |
| 阴影 | `--semi-shadow-elevated` | 单层轻阴影 `0 8px 24px rgb(32 41 35 / 12%)` |

### 全局适配（globals.css）

- 输入框统一 44px 触达高度（覆盖 Semi 默认 32px），内部文字 15px。
- `.semi-input` 保留 1px 透明边框：聚焦与错误态无布局抖动，并满足 E2E 对 `border-top-width: 1px` 的既有断言（Semi 默认 `border: none`）。
- 下拉菜单项最小高度 44px，满足键盘触达断言。
- 原有品牌 CSS 变量（`--primary`、`--background` 等）保留，供 Tailwind 自绘区域（导航、表单分组、时间轴、地图容器）继续引用。

### 组件映射

| 原（shadcn/Radix） | 现（Semi） | 所在 |
| --- | --- | --- |
| Button | `Button` | 全部页面 |
| Input + 密码眼睛 | `Input` + `IconEyeOpened/EyeClosed` | 登录 |
| Textarea | `TextArea` | 需求页备注 |
| DropdownMenu（用户菜单） | `Dropdown` + `IconChevronDown/IconExit` | 顶部导航 |
| AlertDialog（替换确认） | `Modal`（`components/ui/confirm-dialog.tsx`，聚焦取消） | 需求页 |
| window.confirm / 自绘确认 | `Popconfirm` | 工作台清除行程 |
| 自绘抽屉 | `SideSheet` + `IconClose` | AI 助手 |
| lucide-react 图标 | `@douyinfe/semi-icons` | Semi 控件内 |

保留的自绘控件：出发日期（原生 date）、天数/人数步进器（`IconMinus/IconPlus`）、交通/节奏单选、兴趣复选——均为带可见标签的自绘实现，键盘与 44px 触达验收标准不变。未引入 Semi Tabs/Toast/Banner 等：现有状态提示、进度与标签由业务组件承担，避免重复建设。

### 页面重构要点

- **登录**：双栏布局与本地几何装饰保留；Semi Input + RHF `useController` 受控接线，错误反馈、限流提示与「正在登录」锁定语义不变。
- **需求页**：792px 容器与字段分组保留；Semi Button/Input/TextArea 承担主操作与输入；替换确认改 Semi Modal。
- **工作台**：双栏（桌面 45:55）与移动端「行程/地图」切换保留；时间轴引导线、预算明细、建议区仅做 Semi 化与留白优化；清除行程改 Semi Popconfirm；任务进度、失败/取消/空态/地图不可用状态语义不变。
- **AI 助手**：桌面右侧 SideSheet（480px）与移动端全屏面板保留；消息气泡视觉层级、Enter/Shift+Enter 输入、任务受理临时消息与「行程已更新」规则不变；未采用 Semi Chat（与现有非流式消息模型不匹配）。

### 清理与依赖

- 移除：`@radix-ui/react-alert-dialog`、`@radix-ui/react-dropdown-menu`、`clsx`、`tailwind-merge`；删除 `components/ui/button.tsx`、`lib/utils.ts`。
- 新增：`@douyinfe/semi-ui-19`、`@douyinfe/semi-icons`（2.105.2）。
- 保留：`lucide-react`（Tailwind 自绘区域图标）、geist、全部框架依赖未升级。

### 验证

ESLint、Prettier、TypeScript、Vitest 10 项通过；Playwright 离线 E2E 30/30（全量 ×2 重复 + trace）通过，覆盖 1440×900、1024×768、768×1024、390×844 及移动交互；Next.js 生产构建与生产 Preview 隔离门禁通过。真实 LLM、MCP 与地图调用均为 0。发现并修复一处交互缺陷：Semi Popconfirm 的确认回调应为 `onConfirm`（原 `onOk` 未绑定，清除行程无响应），属组件迁移适配问题。E2E 会话失效用例补充「等待规划表单渲染后再触发失效」的时序修复，消除挂载请求与 expire 的既有竞态。实体手机软键盘与完整读屏验收仍待验证。
