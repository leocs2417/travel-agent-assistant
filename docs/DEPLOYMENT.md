# Docker 运行与更新

Compose 是默认运行入口。Next.js 对外提供页面、同源 REST 和 SSE，通过内部地址 `http://backend:8000` 连接 FastAPI。默认只发布 `127.0.0.1:3000`。两个容器均以非 root 用户运行，后端固定一个 Worker。前端使用 Next.js standalone，后端按 uv 锁文件安装运行依赖。

## 本地启动

在仓库根目录执行。需要 Docker Engine 和支持可选 `env_file` 的 Docker Compose（2.24+）。

```sh
docker compose up -d --build --wait
docker compose ps
curl -fsS http://localhost:3000/api/health
docker compose logs --tail=100 backend frontend
```

通过 `http://localhost:3000/login` 登录。空账号卷可以交互式创建预置账号：

```sh
docker compose exec backend python -m scripts.manage_users add local-user
docker compose exec backend python -m scripts.manage_users list
```

已有本机账号可一次性导入。以下命令仅在容器账号文件不存在时写入，使用标准输入传输文件，并用业务 CLI 读取校验。源文件保留。

```sh
docker compose exec -T backend python -c 'import os, sys; from app.config import Settings; from app.users import UserConfig; os.umask(0o077); data = sys.stdin.buffer.read(); UserConfig.model_validate_json(data); f = Settings().user_file.open("xb"); f.write(data); f.close()' < backend/runtime/users.json
docker compose exec backend python -m scripts.manage_users list
```

账号文件保存在 Compose 的 `accounts` 命名卷。停止使用 `docker compose down`，保留账号卷。会话、工作区及任务仍存在内存中，容器重启后需重新登录。删除卷会清除账号。

## 服务器部署与更新

在服务器获取经过评审的版本后，使用部署专用的 Compose 环境文件，并在后端运行配置中按需设置已获授权的供应商参数。Compose 默认读取可选的 `backend/.env`。可用 `TRAVEL_BACKEND_ENV_FILE` 指定另一份受保护文件。真实 LLM 和 MCP 分别由 `TRAVEL_DOCKER_REAL_LLM_ENABLED` 和 `TRAVEL_DOCKER_REAL_MCP_ENABLED` 显式开启，默认关闭。日常部署配置应省略一次性先导许可路径。

部署环境文件示例，其中域名替换为实际 HTTPS 入口：

```dotenv
TRAVEL_DOCKER_ENVIRONMENT=production
TRAVEL_DOCKER_COOKIE_SECURE=true
TRAVEL_DOCKER_ALLOWED_ORIGINS='["https://travel.example.com"]'
TRAVEL_BIND_IP=127.0.0.1
TRAVEL_FRONTEND_PORT=3000
TRAVEL_DOCKER_REAL_LLM_ENABLED=false
TRAVEL_DOCKER_REAL_MCP_ENABLED=false
AMAP_MAP_ENABLED=0
```

HTTPS 反代指向宿主机上的前端绑定端口。需保留浏览器 Origin，并为 SSE 禁用代理缓冲、设置足够的读取超时。后端仅使用 Compose 内部网络。真实反代环境的 Cookie 和 SSE 还需在目标服务器验收。

```sh
git pull --ff-only
docker compose --env-file /path/to/deploy.env up -d --build --wait
docker compose --env-file /path/to/deploy.env ps
curl -fsS http://127.0.0.1:3000/api/health
```

回滚时用之前的已知版本重新构建并启动，保留同一 Compose 项目名和账号卷。升级或回滚前备份账号卷，避免使用 `down -v`。启动和更新流程仅涉及本地镜像构建和容器更换，代码同步或镜像发布由部署负责人执行。

地图默认关闭。独立验收通过且域名、许可及额度确认后，配置构建期公开的 `NEXT_PUBLIC_AMAP_JS_API_KEY`、仅注入前端服务端运行环境的 `AMAP_JS_SECURITY_CODE` 以及 `AMAP_MAP_ENABLED=1`。替换公开 JS Key 时重建镜像。高德 Web 服务 Key 和模型 Key 只配置在后端。镜像构建上下文排除环境文件、账号和运行时数据。地图代理由 Next.js 同源处理，入口为根级 `/_AMapService`。HTTPS 反代应把该路径交给前端，转发 Cookie。新版会话 Cookie 作用域为 `/`，登录和退出时会清除旧的 `/api/v1` Cookie。此前告警的真实复验仍待单独授权，详见 [验收记录](ACCEPTANCE.md)。

### 本机启用真实功能

本机获授权启用真实功能时，使用 Git 忽略的 `.env.docker.local` 保存开关及公开 JS Key，既有根目录 `.env` 为前端提供服务端安全密钥。启动和更新都使用同一组文件，使 Compose 保留本地启用状态：

```sh
docker compose --env-file .env --env-file .env.docker.local up -d --build --wait
```

使用不带本地覆盖的默认 Compose 命令重新创建服务时，真实功能将恢复为默认关闭状态。真实 SDK 对根级路径的复验尚待执行。
