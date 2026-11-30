export const interests = [
  "自然风光",
  "历史文化",
  "特色美食",
  "城市漫步",
  "休闲放松",
  "购物",
] as const;
export const transportLabels = {
  transit: "公共交通",
  driving: "自驾",
  any: "不限",
};
export const paceLabels = { relaxed: "轻松", moderate: "适中", packed: "紧凑" };

export interface Requirements {
  city: string;
  departure: string;
  days: number;
  travelers: number;
  budget_cny: string | null;
  transport: keyof typeof transportLabels;
  pace: keyof typeof paceLabels;
  interests: (typeof interests)[number][];
  notes: string;
}
export type PlanIntent = Requirements & { confirm_replace?: true };

export interface Poi {
  id: string;
  name: string;
  address: string;
  city: string;
  category: string | null;
  coordinate: { longitude: number; latitude: number };
  /** Structured admin-code evidence; null when the upstream detail omits it. */
  adcode: string | null;
  opening_hours: string | null;
  ticket_price: null;
  source: "amap_mcp";
}
export interface Item {
  kind: "visit" | "meal" | "rest";
  start: string;
  end: string;
  poi: Poi | null;
}
export interface Segment {
  start: string;
  end: string;
  route: {
    origin_id: string;
    destination_id: string;
    mode: "walking" | "driving" | "transit";
    duration_seconds: number;
    distance_meters: number | null;
    queried_at: string;
    source: "amap_mcp";
    estimated: true;
  };
}
export interface Day {
  date: string;
  theme: string;
  items: Item[];
  transport: Segment[];
  weather: {
    date: string;
    day_weather: string | null;
    night_weather: string | null;
    day_temperature_c: number | null;
    night_temperature_c: number | null;
  } | null;
}
export interface Budget {
  currency: "CNY";
  estimated: true;
  ticket_total_cny: string | null;
  meals_total_cny: string | null;
  lodging_total_cny: string | null;
  city_transport_total_cny: string | null;
  lodging_nights: number;
  rooms: number;
  known_subtotal_cny: string;
  known_subtotal_per_person_cny: string;
  total_cny: string | null;
  unknown_categories: string[];
}
export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  kind: "QUERY" | "CLARIFY" | "UNSUPPORTED" | "MODIFY" | "UNDO";
  content: string;
  revision: number;
  created_at: string;
}
export interface WorkspaceWarning {
  code: string;
  severity: "warning";
  date: string | null;
  suggestion: string;
}

export interface WorkspaceSnapshot {
  id: string;
  revision: number;
  requirements: Requirements;
  conversation?: ChatMessage[];
  can_undo?: boolean;
  warnings?: WorkspaceWarning[];
  constraints?: {
    required_places: string[];
    avoided_places: string[];
    hard_needs: string[];
    extra_interests: string[];
    hard_budget_cny: string | null;
    day_paces: Record<string, keyof typeof paceLabels>;
  };
  itinerary: {
    requirements: Requirements;
    days: Day[];
    budget: Budget;
    accommodation: {
      area: string;
      reason: string;
      nearby_poi_id: string;
    } | null;
    food: { dish: string; reason: string }[];
    notices: string[];
  };
}
export interface TaskSnapshot {
  task_id: string;
  task_type: "generate" | "chat";
  workspace_id: string | null;
  status: "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED" | "CANCELLED";
  stage: string;
  message: string;
  sequence: number;
  tool_calls_used: number;
  model_calls_used: number;
  started_at: string | null;
  finished_at: string | null;
  error: {
    code: string;
    message: string;
    request_id: string;
    retryable: boolean;
  } | null;
}
export interface TaskEvent extends TaskSnapshot {
  event:
    | "task_snapshot"
    | "task_started"
    | "stage_changed"
    | "task_warning"
    | "task_succeeded"
    | "task_failed"
    | "task_cancelled";
  timestamp: string;
}
