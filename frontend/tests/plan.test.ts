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
