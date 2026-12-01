---
title: 系统架构
description: 从同源请求到任务管理、两条工作流和外部工具边界。
---

浏览器只与 Next.js 同源入口交互。FastAPI 负责认证、任务和业务状态。Agent 工作流从服务层获取必要输入，返回候选或处理结果，正式工作区只能经服务层提交。

![系统流向图。浏览器到 Next.js，再到 FastAPI 和任务管理；模型和 MCP 由各自适配层接入，地图另经固定代理。](/diagrams/system.svg)

## 应用路径

1. 用户登录后，浏览器使用 HttpOnly 会话 Cookie 发起表单及工作区请求。
2. Next.js 将同源业务请求代理到 FastAPI。FastAPI 校验会话与 Origin 等访问条件。
3. TaskManager 异步受理规划或修改，并通过 SSE 发送状态与进度。
4. Planning 或 Revision 经 ModelClient 和 ToolExecutor 使用被允许的数据和模型能力。
5. 服务层核对提交条件，写入结果后，前端重新获取正式快照。

地图 SDK 的同源入口独立于业务 REST。根级代理固定目标和路径、验证正式会话，服务端安全配置不会交给浏览器。地图交互的真实验证范围见 [成果与局限](/outcomes/)。

## 状态边界

账号配置在文件中持久化。会话、任务和正式工作区保存在单 Worker 进程内。前端用 Zustand 保留同一浏览器文档的内存视图，刷新后以服务端为准。浏览器不持久化会话凭据或完整行程。

## 运行边界

业务应用可用 Docker Compose 本地运行，Development、Test 和正式构建配置分开。这个展示站本身是独立静态输出，构建和浏览无需业务进程、账号或供应商密钥。

延伸阅读 [技术选型](/stack/)、[任务与状态管理](/task-state/)。
