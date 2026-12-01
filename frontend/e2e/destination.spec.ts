import { expect, test } from "@playwright/test";

test("destinations support popular picks, province groups, and single-city search", async ({
  page,
}) => {
  await page.goto("/plan?preview=1");
  const destination = page.getByRole("combobox", { name: "目的地" });
  const search = page.getByPlaceholder("搜索中文、拼音或首字母");
  const list = page.getByRole("listbox");
  await expect(destination).toContainText("请选择旅行目的地");
  await destination.click();
  const popular = page.getByRole("region", { name: "热门目的地" });
  await expect(popular.getByRole("button")).toHaveCount(10);
  await popular.getByRole("button", { name: "成都", exact: true }).click();
  await expect(destination).toContainText("成都");
  await expect(destination).toHaveAttribute("aria-expanded", "false");

  await destination.click();
  await search.fill("大理");
  await expect(list.getByText("云南", { exact: true })).toBeVisible();
  await expect(
    list.getByRole("option").filter({ hasText: /^大理市$/ }),
  ).toBeVisible();
  await list
    .getByRole("option")
    .filter({ hasText: /^大理白族自治州$/ })
    .click();
  await expect(destination).toContainText("大理白族自治州");

  await destination.click();
  await search.fill("xia men");
  await expect(
    list.getByRole("option").filter({ hasText: /^厦门$/ }),
  ).toBeVisible();
  await search.press("ArrowDown");
  await search.press("Enter");
  await expect(destination).toContainText("厦门");

  await destination.click();
  await search.fill("CQ");
  await expect(list.getByText("重庆", { exact: true })).not.toHaveCount(0);
  await list
    .getByRole("option")
    .filter({ hasText: /^重庆$/ })
    .click();
  await expect(destination).toContainText("重庆");

  await expect(page.getByRole("button", { name: "清除选择" })).toHaveCount(0);
  await destination.click();
  await page.getByRole("button", { name: "清除选择" }).click();
  await expect(destination).toBeFocused();
  await expect(destination).toHaveAttribute("aria-invalid", "true");
  await expect(page.locator("#city-error")).toHaveText("请选择旅行目的地");
  await destination.click();
  await search.fill("不存在的旅行城市");
  await expect(
    list.getByText("未找到匹配城市，试试其他关键词。"),
  ).toBeVisible();
  await expect(
    list.getByRole("option", { name: "不存在的旅行城市" }),
  ).toHaveCount(0);
  await search.press("Enter");
  await expect(destination).toHaveAttribute("aria-expanded", "false");
  await expect(destination).toContainText("请选择旅行目的地");
  await page.getByRole("button", { name: "生成行程" }).click();
  await expect(page.locator("#city-error")).toHaveText("请选择旅行目的地");
  await expect(page).toHaveURL(/\/plan/);
});

test.describe("mobile destination selector", () => {
  test.use({ viewport: { width: 320, height: 760 }, hasTouch: true });

  test("keeps the dropdown within the viewport and supports touch selection and clearing", async ({
    page,
  }) => {
    await page.goto("/plan?preview=1");
    const destination = page.getByRole("combobox", { name: "目的地" });
    await destination.tap();
    const popup = page.locator(".destination-dropdown");
    await expect(popup).toBeInViewport({ ratio: 1 });
    const search = page.getByPlaceholder("搜索中文、拼音或首字母");
    await search.fill("dl");
    await page
      .getByRole("option")
      .filter({ hasText: /^大连$/ })
      .tap();
    await expect(destination).toContainText("大连");
    await expect(page.getByRole("button", { name: "清除选择" })).toHaveCount(0);
    await destination.tap();
    await page.getByRole("button", { name: "清除选择" }).tap();
    await expect(destination).toContainText("请选择旅行目的地");
  });
});
