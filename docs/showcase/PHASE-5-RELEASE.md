# 文档站构建与验收

在 `website/` 下使用 `.nvmrc` 指定的 Node 版本。

```sh
pnpm install --frozen-lockfile
pnpm check
pnpm build
```

检查静态页面、404、Pagefind 搜索、移动端导航和站内链接。发布前核对第三方素材授权，并检查构建产物是否包含凭据、个人信息或运行环境配置。文档站独立于业务应用。
