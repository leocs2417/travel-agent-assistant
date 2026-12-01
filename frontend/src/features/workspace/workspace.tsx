"use client";
import Link from "next/link";
import { useEffect, useRef, useState, type ComponentType } from "react";
import {
  CalendarDays,
  ChevronDown,
  Clock3,
  LoaderCircle,
  MapPin,
  MessageCircle,
  Plus,
  Utensils,
  Wallet,
} from "lucide-react";
import { AppHeader } from "@/components/app-header";
import { Button, Popconfirm, Skeleton } from "@douyinfe/semi-ui-19";
import type {
  Day,
  Poi,
  TaskSnapshot,
  WorkspaceSnapshot,
} from "@/lib/contracts";
import { paceLabels, transportLabels } from "@/lib/contracts";
import { clock, cny, dayLabel } from "@/lib/presentation";
import { ChatDrawer, UndoButton, type ChatActions } from "./chat-drawer";
import { TaskProgress } from "./task-progress";

export interface MapProps {
  day: Day;
  selected: string | null;
  onSelect: (id: string) => void;
}
function WorkspaceLoading() {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const delay = window.setTimeout(() => setVisible(true), 250);
    return () => window.clearTimeout(delay);
  }, []);

  return (
    <section className="min-h-56 pt-4" aria-busy="true" aria-label="行程内容">
      {visible && (
        <>
          <span className="sr-only" role="status">
            正在加载行程
          </span>
          <div aria-hidden="true">
            <Skeleton
              placeholder={
                <>
                  <Skeleton.Title style={{ width: "min(16rem, 60%)" }} />
                  <Skeleton.Paragraph rows={3} />
                </>
              }
            />
          </div>
        </>
      )}
    </section>
  );
}

export function Workspace({
  data,
  MapView,
  task,
  reconnecting,
  contentPending,
  onRetryContent,
  onCancel,
  account,
  onLogout,
  error,
  busy,
  onClear,
  chatActions,
  preview = false,
}: {
  data: WorkspaceSnapshot | null;
  MapView?: ComponentType<MapProps>;
  task?: TaskSnapshot;
  reconnecting?: boolean;
  contentPending?: boolean;
  onRetryContent?: () => void;
  onCancel?: () => void;
  account?: string;
  onLogout?: () => void;
  error?: string;
  busy?: boolean;
  onClear?: () => void;
  chatActions?: ChatActions;
  preview?: boolean;
}) {
  const [openFor, setOpenFor] = useState<string | null>(null);
  /*
   * Semi Button 是 class 组件，ref 指向实例而非 button 元素，无 focus 方法；
   * 用原生 span 包裹后查询内部 button，供对话抽屉关闭后恢复焦点。
   */
  const opener = useRef<HTMLSpanElement>(null);
  const chatOpen = !!data && openFor === data.id;
  const active = task?.status === "PENDING" || task?.status === "RUNNING";
  const generating = active && task?.task_type === "generate";
  const workspaceBlocked = active || busy || chatActions?.needsRefresh;
  const [index, setIndex] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [view, setView] = useState<"list" | "map">("list");
  const path = "/plan" + (preview ? "?preview=1" : "");
  const itinerary = data?.itinerary;
  const activeIndex = index < (itinerary?.days.length ?? 0) ? index : 0;
  const day = itinerary?.days[activeIndex];
  const req = data?.requirements;
  const budget = itinerary?.budget;
  const retainedPoi = day?.items.find((item) => item.poi?.id === selected)?.poi;
  const visits =
    day?.items.flatMap((item) =>
      item.kind === "visit" && item.poi ? [item.poi] : [],
    ) ?? [];
  const activePoi =
    retainedPoi?.id ?? (selected ? (visits[0]?.id ?? null) : null);

  const selectedPoi = visits.find((poi) => poi.id === activePoi);

  function choose(id: string, scroll = false) {
    setSelected(id);
    if (scroll && view === "list")
      document
        .getElementById("poi-" + id)
        ?.scrollIntoView({ block: "nearest" });
  }
  function visitNumber(poi: Poi) {
    return visits.findIndex((item) => item.id === poi.id) + 1;
  }
  return (
    <>
      <AppHeader preview={preview} account={account} onLogout={onLogout} />
      <main id="main" className="shell workspace">
        {preview && <p className="preview-caption">合成预览 · 示例行程</p>}
        {error && (
          <div className="notice danger" role="alert">
            <p>{error}</p>
            {onRetryContent && (
              <Button theme="borderless" onClick={onRetryContent}>
                重试
              </Button>
            )}
          </div>
        )}
        {!chatOpen && chatActions?.error && (
          <p className="notice danger" role="alert">
            {chatActions.error}
          </p>
        )}
        {!chatOpen && data?.conversation?.at(-1)?.kind === "UNDO" && (
          <p className="notice" role="status">
            {data.conversation.at(-1)?.content}
          </p>
        )}
        {req && itinerary && (
          <header className="workspace-heading">
            <div>
              <h1>{req.city}行程</h1>
              <p>
                <CalendarDays size={16} aria-hidden />
                <span>
                  {dayLabel(req.departure)} 至{" "}
                  {dayLabel(itinerary.days.at(-1)?.date ?? req.departure)} ·{" "}
                  {req.days} 天 · {req.travelers} 人 ·{" "}
                  {transportLabels[req.transport]} · {paceLabels[req.pace]}
                </span>
              </p>
            </div>
            <div className="workspace-actions">
              {data && chatActions && (
                <>
                  <span ref={opener}>
                    <Button
                      theme="light"
                      aria-haspopup="dialog"
                      aria-expanded={chatOpen}
                      onClick={() => setOpenFor(data.id)}
                    >
                      <MessageCircle size={17} aria-hidden /> AI 行程助手
                    </Button>
                  </span>
                  <UndoButton data={data} actions={chatActions} />
                </>
              )}
              {workspaceBlocked ? (
                <Button
                  theme="light"
                  disabled
                  icon={<Plus size={18} aria-hidden />}
                >
                  新建行程
                </Button>
              ) : (
                <Link
                  className={
                    chatActions ? "button button-outline" : "button primary"
                  }
                  href={path}
                >
                  <Plus size={18} /> 新建行程
                </Link>
              )}
              {onClear && (
                <Popconfirm
                  title="清除当前行程？"
                  content="清除后需重新填写需求并生成行程。"
                  okText="清除"
                  cancelText="保留"
                  onConfirm={onClear}
                >
                  <Button
                    theme="borderless"
                    type="danger"
                    disabled={workspaceBlocked}
                  >
                    清除行程
                  </Button>
                </Popconfirm>
              )}
            </div>
          </header>
        )}
        {budget && (
          <section className="budget-column">
            <details className="budget">
              <summary>
                <Wallet size={19} />
                <span>
                  <strong>估算小计</strong>
                  <small>
                    {budget.total_cny === null ? "部分费用未知" : "人民币"}
                  </small>
                </span>
                <strong>{cny(budget.known_subtotal_cny)}</strong>
                <ChevronDown size={17} />
              </summary>
              <dl>
                {(
                  [
                    ["门票", budget.ticket_total_cny],
                    ["餐饮", budget.meals_total_cny],
                    ["住宿", budget.lodging_total_cny],
                    ["市内交通", budget.city_transport_total_cny],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value === null ? "未知／未计入" : cny(value)}</dd>
                  </div>
                ))}
              </dl>
              {req?.budget_cny && (
                <p className="hint">预算目标 {cny(req.budget_cny)}</p>
              )}
              {data?.warnings?.some(
                (warning) => warning.code === "BUDGET_EXCEEDED",
              ) && <p className="notice">已知项目的估算小计已超出预算目标。</p>}
              <p className="hint">
                人均已计小计 {cny(budget.known_subtotal_per_person_cny)} ·{" "}
                {budget.lodging_nights} 晚／{budget.rooms} 间。不含城际往返。
              </p>
              {budget.total_cny === null && (
                <p className="notice">总额未知，估算小计仅包含已计入项目。</p>
              )}
            </details>
          </section>
        )}
        {data?.warnings?.some(
          (warning) => warning.code === "OPENING_UNVERIFIED",
        ) && (
          <p className="notice">部分景点的营业时间未能核实，请在出发前确认。</p>
        )}
        {data?.constraints &&
          (data.constraints.required_places.length > 0 ||
            data.constraints.avoided_places.length > 0 ||
            data.constraints.hard_needs.length > 0 ||
            data.constraints.hard_budget_cny !== null ||
            Object.keys(data.constraints.day_paces).length > 0) && (
            <details className="workspace-constraints">
              <summary>当前行程约束</summary>
              {data.constraints.required_places.length > 0 && (
                <p>必去：{data.constraints.required_places.join("、")}</p>
              )}
              {data.constraints.avoided_places.length > 0 && (
                <p>避开：{data.constraints.avoided_places.join("、")}</p>
              )}
              {data.constraints.hard_needs.map((need) => (
                <p key={need}>{need}</p>
              ))}
              {data.constraints.hard_budget_cny !== null && (
                <p>预算上限：{cny(data.constraints.hard_budget_cny)}</p>
              )}
              {Object.entries(data.constraints.day_paces).map(
                ([date, pace]) => (
                  <p key={date}>
                    {dayLabel(date)}：{paceLabels[pace]}
                  </p>
                ),
              )}
            </details>
          )}
        {task &&
          (task.task_type === "generate" ||
            (!chatOpen && task.status !== "SUCCEEDED")) && (
            <TaskProgress
              task={task}
              busy={busy}
              reconnecting={reconnecting}
              onCancel={onCancel ?? (() => undefined)}
              planHref={path}
            />
          )}
        {(!day || !itinerary || !budget) && generating ? (
          <section className="empty" aria-labelledby="generating-itinerary">
            <LoaderCircle
              size={28}
              className="motion-safe:animate-spin"
              aria-hidden
            />
            <h1 id="generating-itinerary">正在生成行程</h1>
            <p className="hint">行程生成后会自动显示在这里。当前进度见上方。</p>
          </section>
        ) : !day || !itinerary || !budget ? (
          onRetryContent ? null : contentPending ? (
            <WorkspaceLoading />
          ) : (
            <section className="empty">
              <MapPin size={28} />
              <h1>暂无行程</h1>
              {workspaceBlocked ? (
                <Button theme="light" disabled>
                  规划一次旅行
                </Button>
              ) : (
                <Link className="button primary" href={path}>
                  规划一次旅行
                </Link>
              )}
            </section>
          )
        ) : (
          <>
            <nav className="day-nav" aria-label="行程日期">
              {itinerary.days.map((entry, i) => (
                <button
                  type="button"
                  key={entry.date}
                  aria-pressed={i === activeIndex}
                  onClick={() => {
                    setIndex(i);
                    setSelected(null);
                  }}
                >
                  <strong>第 {i + 1} 天</strong>
                  <span>{dayLabel(entry.date)}</span>
                </button>
              ))}
            </nav>
            <div className="view-switch" aria-label="工作台视图">
              <button
                aria-pressed={view === "list"}
                onClick={() => setView("list")}
              >
                行程
              </button>
              <button
                aria-pressed={view === "map"}
                onClick={() => setView("map")}
              >
                地图
              </button>
            </div>
            <div className="workspace-grid" data-view={view}>
              <section className="timeline-column">
                <h2>{day.theme}</h2>
                <ol className="timeline">
                  {[
                    ...day.items.map((item) => ({ start: item.start, item })),
                    ...day.transport.map((leg) => ({ start: leg.start, leg })),
                  ]
                    .sort((a, b) => a.start.localeCompare(b.start))
                    .map((entry) => {
                      if ("leg" in entry)
                        return (
                          <li className="timeline-leg" key={entry.start}>
                            <time>{clock(entry.start)}</time>
                            <div className="timeline-support">
                              {
                                {
                                  walking: "步行",
                                  transit: "公共交通",
                                  driving: "自驾",
                                }[entry.leg.route.mode]
                              }{" "}
                              · 预计{" "}
                              {Math.ceil(entry.leg.route.duration_seconds / 60)}{" "}
                              分钟
                            </div>
                          </li>
                        );
                      const { item } = entry;
                      const poi = item.poi;
                      return (
                        <li
                          key={entry.start}
                          className="timeline-item"
                          id={poi ? "poi-" + poi.id : undefined}
                        >
                          <time>{clock(item.start)}</time>
                          {poi ? (
                            <button
                              className="visit"
                              aria-pressed={activePoi === poi.id}
                              onClick={() => choose(poi.id)}
                            >
                              <span className="pin-number">
                                {visitNumber(poi)}
                              </span>
                              <span>
                                <strong>{poi.name}</strong>
                                <small>{poi.address}</small>
                                <small>
                                  <Clock3 size={13} />
                                  {Math.round(
                                    (Date.parse(item.end) -
                                      Date.parse(item.start)) /
                                      60000,
                                  )}{" "}
                                  分钟
                                </small>
                              </span>
                            </button>
                          ) : (
                            <div className="activity">
                              <Utensils size={16} />
                              {item.kind === "meal" ? "用餐" : "休息"} ·{" "}
                              {clock(item.end)} 结束
                            </div>
                          )}
                          {poi && activePoi === poi.id && (
                            <p className="poi-detail">
                              {selectedPoi?.opening_hours ?? "开放时间未知"} ·
                              门票费用未知{" "}
                              <button
                                className="text-link mobile-map-link"
                                onClick={() => setView("map")}
                              >
                                在地图查看
                              </button>
                            </p>
                          )}
                        </li>
                      );
                    })}
                </ol>
              </section>
              <section className="map-column" aria-label="地图">
                <div className="map-heading">
                  <h2>行程地图</h2>
                  <span>游览顺序示意</span>
                </div>
                {MapView ? (
                  <MapView
                    day={day}
                    selected={activePoi}
                    onSelect={(id) => choose(id, true)}
                  />
                ) : (
                  <p className="map-placeholder">
                    地图暂不可用，可继续查看文本行程。
                  </p>
                )}
                {selectedPoi && (
                  <p className="map-selection">
                    <MapPin size={16} />
                    {selectedPoi.name} · {selectedPoi.address}
                  </p>
                )}
              </section>
              <section className="suggestions">
                <h2>旅行建议</h2>
                <dl>
                  <div>
                    <dt>住宿区域</dt>
                    <dd>
                      {itinerary.accommodation
                        ? itinerary.accommodation.area +
                          " · " +
                          itinerary.accommodation.reason
                        : "暂无可靠住宿区域建议"}
                    </dd>
                  </div>
                  <div>
                    <dt>特色美食</dt>
                    <dd>
                      {itinerary.food
                        .map((food) => food.dish + " · " + food.reason)
                        .join("；") || "暂无美食建议"}
                    </dd>
                  </div>
                  <div>
                    <dt>当天预报</dt>
                    <dd>
                      {day.weather
                        ? [
                            day.weather.day_weather,
                            day.weather.day_temperature_c === null
                              ? null
                              : day.weather.day_temperature_c + "°C",
                          ]
                            .filter(Boolean)
                            .join(" ") || "当天预报信息不完整"
                        : "当天预报不可用"}
                    </dd>
                  </div>
                  <div>
                    <dt>注意事项</dt>
                    <dd>{itinerary.notices.join(" ") || "暂无额外提示"}</dd>
                  </div>
                </dl>
              </section>
            </div>
          </>
        )}
        {data && chatActions && (
          <ChatDrawer
            key={data.id}
            data={data}
            actions={chatActions}
            open={chatOpen}
            task={task}
            reconnecting={reconnecting}
            planHref={path}
            onCancel={onCancel ?? (() => undefined)}
            onClose={() => {
              setOpenFor(null);
              requestAnimationFrame(() =>
                opener.current?.querySelector("button")?.focus(),
              );
            }}
          />
        )}
      </main>
    </>
  );
}
