import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";

test("login validation, keyboard focus and password toggle", async ({
  page,
}) => {
  await page.goto("/login?preview=1");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByText("请输入用户名")).toBeVisible();
  await page.getByLabel("密码", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "显示密码" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("密码", { exact: true })).toHaveAttribute(
    "type",
    "text",
  );
  await expect(page.getByLabel("密码", { exact: true })).toHaveValue("wrong");
  await page.getByLabel("用户名").fill("preview");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.locator("main").getByRole("alert")).toContainText(
    "登录失败",
  );
  await page.getByLabel("密码", { exact: true }).fill("preview");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/workspace\?preview=1/);
});

test("plan preserves form while confirming replacement", async ({ page }) => {
  await page.goto("/plan?preview=1&replace=1");
  await expect(page.getByLabel("旅行天数", { exact: true })).toHaveValue("3");
  await expect(page.getByLabel("出行人数", { exact: true })).toHaveValue("1");
  await page.getByRole("button", { name: "生成行程" }).click();
  await expect(page.locator("main").getByRole("alert")).toBeFocused();
  await page.getByLabel("目的地").fill("大连");
  await page.getByText("历史文化", { exact: true }).click();
  await page.getByText("自然风光", { exact: true }).click();
  await page.getByRole("button", { name: "生成行程" }).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("目的地")).toHaveValue("大连");
  await page.getByRole("button", { name: "生成行程" }).click();
  await page.getByRole("button", { name: "确认生成并替换" }).click();
  await expect(page.getByText(/已确认替换/)).toBeVisible();
});

test("workspace links day, map and itinerary and preserves data during faults", async ({
  page,
}) => {
  await page.goto("/workspace?preview=1");
  await page.getByRole("button", { name: /第 2 天/ }).click();
  await page.getByRole("button", { name: /城市博物馆.*文化区/ }).click();
  await expect(
    page.getByRole("button", { name: /标记 1：城市博物馆/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: /标记 2：旧街广场/ }).click();
  await expect(
    page.getByRole("button", { name: /旧街广场.*中央步行区/ }),
  ).toHaveAttribute("aria-pressed", "true");
  await page.getByText("估算小计", { exact: true }).click();
  await expect(page.getByText("未知／未计入")).toBeVisible();
  await page
    .getByLabel("模拟任务阶段")
    .selectOption({ label: "7 · repair_itinerary" });
  await expect(page.getByText("修正行程")).toBeVisible();
  await page.getByLabel("模拟重连").check();
  await expect(page.getByText("连接中断，正在重连")).toBeVisible();
  await page.getByRole("button", { name: "取消生成" }).click();
  await expect(page.getByText("已取消", { exact: true })).toBeVisible();
  await page.getByLabel("模拟任务阶段").selectOption({ label: "11 · FAILED" });
  await expect(page.getByText("示例任务失败，请重新规划。")).toBeVisible();
  await page.getByLabel("模拟地图状态").selectOption("failed");
  await expect(page.getByText(/地图加载失败/)).toBeVisible();
  await expect(page.getByText("城市博物馆", { exact: true })).toBeVisible();
});

for (const [width, height] of [
  [1440, 900],
  [1024, 768],
  [768, 1024],
  [390, 844],
]) {
  test(`three screens fit ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    for (const route of ["login", "plan", "workspace"]) {
      await page.goto(`/${route}?preview=1`);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
      if (route === "plan" && width === 1440) {
        await expect(
          page.getByRole("link", { name: "规划", exact: true }),
        ).toHaveAttribute("aria-current", "page");
        await expect(
          page.getByRole("button", { name: "生成行程" }),
        ).toBeInViewport({ ratio: 1 });
      }
      if (process.env.UI_SCREENSHOTS && (width === 1440 || width === 390)) {
        await mkdir(process.env.UI_SCREENSHOTS, { recursive: true });
        await page.screenshot({
          path: `${process.env.UI_SCREENSHOTS}/${route}-${width}.png`,
          fullPage: true,
        });
      }
    }
    if (width < 1024) {
      await page.getByRole("button", { name: /海岸步道.*滨海区/ }).click();
      await page.getByRole("button", { name: "地图", exact: true }).click();
      await expect(
        page.getByRole("button", { name: /标记 1：海岸步道/ }),
      ).toHaveAttribute("aria-pressed", "true");
    }
  });
}

test("mobile handles one and seven days, long content and replanning", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/workspace?preview=1");
  await expect(page.getByRole("region", { name: "任务进度" })).toHaveCount(0);
  const duration = page.getByLabel("模拟行程天数");
  const nav = page.getByRole("navigation", { name: "行程日期" });
  await duration.selectOption("1");
  await expect(nav.getByRole("button")).toHaveCount(1);
  await duration.selectOption("7");
  await expect(nav.getByRole("button")).toHaveCount(7);
  const last = nav.getByRole("button", { name: /第 7 天/ });
  await last.focus();
  await page.keyboard.press("Enter");
  await expect(last).toHaveAttribute("aria-pressed", "true");
  const bounds = await last.boundingBox();
  expect(bounds && bounds.x + bounds.width).toBeLessThanOrEqual(390);
  await expect(
    page.getByText(/滨海历史文化与城市自然景观综合展示中心/),
  ).toBeVisible();
  await expect(page.getByText(/公共观景平台访客入口/)).toBeVisible();
  await expect(page.getByText(/滨海步道部分路段无遮阴/)).toBeVisible();
  await page
    .getByLabel("模拟任务阶段")
    .selectOption({ label: "2 · retrieve_pois" });
  await expect(page.getByRole("button", { name: "取消生成" })).toBeVisible();
  await page.getByText("估算小计", { exact: true }).click();
  await expect(page.getByText("未知／未计入")).toBeVisible();
  await page.getByLabel("模拟地图状态").selectOption("unavailable");
  await page.getByRole("button", { name: "地图", exact: true }).click();
  await expect(page.getByText(/地图暂不可用/)).toBeVisible();
  await page.getByRole("button", { name: "行程", exact: true }).click();
  await expect(page.getByText(/公共观景平台访客入口/)).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
