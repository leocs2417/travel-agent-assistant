import { expect, test } from "vitest";
import {
  buildPlanIntent,
  planDefaults,
  planSchema,
} from "../src/features/travel-form/schema";
import { beijingToday } from "../src/lib/presentation";

test("matches Beijing business dates and 1–7 day bounds", () => {
  const date = beijingToday(new Date("2026-11-28T16:00:00Z"));
  expect(date).toBe("2026-11-29");
  const schema = planSchema(date);
  const valid = { ...planDefaults(date), city: "大连" };
  for (const days of ["1", "7"])
    expect(schema.safeParse({ ...valid, days }).success).toBe(true);
  for (const days of ["0", "8", "1.5"])
    expect(schema.safeParse({ ...valid, days }).success).toBe(false);
  expect(schema.safeParse({ ...valid, departure: "2026-11-28" }).success).toBe(
    false,
  );
  expect(schema.safeParse({ ...valid, departure: "2026-11-31" }).success).toBe(
    false,
  );
  for (const budget_cny of ["0", "-1", "1.001", "100000000"])
    expect(schema.safeParse({ ...valid, budget_cny }).success).toBe(false);
  const result = schema.parse({
    ...valid,
    budget_cny: "21.25",
    interests: ["自然风光", "购物"],
  });
  expect(result).toMatchObject({
    travelers: 1,
    transport: "transit",
    pace: "moderate",
    budget_cny: "21.25",
  });
  expect(buildPlanIntent(result, false)).not.toHaveProperty("confirm_replace");
  expect(buildPlanIntent(result, true).confirm_replace).toBe(true);
});

test("accepts mainland city aliases and reports ambiguity and invalid input", () => {
  const today = "2026-11-29";
  const schema = planSchema(today);
  const parse = (city: string) =>
    schema.safeParse({ ...planDefaults(today), city });
  for (const [alias, city] of [
    [" 北京市 ", "北京"],
    ["广东省广州市", "广州"],
    ["石河子", "石河子市"],
    ["阿坝州", "阿坝藏族羌族自治州"],
  ])
    expect(parse(alias)).toMatchObject({ success: true, data: { city } });
  for (const city of ["北京上海", "北京、上海", "东京", "香港", "不存在市"])
    expect(parse(city).error?.issues[0]?.message).toContain(
      "有效的中国大陆城市",
    );
  expect(parse("大理").error?.issues[0]?.message).toContain("歧义");
});
