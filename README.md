# Travel Agent Assistant

Phase 4.1 提供前后端基础工程和真实本地健康检查。当前页面用于工程初始化验收。

- `frontend/` — Next.js App Router、TypeScript、Tailwind CSS 及测试
- `backend/` — FastAPI、配置管理与测试
- `docs/` — [V1.0 产品需求](docs/PRD.md) 与 [冻结的技术架构](docs/ARCHITECTURE.md)
- `poc/` — [Phase 0 验证报告](poc/results/report.md) 和 [PoC 使用说明](poc/README.md)
- [工程规范与开发计划](AGENTS.md)

## 本地环境

准备 Node.js 20.19+（20.x）或 22.12+、pnpm 9.6.0、Python 3.12 和 uv。前后端锁文件分别为 `frontend/pnpm-lock.yaml` 和 `backend/uv.lock`。后端配置也允许 Python 3.13，本阶段验收使用 3.12。

从仓库根目录分别执行以下两组命令。环境文件可选，示例值与默认值一致。已有本地配置时直接沿用或按需编辑。根目录 PoC 的 `.env` 由 PoC 独立使用。

### 后端

```sh
cd backend
cp -n .env.example .env
uv sync --locked --python 3.12
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

`http://127.0.0.1:8000/health` 返回 `{"status":"ok"}`。

### 前端

```sh
cd frontend
cp -n .env.example .env.local
pnpm install --frozen-lockfile
pnpm dev
```

打开 `http://localhost:3000`。浏览器请求同源 `/api/health`，Next.js 将其转发至后端 `/health`。未来业务请求 `/api/v1/*` 保留原路径转发。用前端 `BACKEND_ORIGIN` 指定后端地址，修改后重启开发服务；生产构建时须提供对应地址以生成 rewrite。页面按实际响应显示状态，停止后端后刷新可看到不可用状态。

## 质量检查

在 `backend/` 执行：

```sh
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy app tests
uv run --locked pytest
```

应用 Python 格式化时执行 `uv run --locked ruff format .`。

在 `frontend/` 执行：

```sh
pnpm lint
pnpm format:check
pnpm typecheck
pnpm test
pnpm build
```

应用前端格式化时执行 `pnpm format`。

Playwright 会启动两个本地服务。先停止占用 3000 和 8000 的开发进程，并确保后端已按上述步骤安装依赖：

```sh
pnpm exec playwright install chromium
pnpm test:e2e
```

已有 Chrome 时，也可用 `PLAYWRIGHT_CHANNEL=chrome pnpm test:e2e`。测试使用本地服务，不消费真实模型或高德额度。
