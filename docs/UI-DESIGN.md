# Travel Agent Assistant · 前端设计

Phase 4.6-A · 人工评审通过

依据：[PRD](PRD.md) · [技术架构](ARCHITECTURE.md) · [API](../backend/app/task_api.py) · [契约](../backend/app/task_models.py) · [行程模型](../backend/app/domain/planning.py)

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

- 默认人数 1、公共交通、适中。天数 1–7，人数为正整数，当前无人数上限。出发日按北京时间判断。境内单城市输入按后端 2–32 个汉字限制校验，不接城市搜索。兴趣可空，备注最多 1000 字符。
- 预算选填，为正的人民币整团估算，最多 10 位十进制数字、两位小数。范围包含门票、餐饮、住宿及市内交通，排除城际往返。可在备注表达硬上限。
- 已有正式行程时用 AlertDialog 确认。仅点击「确认生成并替换」发送 `confirm_replace: true`。取消确认保留表单。提交成功后进入工作台；生成失败或取消保留旧行程。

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
| Session Expired | 接口返回 401、或断线后会话校验失败，关闭订阅、清除内存视图并引导登录 |
| Disabled / Selected / Focus | 语义状态、文字及形态共同区分，焦点无遮挡。阶段用单一礼貌 live region，失败摘要可聚焦 |

打开工作台或刷新先查 GET /workspace，用 active_task 重新订阅。切换任务和离开页面时关闭旧连接。同一 EventSource 重连由浏览器携带 Last-Event-ID。接收快照时替换状态并设置序号边界，实时事件按 task_id 和 sequence 去重；序号缺口时查询快照。服务端 Workspace 是完整行程的唯一可信来源。行程、凭据及任务 ID 不写入浏览器持久存储。

## 6. 组件规划与契约

- **shadcn 原语** 按需使用 Button、Input、Textarea、Label/Field、RadioGroup、Checkbox、Tabs、AlertDialog、DropdownMenu、Alert、Skeleton。优先原生日期，数量控件组合输入和按钮。替换确认默认聚焦取消，关闭还原触发点焦点。
- **项目组件** AppHeader、UserMenu、LoginForm、TravelRequirementsForm、PreferenceSelector、TaskProgress、DayTabs、ItineraryTimeline、ItineraryItem、TransportSegment、ItineraryMap、BudgetSummary、TravelSuggestions，以及空态、错误、加载视图。日期和 POI 选择是页面共享状态。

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
- 工作台将预算移至概览区，日期在手机上单行滚动。时间轴以连续引导线连接景点和辅助节点，地图与时间轴顶部对齐，旅行建议在桌面分列。没有任务数据时隐藏进度区，任务失败及取消仍可呈现反馈。
- 本轮使用 UI-UX-PRO-MAX 本地检索复核触控间距、文本回流和导航定位。边界数据及任务状态继续通过开发预览验证。

### Phase 4.7-C 行程助手

- 桌面从工作台打开右侧 480px 对话抽屉，手机使用全屏面板。沿用森林绿与暖白 Token，关闭后回焦入口，后台任务继续执行。原生模态对话框负责键盘焦点范围，Esc 可关闭。
- 消息按用户、助手和工作台来源区分，以纯文本换行。任务受理的临时消息带独立状态，只有正式 Workspace 的助手消息可以显示「行程已更新」。查看历史时保持阅读位置，用户接近底部时跟随新消息。
- 修改和撤销均由服务端以 revision 保护。活动任务期间禁用冲突操作，撤销入口在概览和抽屉底部各一处。Enter 发送，Shift + Enter 换行，组合输入中的 Enter 交给输入法。手机有独立历史滚动区和自适应可视视口。
