import { expect, test } from "@playwright/test";

test("displays healthy status after the local proxy calls FastAPI", async ({
  page,
}) => {
  const health = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/health",
  );
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Travel Agent Assistant" }),
  ).toBeVisible();
  const response = await health;
  expect(response.status()).toBe(200);
  expect(await response.json()).toEqual({ status: "ok" });
  await expect(page.getByRole("status")).toHaveText("后端可用");
});

test("displays unavailable status when the health request fails", async ({
  page,
}) => {
  await page.route("**/api/health", (route) => route.abort("failed"));
  await page.goto("/");
  await expect(page.getByRole("status")).toHaveText("后端不可用");
});
