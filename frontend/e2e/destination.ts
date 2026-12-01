import { expect, type Page } from "@playwright/test";

export async function chooseDestination(page: Page, city: string) {
  const destination = page.getByRole("combobox", { name: "目的地" });
  await destination.click();
  await page.getByPlaceholder("搜索中文、拼音或首字母").fill(city);
  await page
    .getByRole("option")
    .filter({ hasText: new RegExp(`^${city}$`) })
    .click();
  await expect(destination).toContainText(city);
}
