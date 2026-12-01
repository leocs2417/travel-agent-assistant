# Travel Agent Assistant 展示文档站

独立的 Astro Starlight 静态站。业务前后端、Docker 和供应商服务均不参与构建或运行。本站使用独立的 `package.json`、`pnpm-lock.yaml`、`.nvmrc` 和 `node_modules`，Node 版本与依赖不与 `frontend/` 业务前端共享或相互影响。

## 本地运行

Astro 7.4.13 要求 Node.js 22.23.4 或更高版本（见 `package.json` 的 `engines`），本机验证版本为 Node.js 24.12.0、pnpm 9.6.0。`website/.nvmrc` 固定验证版本，使用 nvm 时可在进入目录后先执行 `nvm use`。请在仓库根目录执行：

```sh
cd website
pnpm install --frozen-lockfile
pnpm dev
```

开发服务默认绑定本地 `127.0.0.1:4321`。在同一目录可执行：

```sh
pnpm check
pnpm build
pnpm preview
```

静态构建产物位于 `dist/`。验证全文搜索请使用构建后的预览，开发服务器不会生成 Pagefind 的静态索引。

## 编辑文档

- 文章位于 `src/content/docs/`，使用 Markdown 或 MDX。文件相对路径决定路由。
- 在文章 frontmatter 中提供标题与摘要，在 `astro.config.mjs` 中配置导航。左侧导航、右侧目录、搜索、主题切换与页间导航使用 Starlight。
- 首页为 `src/content/docs/index.mdx`，主题样式在 `src/styles/showcase.css`。
- 自制流程图位于 `public/diagrams/`，首页示意图位于 `src/assets/`。图表需对照当前代码并提供替代文本。
- 将素材与实现、来源、授权和脱敏审核记录对应起来。当前产品截图均为离线合成演示界面，地图为示意底图；接入真实地图或第三方素材前须先审核授权。内部研发和审核资料留在仓库的 docs 目录。站点仅构建 website 下的正式文档和素材。构建无需业务环境文件或秘密。

## 发布

正式访问地址：<https://showcase.example.invalid>。`astro.config.mjs` 的 `site` 已设为该地址，站点挂在子域名根路径，不设 `base`。

部署在本地完成构建，仅将 `dist/` 上传到托管平台的独立 Nginx 静态站点。站点不启动业务前端、后端或任何常驻 Node.js 进程。GitHub 用于托管源码，历史方案 GitHub Pages 已取消。实际发布状态、HTTPS、更新与回滚见 [发布记录](../docs/showcase/PHASE-5-RELEASE.md)，安全与授权审查见 [公开审查清单](../docs/showcase/PUBLIC-RELEASE-CHECKLIST.md)。
