import { cityChoices } from "./cities";
import { z } from "zod";
import { beijingToday } from "@/lib/presentation";
import { interests, type PlanIntent, type Requirements } from "@/lib/contracts";

function validDate(value: string, today: string): boolean {
  const date = new Date(value + "T00:00:00Z");
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !Number.isNaN(date.getTime()) &&
    date.toISOString().slice(0, 10) === value &&
    value >= today
  );
}

export function planSchema(today = beijingToday()) {
  return z.object({
    city: z
      .string()
      .trim()
      .min(1, "请选择旅行目的地")
      .transform((value, ctx) => {
        const choices = cityChoices(value);
        if (choices.length === 1) return choices[0];
        ctx.addIssue({
          code: "custom",
          message: choices.length
            ? "城市名称有歧义，请明确选择：" + choices.join("、")
            : "请输入一个有效的中国大陆城市",
        });
        return z.NEVER;
      }),
    departure: z
      .string()
      .refine(
        (value) => validDate(value, today),
        "请选择北京时间今天或之后的有效日期",
      ),
    days: z
      .string()
      .regex(/^[1-7]$/, "旅行天数须为 1–7 天")
      .transform(Number),
    travelers: z
      .string()
      .regex(/^[1-9]\d*$/, "请输入正整数人数")
      .refine(
        (value) => Number.isSafeInteger(Number(value)),
        "人数超出可准确表示的范围",
      )
      .transform(Number),
    budget_cny: z
      .string()
      .trim()
      .refine((value) => {
        if (value === "") return true;
        if (!/^\d+(?:\.\d{1,2})?$/.test(value) || Number(value) <= 0)
          return false;
        const [integer, fraction = ""] = value.split(".");
        return integer.replace(/^0+/, "").length <= 8 && fraction.length <= 2;
      }, "请输入正的人民币金额，最多 8 位整数和 2 位小数")
      .transform((value) => value || null),
    transport: z.enum(["transit", "driving", "any"]),
    pace: z.enum(["relaxed", "moderate", "packed"]),
    interests: z.array(z.enum(interests)).max(6),
    notes: z
      .string()
      .refine(
        (value) => Array.from(value).length <= 1000,
        "其他需求最多 1000 个字符",
      ),
  });
}

export type PlanFields = z.input<ReturnType<typeof planSchema>>;
export function planDefaults(today = beijingToday()): PlanFields {
  return {
    city: "",
    departure: today,
    days: "3",
    travelers: "1",
    budget_cny: "",
    transport: "transit",
    pace: "moderate",
    interests: [],
    notes: "",
  };
}

export function buildPlanIntent(
  values: Requirements,
  confirmed: boolean,
): PlanIntent {
  return confirmed ? { ...values, confirm_replace: true } : values;
}
