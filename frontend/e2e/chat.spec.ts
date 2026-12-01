import { expect, test, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import { chooseDestination } from "./destination";

const api = "/api/v1";
const controller = "http://127.0.0.1:8000/test-only";
const helper = "AI 行程助手";

async function capture(page: Page, name: string) {
  const directory = process.env.CHAT_SCREENSHOTS;
  if (!directory) return;
  await mkdir(directory, { recursive: true });
  await page.screenshot({ path: directory + "/" + name + ".png" });
}

async function fakeMap(page: Page) {
  await page.route("https://**/*", async (route) => {
    if (!route.request().url().startsWith("https://webapi.amap.com/maps?")) {
      await route.abort();
      return;
    }
    await route.fulfill({
      contentType: "application/javascript",
      body: `
        class TestMap {
          constructor(host) { this.host = host; }
          on(event, callback) { if (event === "complete") queueMicrotask(callback); }
          add(items) { for (const item of items) if (item.content) this.host.append(item.content); }
          clearMap() { this.host.replaceChildren(); }
          destroy() { this.clearMap(); }
          setFitView() {}
        }
        window.AMap = {
          Map: TestMap,
          Marker: class { constructor(options) { this.content = options.content; } },
          Polyline: class {},
        };
      `,
    });
  });
}

async function login(page: Page) {
  await page.goto("/login");
  await page.getByLabel("用户名").fill("browser-chat");
  await page
    .getByLabel("密码", { exact: true })
    .fill("synthetic-browser-password");
  await page.getByRole("button", { name: "登录", exact: true }).click();
}

async function plan(page: Page, replace = false) {
  await chooseDestination(page, "大连");
  await page.getByLabel("旅行天数", { exact: true }).fill("2");
  await page.getByRole("button", { name: "生成行程" }).click();
  if (replace)
    await page.getByRole("button", { name: "确认生成并替换" }).click();
  await expect(page.getByRole("heading", { name: "大连行程" })).toBeVisible();
}

async function state(page: Page) {
  const response = await page.request.get(api + "/workspace");
  expect(response.ok()).toBeTruthy();
  return (await response.json()).workspace;
}

const drawer = (page: Page) => page.getByRole("dialog", { name: helper });
const composer = (page: Page) =>
  drawer(page).getByRole("textbox", { name: "消息" });

async function send(page: Page, message: string, status = 202) {
  await composer(page).fill(message);
  const response = page.waitForResponse(
    (res) =>
      res.url().endsWith(api + "/agent/chat") &&
      res.request().method() === "POST",
  );
  await composer(page).press("Enter");
  const actual = await response;
  expect(actual.status()).toBe(status);
  const body = await actual.json();
  return body.task_id as string | undefined;
}

test("real revision, reconnect, atomic workspace and undo in the drawer", async ({
  page,
  request,
}) => {
  test.setTimeout(95_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await fakeMap(page);
  await login(page);
  await plan(page);
  const original = await state(page);
  const opener = page.getByRole("button", { name: helper, exact: true });
  await expect(
    page.getByRole("button", { name: "撤销最近一次修改" }),
  ).toBeDisabled();
  await opener.click();
  await expect(drawer(page)).toBeVisible();
  await expect(
    drawer(page).getByRole("heading", { name: /想了解或调整/ }),
  ).toBeVisible();
  await capture(page, "desktop-empty");
  await drawer(page)
    .getByRole("button", { name: "第一天有哪些景点？" })
    .click();
  await expect(composer(page)).toHaveValue("第一天有哪些景点？");
  await expect(drawer(page).locator(".chat-messages li")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(opener).toBeFocused();
  await opener.click();

  await send(page, "第一天有哪些景点？");
  await expect(
    drawer(page).locator(".chat-messages li[data-role=assistant]"),
  ).toHaveCount(1);
  expect((await state(page)).revision).toBe(1);
  await capture(page, "desktop-query");
  await send(page, "调整一下");
  await expect(drawer(page).getByText("你想调整哪一天的行程？")).toBeVisible();
  await send(page, "请看看第一天");
  await expect(
    drawer(page).locator(".chat-messages li[data-role=assistant]"),
  ).toHaveCount(3);
  await send(page, "改成两人");
  await expect(
    drawer(page).getByRole("link", { name: "新建行程" }),
  ).toBeVisible();
  expect((await state(page)).revision).toBe(1);

  const pending = await send(page, "第一天停留75分钟，测试暂停");
  expect(pending).toBeTruthy();
  await expect(drawer(page).getByText("正在理解你的需求")).toBeVisible();
  await expect(drawer(page).getByText("你 · 待同步")).toBeVisible();
  await expect(
    drawer(page).getByRole("button", { name: "发送", exact: true }),
  ).toBeDisabled();
  await expect(
    drawer(page).getByRole("button", { name: "撤销最近一次修改" }),
  ).toBeDisabled();
  await capture(page, "desktop-running");
  await drawer(page).getByRole("button", { name: "关闭行程助手" }).click();
  await expect(page.getByRole("button", { name: "新建行程" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "清除行程" })).toBeDisabled();
  await expect(
    page
      .getByRole("region", { name: "任务进度" })
      .getByText("正在理解你的需求"),
  ).toBeVisible();
  expect(
    (await request.post(controller + "/disconnect/" + pending)).status(),
  ).toBe(204);
  await page.reload();
  await expect(page.getByText("连接中断，正在重连")).toBeVisible();
  await expect
    .poll(
      async () =>
        (
          await (
            await request.get(controller + "/resume-cursor/" + pending)
          ).json()
        ).cursor,
    )
    .toMatch(/^\d+$/);
  await expect(
    page
      .getByRole("region", { name: "任务进度" })
      .getByText("正在理解你的需求"),
  ).toBeVisible();
  expect(
    (await request.post(controller + "/release/" + pending)).status(),
  ).toBe(204);
  await expect(page.getByText("75 分钟").first()).toBeVisible();
  await opener.click();
  await expect(drawer(page).getByText("行程已更新")).toBeVisible();
  await expect(
    drawer(page).getByText("第一天停留75分钟，测试暂停", { exact: true }),
  ).toHaveCount(1);
  await capture(page, "desktop-modified");
  const first = await state(page);
  expect(first.revision).toBe(2);
  expect(first.itinerary.days[1]).toEqual(original.itinerary.days[1]);
  expect(first.requirements.budget_cny).toBe(original.requirements.budget_cny);

  await send(page, "请测试修改失败");
  await expect(
    drawer(page).getByText("处理失败", { exact: true }),
  ).toBeVisible();
  await expect(
    drawer(page).getByText("请重新描述需求，每次只提出一项操作。"),
  ).toBeVisible();
  await capture(page, "desktop-failed");
  expect(await state(page)).toEqual(first);
  await drawer(page).getByRole("button", { name: "重新编辑" }).click();
  await expect(composer(page)).toHaveValue("请测试修改失败");
  await send(page, "第一天停留90分钟，测试暂停");
  await expect(drawer(page).getByText("正在理解你的需求")).toBeVisible();
  await drawer(page).getByRole("button", { name: "取消任务" }).click();
  await expect(drawer(page).getByText("已取消", { exact: true })).toBeVisible();
  await capture(page, "desktop-cancelled");
  await expect.poll(async () => (await state(page)).can_undo).toBe(true);
  expect(await state(page)).toEqual(first);

  await send(page, "第一天停留90分钟");
  await expect(drawer(page).getByText("行程已更新")).toHaveCount(2);
  const second = await state(page);
  expect(second.revision).toBe(3);
  expect(second.itinerary.days[1]).toEqual(original.itinerary.days[1]);
  const initialPin = first.itinerary.days[0].items.find(
    (item: { poi: unknown }) => item.poi,
  ).poi.name;
  await drawer(page).getByRole("button", { name: "关闭行程助手" }).click();
  await expect(
    page.getByRole("button", { name: "标记 1：" + initialPin }),
  ).toBeVisible();
  await page.getByText("估算小计", { exact: true }).click();
  expect(second.requirements.budget_cny).toBe(first.requirements.budget_cny);
  await expect(page.getByText("90 分钟").first()).toBeVisible();
  await page.getByRole("button", { name: "标记 1：" + initialPin }).click();
  await expect(page.locator(".visit[aria-pressed=true]")).toContainText(
    initialPin,
  );
  await opener.click();
  await drawer(page).getByRole("button", { name: "撤销最近一次修改" }).click();
  await expect(
    drawer(page).getByText("已撤销最近一次行程修改。"),
  ).toBeVisible();
  await expect(
    drawer(page).getByRole("button", { name: "撤销最近一次修改" }),
  ).toBeDisabled();
  await capture(page, "desktop-undone");
  const restored = await state(page);
  expect(restored.revision).toBe(4);
  expect(restored.itinerary).toEqual(first.itinerary);
  expect(restored.constraints).toEqual(first.constraints);
  expect(restored.warnings).toEqual(first.warnings);
  await drawer(page).getByRole("button", { name: "关闭行程助手" }).click();
  await expect(
    page.getByRole("button", { name: "标记 1：" + initialPin }),
  ).toBeVisible();
  await expect(page.locator(".visit[aria-pressed=true]")).toContainText(
    initialPin,
  );
  await opener.click();

  const remote = await page.request.post(api + "/agent/chat", {
    headers: { Origin: "http://localhost:3000" },
    data: { message: "第一天停留90分钟", revision: 4 },
  });
  expect(remote.status()).toBe(202);
  await expect.poll(async () => (await state(page)).revision).toBe(5);
  await send(page, "版本冲突后保留文字", 409);
  await expect(
    drawer(page).getByRole("alert").filter({ hasText: "工作区版本已变化" }),
  ).toBeVisible();
  await expect(composer(page)).toHaveValue("版本冲突后保留文字");
  await drawer(page).getByRole("button", { name: "关闭行程助手" }).click();
  await page.getByRole("link", { name: "新建行程" }).click();
  await plan(page, true);
  await expect.poll(async () => (await state(page)).revision).toBe(6);
  await opener.click();
  await expect(
    drawer(page).getByRole("heading", { name: /想了解或调整/ }),
  ).toBeVisible();
  expect((await state(page)).conversation).toEqual([]);
  expect(
    (await request.post(controller + "/expire-session/browser-chat")).status(),
  ).toBe(204);
  const expired = page.waitForResponse((res) =>
    res.url().endsWith(api + "/agent/chat"),
  );
  await composer(page).fill("会话已过期");
  await composer(page).press("Enter");
  expect((await expired).status()).toBe(401);
  await expect(page).toHaveURL(/\/login$/);
  await expect(drawer(page)).toHaveCount(0);
});

test("mobile drawer wraps long messages and respects composition", async ({
  page,
}) => {
  test.setTimeout(45_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await fakeMap(page);
  await login(page);
  await plan(page);
  await page.getByRole("button", { name: helper, exact: true }).click();
  await expect(drawer(page)).toBeVisible();
  await capture(page, "mobile-empty");
  const text =
    "请说明第一天的景点安排。".repeat(38) + "<script>离线文本</script>";
  await composer(page).fill(text);
  await composer(page).dispatchEvent("keydown", {
    key: "Enter",
    isComposing: true,
    bubbles: true,
  });
  await expect(composer(page)).toHaveValue(text);
  await composer(page).press("Shift+Enter");
  await expect(composer(page)).toHaveValue(text + "\n");
  await send(page, text);
  await expect(
    drawer(page).locator(".chat-messages li[data-role=assistant]"),
  ).toHaveCount(1);
  await expect(
    drawer(page).getByText(/<script>离线文本<\/script>/),
  ).toBeAttached();
  await expect(drawer(page).locator(".chat-bubble script")).toHaveCount(0);
  const bounds = await drawer(page).boundingBox();
  expect(bounds).toMatchObject({ x: 0, y: 0, width: 390, height: 844 });
  const sizes = await drawer(page)
    .locator(".chat-history")
    .evaluate((el) => ({ scroll: el.scrollWidth, width: el.clientWidth }));
  expect(sizes.scroll).toBeLessThanOrEqual(sizes.width);
  await drawer(page)
    .locator(".chat-history")
    .evaluate((element) => {
      element.scrollTop = 0;
    });
  await capture(page, "mobile-long");
  let physical = 0;
  await page.route(
    "**/api/v1/agent/chat",
    async (route) => {
      physical++;
      const accepted = await route.fetch();
      expect(accepted.status()).toBe(202);
      await route.abort();
    },
    { times: 1 },
  );
  await composer(page).fill("第一天停留75分钟，测试暂停");
  await drawer(page).getByRole("button", { name: "发送", exact: true }).click();
  await expect(
    drawer(page).getByRole("alert").filter({ hasText: "请求结果未确认" }),
  ).toBeVisible();
  await expect(drawer(page).getByText("正在理解你的需求")).toBeVisible();
  await expect(
    drawer(page).getByRole("button", { name: "发送", exact: true }),
  ).toBeDisabled();
  expect(physical).toBe(1);
  await drawer(page).getByRole("button", { name: "取消任务" }).click();
  await expect(drawer(page).getByText("已取消", { exact: true })).toBeVisible();
  await expect(composer(page)).toHaveValue("第一天停留75分钟，测试暂停");
  await drawer(page).getByRole("button", { name: "关闭行程助手" }).click();
  await page.getByRole("button", { name: "用户菜单" }).click();
  await page.getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await login(page);
  await expect(page).toHaveURL(/\/plan$/);
});
