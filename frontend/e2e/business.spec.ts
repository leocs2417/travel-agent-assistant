import { expect, test, type Page } from "@playwright/test";
import { chooseDestination } from "./destination";

const base = "/api/v1";
async function login(page: Page) {
  await page.getByLabel("用户名").fill("browser-test");
  await page
    .getByLabel("密码", { exact: true })
    .fill("synthetic-browser-password");
  await page.getByRole("button", { name: "登录", exact: true }).click();
}

async function prepare(page: Page, days: string, notes = "") {
  await chooseDestination(page, "大连");
  await page.getByLabel("旅行天数", { exact: true }).fill(days);
  await page.getByLabel(/其他旅行需求/).fill(notes);
}
async function submit(page: Page, replace = false) {
  const response = page.waitForResponse(
    (value) =>
      value.url().endsWith(base + "/agent/plan") &&
      value.request().method() === "POST",
  );
  await page.getByRole("button", { name: "生成行程", exact: true }).click();
  if (replace) {
    // Semi Modal 的 role 是 "dialog"（title 自动成为可访问名称），非 Radix 的 "alertdialog"。
    await expect(
      page.getByRole("dialog", { name: "替换当前行程？" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "确认生成并替换" }).click();
  }
  const accepted = await response;
  expect(accepted.status()).toBe(202);
  expect(accepted.request().postDataJSON()).toMatchObject({ city: "大连" });
  expect(accepted.request().postDataJSON().confirm_replace).toBe(
    replace ? true : undefined,
  );
  return (await accepted.json()).task_id as string;
}

async function reloadWorkspace(page: Page) {
  const workspace = Promise.withResolvers<void>();
  await page.route(
    "**/api/v1/workspace",
    async (route) => {
      await workspace.promise;
      await route.continue();
    },
    { times: 1 },
  );
  try {
    await page.reload();
    await expect(
      page.getByRole("status", { name: "应用加载中" }),
    ).toBeVisible();
    await expect(page.getByRole("navigation")).toHaveCount(0);
    await expect(
      page.getByRole("heading", { name: /^(正在生成行程|大连行程)$/ }),
    ).toHaveCount(0);
  } finally {
    workspace.resolve();
  }
}

test("browser to FastAPI, real Graph, SSE and atomic workspace", async ({
  page,
  request,
}) => {
  test.setTimeout(60_000);
  let sdkAvailable = false;
  // This intercept is installed before any product route is opened. No request leaves localhost.
  await page.route("https://**/*", async (route) => {
    if (
      !sdkAvailable ||
      !route.request().url().startsWith("https://webapi.amap.com/maps?")
    ) {
      await route.abort();
      return;
    }
    await route.fulfill({
      contentType: "application/javascript",
      body: `
        class TestMap {
          constructor(host) { this.host = host; }
          on(name, fn) { if (name === "complete") queueMicrotask(fn); }
          add(overlays) { for (const { content } of overlays) if (content) this.host.append(content); }
          clearMap() { this.host.replaceChildren(); }
          destroy() { this.clearMap(); }
          setFitView() { this.host.dataset.fit = "true"; }
        }
        window.AMap = {
          Map: TestMap,
          Marker: class { constructor(options) { this.content = options.content; } },
          Polyline: class {},
        };
      `,
    });
  });
  await page.goto("/workspace");
  await expect(page).toHaveURL(/\/login$/);
  const proxy = "/_AMapService/";
  const noSession = await page.request.get(proxy + "v3/log/init");
  expect(noSession.status()).toBe(401);
  expect(await noSession.text()).toBe("");
  const disallowed = await page.request.get(proxy + "v5/place/text");
  expect(disallowed.status()).toBe(404);
  expect(await disallowed.text()).toBe("");
  await page.getByLabel("用户名").fill("browser-test");
  await page.getByLabel("密码", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "用户名或密码错误" }),
  ).toBeVisible();
  await login(page);
  await expect(page).toHaveURL(/\/plan$/);
  const sessionCookies = await page
    .context()
    .cookies("http://localhost:3000" + proxy + "v3/log/init");
  expect(
    sessionCookies.filter((cookie) => cookie.name === "travel_session"),
  ).toEqual([
    expect.objectContaining({ path: "/", httpOnly: true, sameSite: "Lax" }),
  ]);
  await prepare(page, "1", "测试暂停规划");
  await page.getByLabel(/总预算/).fill("1");
  const id = await submit(page);
  await expect(page).toHaveURL(/\/workspace$/);
  await expect(page.getByText("核对旅行需求", { exact: true })).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "正在生成行程" }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "暂无行程" })).toHaveCount(0);
  expect(
    (
      await request.post("http://127.0.0.1:8000/test-only/disconnect/" + id)
    ).status(),
  ).toBe(204);
  await reloadWorkspace(page);
  await expect(page.getByText("连接中断，正在重连")).toBeVisible();
  await expect
    .poll(async () => {
      const result = await request.get(
        "http://127.0.0.1:8000/test-only/resume-cursor/" + id,
      );
      return (await result.json()).cursor;
    })
    .toMatch(/^\d+$/);
  await expect(page.getByText("核对旅行需求", { exact: true })).toBeVisible();
  await expect(page.getByText("连接中断，正在重连")).toHaveCount(0);
  await page.getByRole("link", { name: "规划", exact: true }).click();
  await prepare(page, "1");
  await expect(
    page.getByRole("button", { name: "生成行程", exact: true }),
  ).toBeDisabled();
  await expect(page.getByText("请等待当前任务结束后再规划。")).toBeVisible();
  const concurrent = await page.request.post(base + "/agent/plan", {
    headers: { Origin: "http://localhost:3000" },
    data: {
      city: "大连",
      days: 1,
      departure: await page
        .getByLabel("出发日期", { exact: true })
        .inputValue(),
    },
  });
  expect(concurrent.status()).toBe(409);
  expect((await concurrent.json()).error.code).toBe("WORKSPACE_BUSY");
  await page.getByRole("link", { name: "行程", exact: true }).click();
  await expect(page.getByText("核对旅行需求", { exact: true })).toBeVisible();
  const authoritative = page.waitForResponse(
    (r) => r.url().endsWith("/api/v1/workspace") && r.ok(),
  );
  expect(
    (
      await request.post("http://127.0.0.1:8000/test-only/release/" + id)
    ).status(),
  ).toBe(204);
  expect((await (await authoritative).json()).workspace.revision).toBe(1);
  await expect(page.getByRole("heading", { name: "大连行程" })).toBeVisible();
  await expect(
    page.getByText("地图加载失败，仍可查看文本行程。"),
  ).toBeVisible();
  await expect(
    page.getByText(/滨海历史文化与自然景观综合展示中心/),
  ).toBeVisible();
  await expect(page.getByText(/公共观景平台访客入口/)).toBeVisible();
  await expect(page.getByText("当天预报不可用")).toBeVisible();
  await page.getByText("估算小计", { exact: true }).click();
  await expect(
    page.getByText("已知项目的估算小计已超出预算目标。"),
  ).toBeVisible();
  await expect(page.getByText("未知／未计入").first()).toBeVisible();

  await page.getByRole("link", { name: "新建行程" }).click();
  await prepare(page, "1", "测试暂停规划");
  await submit(page, true);
  await expect(page.getByRole("heading", { name: "大连行程" })).toBeVisible();
  await page.getByRole("button", { name: "取消生成" }).click();
  await expect(page.getByText("已取消", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "大连行程" })).toBeVisible();

  await page.getByRole("link", { name: "新建行程" }).click();
  await prepare(page, "1", "测试规划失败");
  await submit(page, true);
  await expect(page.getByText("生成失败", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "大连行程" })).toBeVisible();
  await page.getByRole("link", { name: "重新规划" }).click();
  await prepare(page, "7");
  await submit(page, true);
  const dates = page.getByRole("navigation", { name: "行程日期" });
  await expect(dates.getByRole("button")).toHaveCount(7);
  await dates.getByRole("button", { name: /第 7 天/ }).click();
  await expect(page.getByRole("heading", { name: "样本游览" })).toBeVisible();
  sdkAvailable = true;
  await reloadWorkspace(page);
  await expect(dates.getByRole("button")).toHaveCount(7);
  const visit = page
    .getByRole("button", { name: /滨海历史文化与自然景观综合展示中心/ })
    .filter({ hasText: "分钟" });
  await visit.click();
  const firstPin = page.getByRole("button", { name: /标记 1：/ });
  await expect(firstPin).toHaveAttribute("aria-pressed", "true");
  const secondPin = page.getByRole("button", { name: /标记 2：/ });
  await secondPin.click();
  await expect(page.locator(".visit[aria-pressed=true]")).not.toContainText(
    "零号",
  );
  await expect(page.locator(".amap-canvas")).toHaveAttribute(
    "data-fit",
    "true",
  );
  // 清除行程使用 Semi Popconfirm 二次确认（okText="清除"），不再是原生 window.confirm。
  await page.getByRole("button", { name: "清除行程" }).click();
  await page.getByRole("button", { name: "清除", exact: true }).click();
  await expect(page.getByRole("heading", { name: "暂无行程" })).toBeVisible();
  await page.getByRole("button", { name: "用户菜单" }).click();
  const logout = page.getByRole("menuitem", { name: "退出登录" });
  await expect(logout).toHaveCSS("display", "flex");
  await expect(logout).toHaveCSS("align-items", "center");
  await logout.click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await page.request.get(proxy + "v3/log/init")).status()).toBe(401);
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/workspace");
  await expect(page).toHaveURL(/\/login$/);
  await login(page);
  await expect(page).toHaveURL(/\/plan$/);
  await expect(page.getByRole("button", { name: "生成行程" })).toBeVisible();
  expect(
    (
      await request.post(
        "http://127.0.0.1:8000/test-only/expire-session/browser-test",
      )
    ).status(),
  ).toBe(204);
  // Returning to the tab revalidates the shared session without remounting a page.
  await page.evaluate(() =>
    document.dispatchEvent(new Event("visibilitychange")),
  );
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText("会话已失效，请重新登录。")).toBeVisible();
  expect(
    (
      await request.post("http://127.0.0.1:8000/test-only/reset-login-limit")
    ).status(),
  ).toBe(204);
  for (let attempt = 0; attempt < 8; attempt += 1) {
    const denied = await page.request.post(base + "/auth/login", {
      headers: { origin: "http://localhost:3000" },
      data: { username: "browser-test", password: "wrong" },
    });
    expect(denied.status()).toBe(401);
  }
  await login(page);
  await expect(
    page.getByRole("alert").filter({ hasText: "登录尝试过多" }),
  ).toBeVisible();
  expect(
    (
      await request.post("http://127.0.0.1:8000/test-only/reset-login-limit")
    ).status(),
  ).toBe(204);
});
