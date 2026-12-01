import { expect, test } from "@playwright/test";

const authPath = "**/api/v1/auth/me";
const workspacePath = "**/api/v1/workspace";

test("cold protected pages initialize once; login and warm navigation avoid full-screen loading", async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  await request.post("http://127.0.0.1:8000/test-only/reset-login-limit");

  let authReads = 0;
  let workspaceReads = 0;
  page.on("request", (request) => {
    if (request.method() !== "GET") return;
    const path = new URL(request.url()).pathname;
    if (path === "/api/v1/auth/me") authReads++;
    if (path === "/api/v1/workspace") workspaceReads++;
  });
  const auth = Promise.withResolvers<void>();
  await page.route(authPath, async (route) => {
    await auth.promise;
    await route.continue();
  });

  await page.goto("/login");
  const login = page.getByRole("button", { name: "登录", exact: true });
  await expect(page.getByRole("heading", { name: "欢迎回来" })).toBeVisible();
  await expect.poll(() => authReads).toBe(1);
  await expect(login).toBeDisabled();
  const startup = page.getByRole("status", { name: "应用加载中" });
  await expect(startup).toHaveCount(0);
  await page.getByLabel("用户名").fill("browser-test");
  await page
    .getByLabel("密码", { exact: true })
    .fill("synthetic-browser-password");
  auth.resolve();
  await login.click();
  await expect(page).toHaveURL(/\/plan$/);
  await expect(page.getByRole("button", { name: "生成行程" })).toBeEnabled();
  expect([authReads, workspaceReads]).toEqual([1, 1]);

  await page.getByRole("link", { name: "行程", exact: true }).click();
  await expect(page.getByRole("heading", { name: "暂无行程" })).toBeVisible();
  await page.getByRole("link", { name: "规划", exact: true }).click();
  await expect(page.getByRole("button", { name: "生成行程" })).toBeEnabled();
  expect([authReads, workspaceReads]).toEqual([1, 1]);

  async function reloadWithPendingWorkspace() {
    const workspace = Promise.withResolvers<void>();
    await page.route(
      workspacePath,
      async (route) => {
        await workspace.promise;
        await route.continue();
      },
      { times: 1 },
    );
    try {
      await page.reload();
      await expect(startup).toBeVisible();
      await expect(page.getByRole("navigation")).toHaveCount(0);
      await expect(page.getByRole("combobox", { name: "目的地" })).toHaveCount(
        0,
      );
      await expect(page.getByRole("heading", { name: "暂无行程" })).toHaveCount(
        0,
      );
    } finally {
      workspace.resolve();
    }
  }

  await reloadWithPendingWorkspace();
  await expect(page.getByRole("button", { name: "生成行程" })).toBeEnabled();
  await expect(startup).toHaveCount(0);
  expect([authReads, workspaceReads]).toEqual([2, 2]);

  await page.getByRole("link", { name: "行程", exact: true }).click();
  await expect(page.getByRole("heading", { name: "暂无行程" })).toBeVisible();
  expect([authReads, workspaceReads]).toEqual([2, 2]);

  await reloadWithPendingWorkspace();
  await expect(page.getByRole("heading", { name: "暂无行程" })).toBeVisible();
  expect([authReads, workspaceReads]).toEqual([3, 3]);

  const recheck = Promise.withResolvers<void>();
  await page.route(
    authPath,
    async (route) => {
      await recheck.promise;
      await route.continue();
    },
    { times: 1 },
  );
  await page.evaluate(() =>
    document.dispatchEvent(new Event("visibilitychange")),
  );
  try {
    await expect.poll(() => authReads).toBe(4);
    await expect(startup).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "暂无行程" })).toBeVisible();
    expect(workspaceReads).toBe(3);
  } finally {
    recheck.resolve();
  }
});

test("network failures are retryable and expiry discards a pending workspace response", async ({
  page,
}) => {
  let authReads = 0;
  let expired = false;
  await page.route(authPath, async (route) => {
    authReads++;
    if (authReads === 1) {
      await route.abort();
    } else if (expired) {
      await route.fulfill({ status: 401, json: {} });
    } else {
      await route.fulfill({
        json: { id: "test-account", username: "测试访客" },
      });
    }
  });

  const workspace = Promise.withResolvers<void>();
  const workspaceStarted = Promise.withResolvers<void>();
  let workspaceReads = 0;
  await page.route(workspacePath, async (route) => {
    workspaceReads++;
    if (workspaceReads === 1) {
      await route.abort();
      return;
    }
    workspaceStarted.resolve();
    await workspace.promise;
    await route
      .fulfill({
        json: { workspace: { id: "stale-workspace" }, active_task: null },
      })
      .catch(() => {
        // The app may have already aborted this response.
      });
  });

  await page.goto("/workspace");
  await expect(
    page.getByRole("alert").filter({ hasText: "网络连接失败" }),
  ).toContainText("网络连接失败");
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(page.getByRole("button", { name: "用户菜单" })).toHaveCount(0);
  await page.getByRole("button", { name: "重试" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "网络连接失败" }),
  ).toContainText("网络连接失败");
  await expect(page).toHaveURL(/\/workspace$/);
  await page.getByRole("button", { name: "重试" }).click();
  await workspaceStarted.promise;
  await expect(page.getByRole("status", { name: "应用加载中" })).toBeVisible();
  await expect(page.getByRole("button", { name: "用户菜单" })).toHaveCount(0);

  expired = true;
  await page.evaluate(() => {
    document.dispatchEvent(new Event("visibilitychange"));
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText("会话已失效，请重新登录。")).toBeVisible();
  workspace.resolve();
  await expect(page.getByRole("button", { name: "用户菜单" })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "登录", exact: true }),
  ).toBeEnabled();
  expect(authReads).toBe(3);
  await page.reload();
  await expect(page.getByRole("heading", { name: "欢迎回来" })).toBeVisible();
  await expect(page.getByRole("status", { name: "应用加载中" })).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "登录", exact: true }),
  ).toBeEnabled();
  expect(authReads).toBe(4);
});
