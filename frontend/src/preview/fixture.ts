import type { Day, TaskEvent, WorkspaceSnapshot } from "@/lib/contracts";

const days: Day[] = [
  "2026-11-29",
  "2026-11-30",
  "2026-12-01",
  "2026-12-02",
  "2026-12-03",
  "2026-12-04",
  "2026-12-05",
].map((date, index) => {
  const at = (time: string) => date + "T" + time + ":00+08:00";
  const poi = (id: number, name: string, address: string) => ({
    id: String(id),
    name,
    address,
    city: "示例城",
    category: null,
    coordinate: { longitude: 120, latitude: 30 },
    adcode: null,
    opening_hours: null,
    ticket_price: null,
    source: "amap_mcp" as const,
  });
  const stops = [
    ["海岸步道", "滨海区观景路东段"],
    ["城市博物馆", "文化区展览路一号"],
    ["松林观景台", "山林区环山步道北口"],
    ["湿地步道", "河岸北门"],
    ["山间展厅", "山林区林荫大道"],
    ["湖滨绿地", "湖畔区东段"],
    [
      "滨海历史文化与城市自然景观综合展示中心观景平台",
      "示例城滨海新区海湾环线东段文化步行街公共观景平台访客入口",
    ],
  ];
  const first = poi(index * 2, stops[index][0], stops[index][1]);
  const second = poi(
    index * 2 + 1,
    [
      "港湾展馆",
      "旧街广场",
      "湖畔花园",
      "湿地展亭",
      "山谷广场",
      "水岸花园",
      "海湾书屋",
    ][index],
    "示例城 · 中央步行区",
  );
  return {
    date,
    theme: [
      "沿海散步与港湾",
      "城市记忆与街巷",
      "松林与湖畔",
      "湿地漫步",
      "山林展览",
      "湖岸漫游",
      "滨海文化与自然景观",
    ][index],
    items: [
      { kind: "visit", start: at("09:30"), end: at("11:00"), poi: first },
      { kind: "meal", start: at("11:30"), end: at("12:15"), poi: null },
      { kind: "visit", start: at("12:35"), end: at("14:05"), poi: second },
      { kind: "rest", start: at("14:05"), end: at("14:30"), poi: null },
    ],
    transport: [
      {
        start: at("12:15"),
        end: at("12:35"),
        route: {
          origin_id: first.id,
          destination_id: second.id,
          mode: "transit",
          duration_seconds: 1200,
          distance_meters: null,
          queried_at: at("09:00"),
          estimated: true,
          source: "amap_mcp",
        },
      },
    ],
    weather:
      index === 0
        ? {
            date,
            day_weather: "多云",
            night_weather: "晴",
            day_temperature_c: 16,
            night_temperature_c: 9,
          }
        : null,
  };
});
const requirements: WorkspaceSnapshot["requirements"] = {
  city: "示例城",
  departure: days[0].date,
  days: 3,
  travelers: 2,
  budget_cny: null,
  transport: "transit",
  pace: "moderate",
  interests: [],
  notes: "",
};
export const sample: WorkspaceSnapshot = {
  id: "preview-workspace",
  revision: 1,
  requirements,
  itinerary: {
    requirements,
    days: days.slice(0, 3),
    budget: {
      currency: "CNY",
      estimated: true,
      ticket_total_cny: null,
      meals_total_cny: "270",
      lodging_total_cny: "420",
      city_transport_total_cny: "96",
      lodging_nights: 2,
      rooms: 1,
      known_subtotal_cny: "786",
      known_subtotal_per_person_cny: "393",
      total_cny: null,
      unknown_categories: ["tickets"],
    },
    accommodation: {
      area: "滨海区",
      reason: "靠近第一天的游览区域。",
      nearby_poi_id: "0",
    },
    food: [{ dish: "海鲜面", reason: "示例地方风味。" }],
    notices: ["出发前确认开放时间。"],
  },
};
export function sampleForDuration(duration: 1 | 3 | 7): WorkspaceSnapshot {
  if (duration === 3) return sample;
  const requirements = { ...sample.requirements, days: duration };
  const itinerary = sample.itinerary;
  return {
    ...sample,
    requirements,
    itinerary: {
      ...itinerary,
      requirements,
      days: days.slice(0, duration),
      budget: {
        ...itinerary.budget,
        lodging_nights: duration - 1,
        lodging_total_cny: duration === 1 ? "0" : "1260",
        rooms: duration === 1 ? 0 : 1,
        known_subtotal_cny: duration === 1 ? "366" : "1626",
        known_subtotal_per_person_cny: duration === 1 ? "183" : "813",
      },
      notices:
        duration === 7
          ? [
              "出发前请核对当日开放安排。滨海步道部分路段无遮阴，建议携带饮用水并预留休息时间。若遇海风或降雨，请根据现场提示调整步行安排，并保留前往下一站的换乘时间。",
            ]
          : itinerary.notices,
    },
  };
}
const stages = [
  "normalize_requirements",
  "retrieve_pois",
  "draft_itinerary",
  "enrich_itinerary",
  "finalize_itinerary",
  "validate_itinerary",
  "repair_itinerary",
  "validate_itinerary",
  "repair_itinerary",
];
export const events: TaskEvent[] = [
  "PENDING",
  ...stages,
  "SUCCEEDED",
  "FAILED",
  "CANCELLED",
].map((stage, sequence) => {
  const status =
    stage === "PENDING" ||
    stage === "SUCCEEDED" ||
    stage === "FAILED" ||
    stage === "CANCELLED"
      ? stage
      : "RUNNING";
  const event =
    status === "PENDING"
      ? "task_snapshot"
      : status === "SUCCEEDED"
        ? "task_succeeded"
        : status === "FAILED"
          ? "task_failed"
          : status === "CANCELLED"
            ? "task_cancelled"
            : "stage_changed";
  return {
    task_id: "fixture-task",
    task_type: "generate",
    workspace_id: sample.id,
    status,
    stage,
    sequence,
    event,
    message: "示例任务",
    timestamp: "2026-11-28T08:00:00Z",
    tool_calls_used: 0,
    model_calls_used: 0,
    started_at: null,
    finished_at: null,
    error:
      status === "FAILED"
        ? {
            code: "EXAMPLE",
            message: "示例任务失败，请重新规划。",
            request_id: "fixture",
            retryable: true,
          }
        : null,
  };
});
