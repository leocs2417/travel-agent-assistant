import { expect, test } from "@playwright/test";

test("production routes never return the fixture even when the preview switch is set", async ({
  page,
}) => {
  for (const path of ["login", "plan", "workspace"]) {
    const response = await page.goto("/" + path + "?preview=1");
    expect(response?.ok()).toBeTruthy();
    if (!response) throw new Error("No navigation response");
    const html = await response.text();
    expect(html).not.toContain("合成预览");
    expect(html).not.toContain("预览控制");
    expect(html).not.toContain("LoginPreview");
    expect(html).not.toContain("PlanPreview");
    expect(html).not.toContain("WorkspacePreview");
  }
});
