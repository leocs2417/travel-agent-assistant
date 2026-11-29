"use client";

import { useRef, useState, type ReactNode } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import {
  ArrowRight,
  CalendarDays,
  Car,
  Footprints,
  MapPin,
  Minus,
  Plus,
  TrainFront,
} from "lucide-react";
import { useForm, useWatch } from "react-hook-form";
import { AppHeader } from "@/components/app-header";
import { Button, Input } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  interests,
  paceLabels,
  transportLabels,
  type PlanIntent,
  type Requirements,
} from "@/lib/contracts";
import { beijingToday } from "@/lib/presentation";
import {
  buildPlanIntent,
  planDefaults,
  planSchema,
  type PlanFields,
} from "./schema";

function Field({
  name,
  label,
  children,
  error,
  hint,
}: {
  name: string;
  label: string;
  children: ReactNode;
  error?: string;
  hint?: string;
}) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      {children}
      {hint && (
        <p id={name + "-hint"} className="hint">
          {hint}
        </p>
      )}
      {error && (
        <p id={name + "-error"} className="field-error">
          {error}
        </p>
      )}
    </div>
  );
}

const transportIcons = { transit: TrainFront, driving: Car, any: Footprints };

export function PlanForm({
  preview = false,
  hasWorkspace = false,
  onIntent,
  busy,
  blocked,
  error,
  account,
  onLogout,
}: {
  preview?: boolean;
  hasWorkspace?: boolean;
  onIntent?: (intent: PlanIntent) => void | Promise<void>;
  busy?: boolean;
  blocked?: boolean;
  error?: string;
  account?: string;
  onLogout?: () => void;
}) {
  const today = beijingToday();
  const form = useForm<PlanFields, unknown, Requirements>({
    resolver: zodResolver(planSchema(today)),
    defaultValues: planDefaults(today),
    shouldFocusError: false,
  });
  const {
    register,
    handleSubmit,
    control,
    setValue,
    getValues,
    formState: { errors },
  } = form;
  const notes = useWatch({ control, name: "notes" });
  const [pending, setPending] = useState<Requirements | null>(null);
  const summary = useRef<HTMLDivElement>(null);
  const submitButton = useRef<HTMLButtonElement>(null);
  const invalid = Object.keys(errors).length > 0;

  function submit(values: Requirements) {
    if (!onIntent || busy || blocked) return;
    if (hasWorkspace) setPending(values);
    else onIntent(buildPlanIntent(values, false));
  }

  function focusSummary() {
    requestAnimationFrame(() => summary.current?.focus());
  }

  function fieldAttrs(name: keyof PlanFields, hint = false) {
    return {
      id: name,
      "aria-invalid": !!errors[name],
      "aria-describedby":
        [hint ? name + "-hint" : "", errors[name] ? name + "-error" : ""]
          .filter(Boolean)
          .join(" ") || undefined,
    };
  }

  return (
    <>
      <AppHeader preview={preview} account={account} onLogout={onLogout} />
      <main id="main" className="plan-shell">
        <header className="page-heading plan-heading">
          <span className="heading-icon">
            <CalendarDays size={23} aria-hidden />
          </span>
          <h1>规划一次旅行</h1>
          <p>填写旅行条件，安排每天的景点、交通与休息。</p>
        </header>
        <form
          noValidate
          onSubmit={handleSubmit(submit, focusSummary)}
          className="plan-form"
        >
          {invalid && (
            <div
              ref={summary}
              tabIndex={-1}
              role="alert"
              className="notice danger error-summary"
            >
              <strong>请检查以下信息</strong>
              <ul>
                {Object.entries(errors).map(
                  ([name, value]) =>
                    value?.message && (
                      <li key={name}>
                        <a href={"#" + name}>{value.message}</a>
                      </li>
                    ),
                )}
              </ul>
            </div>
          )}
          <section className="form-section" aria-labelledby="trip-basics">
            <h2 id="trip-basics">基本信息</h2>
            <div className="trip-fields trip-location">
              <Field name="city" label="目的地" error={errors.city?.message}>
                <div className="adorned-input">
                  <MapPin size={17} aria-hidden />
                  <Input
                    placeholder="输入境内单个城市"
                    {...fieldAttrs("city")}
                    {...register("city")}
                  />
                </div>
              </Field>
              <Field
                name="departure"
                label="出发日期"
                error={errors.departure?.message}
              >
                <Input
                  type="date"
                  min={today}
                  {...fieldAttrs("departure")}
                  {...register("departure")}
                />
              </Field>
            </div>
            <div className="trip-fields trip-counts">
              {(["days", "travelers"] as const).map((name) => (
                <Field
                  key={name}
                  name={name}
                  label={name === "days" ? "旅行天数" : "出行人数"}
                  error={errors[name]?.message}
                >
                  <div className="stepper">
                    {([-1, 0, 1] as const).map((delta) =>
                      delta === 0 ? (
                        <input
                          key={delta}
                          inputMode="numeric"
                          {...fieldAttrs(name)}
                          {...register(name)}
                        />
                      ) : (
                        <Button
                          key={delta}
                          variant="ghost"
                          aria-label={
                            (delta < 0 ? "减少" : "增加") +
                            (name === "days" ? "旅行天数" : "出行人数")
                          }
                          onClick={() => {
                            const next = Math.max(
                              1,
                              (Number(getValues(name)) || 1) + delta,
                            );
                            setValue(
                              name,
                              String(
                                name === "days" ? Math.min(7, next) : next,
                              ),
                              { shouldValidate: true },
                            );
                          }}
                        >
                          {delta < 0 ? <Minus size={16} /> : <Plus size={16} />}
                        </Button>
                      ),
                    )}
                  </div>
                </Field>
              ))}
              <Field
                name="budget_cny"
                label="总预算（选填）"
                hint="整团人民币预算，包含门票、餐饮、住宿和市内交通，不含城际往返。"
                error={errors.budget_cny?.message}
              >
                <div className="adorned-input">
                  <span aria-hidden>¥</span>
                  <Input
                    inputMode="decimal"
                    placeholder="输入预算金额"
                    {...fieldAttrs("budget_cny", true)}
                    {...register("budget_cny")}
                  />
                </div>
              </Field>
            </div>
          </section>
          <section className="form-section" aria-labelledby="trip-preferences">
            <h2 id="trip-preferences">旅行偏好</h2>
            <div className="preference-fields">
              <fieldset>
                <legend>交通偏好</legend>
                <div id="transport" className="segments">
                  {Object.entries(transportLabels).map(([value, label]) => {
                    const Icon =
                      transportIcons[value as keyof typeof transportIcons];
                    return (
                      <label key={value}>
                        <input
                          type="radio"
                          value={value}
                          {...register("transport")}
                        />
                        <span>
                          <Icon size={16} />
                          {label}
                        </span>
                      </label>
                    );
                  })}
                </div>
              </fieldset>
              <fieldset>
                <legend>行程节奏</legend>
                <div id="pace" className="segments">
                  {Object.entries(paceLabels).map(([value, label]) => (
                    <label key={value}>
                      <input type="radio" value={value} {...register("pace")} />
                      <span>{label}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>
            <fieldset>
              <legend>兴趣偏好（可多选）</legend>
              <div id="interests" className="chips">
                {interests.map((value) => (
                  <label key={value}>
                    <input
                      type="checkbox"
                      value={value}
                      {...register("interests")}
                    />
                    <span>{value}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <Field
              name="notes"
              label="其他旅行需求（选填）"
              error={errors.notes?.message}
            >
              <textarea
                className="input"
                rows={3}
                placeholder="例如：避开长距离步行，想多留一点时间参观博物馆"
                {...fieldAttrs("notes")}
                {...register("notes")}
              />
              <p className="hint text-right">
                {Array.from(notes).length} / 1000
              </p>
            </Field>
          </section>
          {error && (
            <p className="notice danger" role="alert">
              {error}
            </p>
          )}
          <footer className="plan-actions">
            {preview && <span className="hint">合成预览 · 不发送规划请求</span>}
            {!onIntent && <span className="hint">规划服务尚未接入。</span>}
            {blocked && (
              <span className="hint" role="status">
                请等待当前任务结束后再规划。
              </span>
            )}
            <Button
              ref={submitButton}
              type="submit"
              disabled={!onIntent || busy || blocked}
            >
              {busy ? "正在提交…" : "生成行程"} <ArrowRight size={17} />
            </Button>
          </footer>
        </form>
        <ConfirmDialog
          open={pending !== null}
          onOpenChange={(open) => {
            if (!open) {
              setPending(null);
              requestAnimationFrame(() => submitButton.current?.focus());
            }
          }}
          onConfirm={() => {
            if (pending && !blocked && !busy)
              onIntent?.(buildPlanIntent(pending, true));
          }}
        />
      </main>
    </>
  );
}
