---
title: 技术选型
description: 业务界面、数据契约、工作流与基础设施的职责。
---

| 层级 | 选择 | 在项目中的职责 |
| --- | --- | --- |
| 业务前端 | Next.js 15 App Router、React 19、TypeScript、Semi Design、Tailwind CSS | 页面、同源代理、交互与可视化 |
| 表单与状态 | React Hook Form、Zod、Zustand | 录入与约束检查、浏览器文档内会话和工作区视图 |
| 后端 | Python 3.12、FastAPI、Pydantic、Uvicorn | REST、SSE、输入输出契约与单 Worker 服务 |
| 工作流 | LangGraph | 状态驱动的节点、条件路由、有限修正 |
| 供应商接入 | OpenAI SDK、MCP SDK、高德 JS API | 模型、受控地图工具及地图显示 |
| 开发与验证 | pnpm、uv、Docker Compose、pytest、Vitest、Playwright | 独立依赖、开发容器、离线测试 |

## 取舍

同源应用入口让前端使用会话 Cookie 和 SSE，并由服务端限制地图代理的目标与路径。集中在一个短生命周期工作区，使单 Worker 内存存储足以支持当前范围。代价是重启后状态不能恢复，也没有横向扩展或历史行程管理。

Pydantic 在模型、工具及 API 的边界提供可检查的约束；确定性程序负责计算、验证和提交。LangGraph 管理各节点如何进入下一步。开发时可把上游替换成合成传输，验证错误和低频场景。

本展示站另用 Astro Starlight 静态输出，依赖及构建与业务应用独立。[系统架构](/architecture/) 展示实际数据流。
