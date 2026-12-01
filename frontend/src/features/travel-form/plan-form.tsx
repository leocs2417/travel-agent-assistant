"use client";

import { useRef, useState, type ReactNode } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button, Input, TextArea } from "@douyinfe/semi-ui-19";
import { IconMinus, IconPlus } from "@douyinfe/semi-icons";
import { CalendarDays, Car, Footprints, TrainFront } from "lucide-react";
import { useController, useForm, useWatch } from "react-hook-form";
import { AppHeader } from "@/components/app-header";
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
import { DestinationSelect } from "./destination-select";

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
      <label id={name + "-label"} htmlFor={name}>
        {label}
      </label>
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
  sessionPending,
  onRetrySession,
  onIntent,
  busy,
  blocked,
  error,
  account,
  onLogout,
}: {
  preview?: boolean;
  hasWorkspace?: boolean;
  sessionPending?: boolean;
  onRetrySession?: () => void;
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
  const { field: cityField } = useController({ control, name: "city" });
  const { field: departureField } = useController({
    control,
    name: "departure",
  });
  const { field: budgetField } = useController({ control, name: "budget_cny" });
  const { field: notesField } = useController({ control, name: "notes" });
  const notes = useWatch({ control, name: "notes" });
  const [pending, setPending] = useState<Requirements | null>(null);
  const summary = useRef<HTMLDivElement>(null);
  /*
   * Semi Button 是 class 组件，其 React ref 指向组件实例而非 button 元素，
   * 实例无 focus 方法。用原生 span 包裹后查询内部 button 以恢复焦点行为。
   */
  const submitButton = useRef<HTMLSpanElement>(null);
  const invalid = Object.keys(errors).length > 0;

  function submit(values: Requirements) {
    if (!onIntent || busy || blocked || sessionPending) return;
    if (hasWorkspace) setPending(values);
    else onIntent(buildPlanIntent(values, false));
  }

  function focusSummary() {
    requestAnimationFrame(() => summary.current?.focus());
  }

  function focusSubmit() {
    requestAnimationFrame(() => {
      submitButton.current?.querySelector("button")?.focus();
    });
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
                <DestinationSelect
                  value={cityField.value}
                  error={errors.city?.message}
                  onBlur={cityField.onBlur}
                  onChange={(city) =>
                    setValue("city", city, {
                      shouldDirty: true,
                      shouldTouch: true,
                      shouldValidate: true,
                    })
                  }
                />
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
                  {...departureField}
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
                          theme="borderless"
                          aria-label={
                            (delta < 0 ? "减少" : "增加") +
                            (name === "days" ? "旅行天数" : "出行人数")
                          }
                          icon={
                            delta < 0 ? (
                              <IconMinus size="small" />
                            ) : (
                              <IconPlus size="small" />
                            )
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
                        />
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
                <Input
                  inputMode="decimal"
                  placeholder="输入预算金额"
                  prefix="¥"
                  {...fieldAttrs("budget_cny", true)}
                  {...budgetField}
                />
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
              <TextArea
                rows={3}
                placeholder="例如：避开长距离步行，想多留一点时间参观博物馆"
                {...fieldAttrs("notes")}
                {...notesField}
              />
              <p className="hint text-right">
                {Array.from(notes ?? "").length} / 1000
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
            {onRetrySession && (
              <Button theme="light" onClick={onRetrySession}>
                重试
              </Button>
            )}
            <span ref={submitButton} className="plan-submit-slot">
              <Button
                htmlType="submit"
                theme="solid"
                disabled={!onIntent || busy || blocked || sessionPending}
                loading={busy}
              >
                {busy ? "正在提交…" : "生成行程"}
              </Button>
            </span>
          </footer>
        </form>
        <ConfirmDialog
          open={pending !== null}
          onOpenChange={(open) => {
            if (!open) {
              setPending(null);
              focusSubmit();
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
