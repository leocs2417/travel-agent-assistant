# 第三方依赖、数据与素材声明

本项目自身未采用开源许可证，源码相关权利由作者保留，版权声明见 [README.md](README.md) 的「使用声明」。本文件仅汇总项目使用的第三方依赖、数据与素材的许可证及来源信息，不构成对第三方权利的授予或限制。

各依赖包的完整许可证原文随包分发（如 `node_modules/<包>/LICENSE`、后端虚拟环境中的 `*.dist-info`）。若本文件与包内许可证原文存在出入，以包内原文为准。

## 运行时依赖

### 后端（Python）

| 依赖 | 许可证 |
| --- | --- |
| FastAPI | MIT |
| Uvicorn | BSD-3-Clause |
| Pydantic / pydantic-settings | MIT |
| LangGraph / LangChain Core | MIT |
| MCP Python SDK | MIT |
| HTTPX / httpx-sse | BSD-3-Clause / MIT |
| AnyIO | MIT |

### 业务前端（Node.js）

| 依赖 | 许可证 |
| --- | --- |
| Next.js | MIT |
| React / React DOM | MIT |
| Semi Design（`@douyinfe/semi-ui-19`、`@douyinfe/semi-icons`） | MIT |
| react-hook-form、`@hookform/resolvers` | MIT |
| Zod | MIT |
| Zustand | MIT |
| lucide-react | ISC |
| Geist 字体包（`geist`） | SIL Open Font License 1.1 |

### 文档站（`website/`）

| 依赖 | 许可证 |
| --- | --- |
| Astro | MIT |
| `@astrojs/starlight` | MIT |
| Pagefind（`pagefind`、`@pagefind/default-ui`） | MIT |
| Sharp | Apache-2.0 |

## 仅构建或测试期使用的依赖

| 依赖 | 许可证 | 说明 |
| --- | --- | --- |
| lightningcss | MPL-2.0 | Tailwind CSS 构建期使用，不随静态站点分发 |
| axe-core | MPL-2.0 | 前端无障碍测试使用，不随产物分发 |
| Sharp 依赖的 libvips | LGPL-3.0 | 仅在构建期优化图片，不随 `website/dist/` 分发 |

MPL-2.0 为文件级弱著佐权，上述依赖未被修改，且不随发布产物分发；其许可证声明随对应包保留。

## 第三方数据

- `backend/app/domain/data/cities.json`：行政区划与城市别名数据，许可证 **CC0-1.0**。
  - 来源：<https://github.com/yescallop/areacodes>（2025 年版数据文件）
  - 权威依据：民政部行政区划信息（<https://dmfw.mca.gov.cn/XzqhVersionPublish.html>）
  - 数据日期：2025-12-31
  - 文件校验（SHA-256）：`73520f533c8e3f1aadb3bb55166656a491fb1e7703b2e2172e5694ec8845bab0`

## 图片与图表素材

- 文档站产品截图（`website/src/assets/product/`）：取自本项目离线演示运行的应用界面，行程、对话与地图均为合成数据，地图为合成示意底图，不含真实地图瓦片、高德原始数据或真实账号信息；页面已标注「离线合成演示」。
- 流程图与示意图（`website/public/diagrams/`、`website/src/assets/showcase-flow.svg`）：本项目自制 SVG。

## 第三方服务

项目默认不启用真实 LLM、MCP 与地图服务。任何启用第三方服务的使用者，须自行遵守对应供应商的服务条款、数据使用政策及授权范围。
