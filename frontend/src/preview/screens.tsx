"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { create } from "zustand";
import { LoginForm } from "@/features/auth/login-form";
import { PlanForm } from "@/features/travel-form/plan-form";
import { Workspace, type MapProps } from "@/features/workspace/workspace";
import type { PlanIntent } from "@/lib/contracts";
import { events, sampleForDuration } from "./fixture";

const usePreview = create<{
  intent: PlanIntent | null;
  setIntent: (intent: PlanIntent) => void;
}>((set) => ({
  intent: null,
  setIntent: (intent) => set({ intent }),
}));

export function LoginPreview() {
  const router = useRouter();
  return (
    <LoginForm
      preview
      onLogin={async ({ username, password }) => {
        await new Promise<void>((resolve) => setTimeout(resolve, 300));
        if (username !== "preview" || password !== "preview")
          throw new Error("fixture login rejected");
        router.push("/workspace?preview=1");
      }}
    />
  );
}
export function PlanPreview({ replace }: { replace: boolean }) {
  const router = useRouter();
  const setIntent = usePreview((state) => state.setIntent);
  return (
    <PlanForm
      preview
      hasWorkspace={replace}
      onIntent={(intent) => {
        setIntent(intent);
        router.push("/workspace?preview=1");
      }}
    />
  );
}

type MapStatus = "ready" | "loading" | "unavailable" | "failed";

function MockMap({
  day,
  selected,
  onSelect,
  status,
}: MapProps & { status: MapStatus }) {
  const points = day.items.flatMap((item) =>
    item.kind === "visit" && item.poi ? [item.poi] : [],
  );
  if (status !== "ready")
    return (
      <div className="map-placeholder" role="status">
        {status === "loading"
          ? "正在加载示意地图"
          : status === "failed"
            ? "地图加载失败，仍可查看文本行程。"
            : "地图暂不可用，仍可查看文本行程。"}
      </div>
    );
  return (
    <div className="fixture-map">
      <svg aria-hidden viewBox="0 0 600 360" preserveAspectRatio="none">
        <rect width="600" height="360" fill="#e8eedf" />
        <path
          fill="#cedfe2"
          d="M0 257Q90 212 151 238T316 272Q432 286 600 145V360H0Z"
        />
        <path
          fill="#d9e6cb"
          d="M0 0H215L177 70 82 115 0 62ZM363 0H600V130L477 157 355 76Z"
        />
        <g fill="none" stroke="#fffdf5" strokeWidth="9">
          <path d="M-20 150Q145 95 215 146T398 202Q505 219 620 100M65 -20L205 229M270 -20L328 275M465 -20L438 230M-10 199Q104 169 207 210T347 237" />
        </g>
        {points.length > 1 && (
          <path
            d="M180 160Q270 115 390 216"
            fill="none"
            stroke="#315c48"
            strokeWidth="3"
            strokeDasharray="8 7"
          />
        )}
      </svg>
      <span className="map-badge">合成地图 · 非真实底图</span>
      {points.map((poi, i) => (
        <button
          className="map-pin"
          key={poi.id}
          style={{
            left: i === 0 ? "30%" : "65%",
            top: i === 0 ? "44.4%" : "60%",
          }}
          aria-label={`标记 ${i + 1}：${poi.name}`}
          aria-pressed={selected === poi.id}
          onClick={() => onSelect(poi.id)}
        >
          {i + 1}
        </button>
      ))}
      <span className="map-north" aria-hidden>
        北
      </span>
    </div>
  );
}
export function WorkspacePreview() {
  const [eventIndex, setEventIndex] = useState(-1);
  const [duration, setDuration] = useState<1 | 3 | 7>(3);
  const [reconnecting, setReconnecting] = useState(false);
  const [status, setStatus] = useState<MapStatus>("ready");
  const intent = usePreview((state) => state.intent);
  return (
    <>
      <Workspace
        data={sampleForDuration(duration)}
        preview
        task={eventIndex < 0 ? undefined : events[eventIndex]}
        reconnecting={reconnecting}
        onCancel={() => setEventIndex(events.length - 1)}
        MapView={(props) => <MockMap {...props} status={status} />}
      />
      <aside className="shell preview-controls" aria-label="预览控制">
        <label>
          模拟行程天数{" "}
          <select
            value={duration}
            onChange={(e) => {
              const days = Number(e.target.value);
              if (days === 1 || days === 3 || days === 7) setDuration(days);
            }}
          >
            <option value="1">1 天</option>
            <option value="3">3 天</option>
            <option value="7">7 天</option>
          </select>
        </label>
        <label>
          模拟任务阶段{" "}
          <select
            value={eventIndex}
            onChange={(e) => setEventIndex(Number(e.target.value))}
          >
            <option value={-1}>无活动任务</option>
            {events.map((event, i) => (
              <option key={i} value={i}>
                {i} · {event.stage}
              </option>
            ))}
          </select>
        </label>
        <label>
          模拟地图状态{" "}
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as MapStatus)}
          >
            <option value="ready">就绪</option>
            <option value="loading">加载中</option>
            <option value="unavailable">不可用</option>
            <option value="failed">加载失败</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={reconnecting}
            onChange={(e) => setReconnecting(e.target.checked)}
          />{" "}
          模拟重连
        </label>
        {intent && (
          <output>
            已构造规划意图 · {intent.days} 天
            {intent.confirm_replace && " · 已确认替换"}
          </output>
        )}
      </aside>
    </>
  );
}
