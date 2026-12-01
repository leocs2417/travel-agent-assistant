"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { LoginForm, type Credentials } from "@/features/auth/login-form";
import { Button as SemiButton } from "@douyinfe/semi-ui-19";
import { PlanForm } from "@/features/travel-form/plan-form";
import { Workspace } from "@/features/workspace/workspace";
import { AmapView } from "@/features/workspace/amap-view";
import { api, ApiError, taskPath } from "@/lib/api";
import type {
  PlanIntent,
  TaskSnapshot,
  WorkspaceSnapshot,
} from "@/lib/contracts";
import {
  clearSession,
  terminal,
  useAuthStore,
  useTaskStore,
  useWorkspaceStore,
  type Account,
  type WorkspaceResponse,
} from "./stores";
import { useTaskStream } from "./use-task-stream";

class ChatHandled extends Error {}

export function SessionPage({
  page,
  mapEnabled = false,
}: {
  page: "login" | "plan" | "workspace";
  mapEnabled?: boolean;
}) {
  const router = useRouter();
  const account = useAuthStore((store) => store.account);
  const expired = useAuthStore((store) => store.expired);
  const { snapshot, loading, mapAllowed } = useWorkspaceStore();
  const { task, connection, pendingChat } = useTaskStore();
  const [operation, setOperation] = useState<"chat" | "undo" | null>(null);
  const [chatError, setChatError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lifetime = useRef<AbortController | null>(null);
  const lock = useRef(false);
  const workspaceReads = useRef(0);
  const message = (cause: unknown) =>
    cause instanceof ApiError ? cause.message : "请求未能完成，请重试。";

  const onError = useCallback(
    (cause: unknown) => {
      if (cause instanceof ApiError && cause.status === 401) {
        lifetime.current?.abort();
        clearSession(true);
        router.replace("/login");
      } else if (!(
        cause instanceof DOMException && cause.name === "AbortError"
      )) {
        setError(message(cause));
      }
    },
    [router],
  );

  const refresh = useCallback(async () => {
    const signal = lifetime.current?.signal;
    const read = ++workspaceReads.current;
    const data = await api<WorkspaceResponse>("/workspace", { signal });
    if (signal?.aborted || read !== workspaceReads.current) return;
    useWorkspaceStore.setState({
      snapshot: data.workspace,
      loading: false,
      mapAllowed: data.map_sdk_allowed !== false,
    });
    const { task: previous, pendingChat: pending } = useTaskStore.getState();
    if (
      pending &&
      (pending.workspaceId !== data.workspace?.id ||
        pending.revision !== data.workspace.revision ||
        (previous?.task_id === pending.taskId &&
          previous.status === "SUCCEEDED") ||
        (data.active_task && data.active_task.task_id !== pending.taskId))
    )
      useTaskStore.setState({ pendingChat: null });
    const active = data.active_task;
    if (
      active &&
      (!previous ||
        previous.task_id !== active.task_id ||
        previous.sequence < active.sequence)
    ) {
      useTaskStore.setState({ task: active });
    }
    return data;
  }, []);

  const initialize = useCallback(
    async (signal: AbortSignal) => {
      setReady(false);
      setError("");
      useWorkspaceStore.setState({ loading: true });
      try {
        const user = await api<Account>("/auth/me", { signal });
        if (signal.aborted) return;
        useAuthStore.setState({ account: user, expired: false });
        const data = await refresh();
        if (!signal.aborted && page === "login")
          router.replace(
            data?.workspace || data?.active_task ? "/workspace" : "/plan",
          );
      } catch (cause) {
        if (signal.aborted) return;
        if (cause instanceof ApiError && cause.status === 401) {
          const wasAuthenticated = !!useAuthStore.getState().account;
          clearSession(wasAuthenticated || useAuthStore.getState().expired);
          if (page !== "login") router.replace("/login");
        } else onError(cause);
      } finally {
        if (!signal.aborted) {
          useWorkspaceStore.setState({ loading: false });
          setReady(true);
        }
      }
    },
    [onError, page, refresh, router],
  );

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    void initialize(controller.signal);
    return () => controller.abort();
  }, [initialize]);

  const refreshWorkspace = useCallback(async () => {
    await refresh();
  }, [refresh]);
  useTaskStream(
    page !== "login" && account && task && !terminal(task)
      ? task.task_id
      : null,
    refreshWorkspace,
    onError,
  );

  useEffect(() => {
    if (!account) return;
    const check = () => {
      if (document.visibilityState === "visible")
        void api<Account>("/auth/me", {
          signal: lifetime.current?.signal,
        }).catch(onError);
    };
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, [account, onError]);

  async function action(run: (signal: AbortSignal) => Promise<void>) {
    const signal = lifetime.current?.signal;
    if (lock.current || !signal || signal.aborted) return false;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await run(signal);
      return !signal.aborted;
    } catch (cause) {
      if (!signal.aborted && !(cause instanceof ChatHandled)) onError(cause);
      return false;
    } finally {
      lock.current = false;
      if (!signal.aborted) setBusy(false);
    }
  }

  async function login(credentials: Credentials) {
    const signal = lifetime.current?.signal;
    const user = await api<Account>("/auth/login", {
      method: "POST",
      body: credentials,
      signal,
    });
    if (signal?.aborted) return;
    useAuthStore.setState({ account: user, expired: false });
    try {
      const data = await refresh();
      if (!signal?.aborted)
        router.replace(
          data?.workspace || data?.active_task ? "/workspace" : "/plan",
        );
    } catch (cause) {
      if (!signal?.aborted) onError(cause);
    }
  }

  function conflictActive() {
    const current = useTaskStore.getState().task;
    return current !== null && !terminal(current);
  }

  function acceptTask(
    accepted: { task_id: string; status: "PENDING" },
    type: TaskSnapshot["task_type"],
    current: WorkspaceSnapshot | null,
    pending?: string,
  ) {
    useTaskStore.setState({
      task: {
        task_id: accepted.task_id,
        task_type: type,
        workspace_id: current?.id ?? null,
        status: accepted.status,
        stage: "",
        sequence: -1,
        message: "",
        error: null,
        tool_calls_used: 0,
        model_calls_used: 0,
        started_at: null,
        finished_at: null,
      },
      pendingChat:
        pending && current
          ? {
              taskId: accepted.task_id,
              workspaceId: current.id,
              revision: current.revision,
              message: pending,
              afterId: current.conversation?.at(-1)?.id,
            }
          : null,
      connection: "idle",
    });
  }

  function submit(intent: PlanIntent) {
    if (conflictActive()) return;
    return action(async (signal) => {
      const accepted = await api<{ task_id: string; status: "PENDING" }>(
        "/agent/plan",
        { method: "POST", body: intent, signal },
      );
      if (signal.aborted) return;
      acceptTask(accepted, "generate", useWorkspaceStore.getState().snapshot);
      router.push("/workspace");
    });
  }

  async function reconcile() {
    await action(async () => {
      await refresh();
      setUncertain(false);
      setChatError("");
    });
  }

  async function chatMutation(
    kind: "chat" | "undo",
    run: (signal: AbortSignal, current: WorkspaceSnapshot) => Promise<void>,
  ) {
    const current = useWorkspaceStore.getState().snapshot;
    if (!current || conflictActive() || lock.current || uncertain) return false;
    return action(async (signal) => {
      setOperation(kind);
      setChatError("");
      try {
        await run(signal, current);
      } catch (cause) {
        if (signal.aborted) throw cause;
        if (cause instanceof ApiError && cause.status === 401) throw cause;
        const ambiguous =
          !(cause instanceof ApiError) ||
          cause.status === 0 ||
          (cause.status >= 500 && cause.code !== "SYSTEM_BUSY");
        const conflict = cause instanceof ApiError && cause.status === 409;
        if (ambiguous || conflict) {
          try {
            await refresh();
            setChatError(
              ambiguous
                ? "请求结果未确认。已刷新正式状态，请核对对话和任务后再决定是否重试。"
                : message(cause) + "，已刷新正式状态。",
            );
          } catch (refreshError) {
            if (refreshError instanceof ApiError && refreshError.status === 401)
              throw refreshError;
            setUncertain(true);
            setChatError("暂时无法确认工作区状态，请先刷新对话状态。");
          }
        } else {
          setChatError(message(cause));
        }
        throw new ChatHandled();
      } finally {
        if (!signal.aborted) setOperation(null);
      }
    });
  }

  function sendChat(text: string) {
    return chatMutation("chat", async (signal, current) => {
      const accepted = await api<{ task_id: string; status: "PENDING" }>(
        "/agent/chat",
        {
          method: "POST",
          body: { message: text, revision: current.revision },
          signal,
        },
      );
      if (!signal.aborted) acceptTask(accepted, "chat", current, text);
    });
  }

  function undoChat() {
    if (!useWorkspaceStore.getState().snapshot?.can_undo) return;
    void chatMutation("undo", async (signal, current) => {
      const restored = await api<WorkspaceSnapshot>("/workspace/undo", {
        method: "POST",
        body: { revision: current.revision },
        signal,
      });
      if (
        !signal.aborted &&
        useWorkspaceStore.getState().snapshot?.id === restored.id
      ) {
        workspaceReads.current++;
        useWorkspaceStore.setState({ snapshot: restored });
        useTaskStore.setState({
          task: null,
          pendingChat: null,
          connection: "idle",
        });
      }
    });
  }

  const logout = () =>
    action(async (signal) => {
      await api<void>("/auth/logout", { method: "POST", signal });
      if (signal.aborted) return;
      clearSession(false);
      router.replace("/login");
    });

  if (!ready || loading || (page === "login" && account && !error))
    return (
      <main id="main" className="shell empty" role="status">
        {page === "workspace" &&
        task?.task_type === "generate" &&
        !terminal(task)
          ? "正在生成行程…"
          : "正在读取会话…"}
      </main>
    );
  if (page === "login" && !account)
    return <LoginForm onLogin={login} sessionExpired={expired} />;
  if (!account || (error && page === "login"))
    return (
      <main id="main" className="shell empty">
        {error ? (
          <>
            <p role="alert">{error}</p>
            <SemiButton
              theme="light"
              onClick={() => {
                if (lifetime.current) void initialize(lifetime.current.signal);
              }}
            >
              重试
            </SemiButton>
          </>
        ) : (
          <p role="status">正在前往登录页…</p>
        )}
      </main>
    );

  if (page === "plan")
    return (
      <PlanForm
        hasWorkspace={!!snapshot}
        onIntent={(intent) => {
          void submit(intent);
        }}
        busy={busy}
        blocked={conflictActive()}
        error={error}
        account={account.username}
        onLogout={logout}
      />
    );
  return (
    <Workspace
      data={snapshot}
      task={task ?? undefined}
      reconnecting={connection === "reconnecting"}
      account={account.username}
      onLogout={logout}
      error={error}
      busy={busy}
      chatActions={{
        pending: pendingChat,
        mutating: busy,
        error:
          chatError ||
          (task?.task_type === "chat" && task.status === "SUCCEEDED"
            ? error
            : ""),
        sending: operation === "chat",
        undoing: operation === "undo",
        blocked:
          busy ||
          conflictActive() ||
          uncertain ||
          (!!pendingChat && task?.status === "SUCCEEDED"),
        needsRefresh:
          uncertain ||
          (!!pendingChat && task?.status === "SUCCEEDED" && !!error),
        send: sendChat,
        undo: undoChat,
        reconcile,
      }}
      MapView={mapEnabled && mapAllowed ? AmapView : undefined}
      onCancel={() =>
        action(async (signal) => {
          if (!task) return;
          const confirmed = await api<TaskSnapshot>(
            taskPath(task.task_id) + "/cancel",
            {
              method: "POST",
              signal,
            },
          );
          const current = useTaskStore.getState().task;
          if (
            !signal.aborted &&
            current?.task_id === confirmed.task_id &&
            confirmed.status === "CANCELLED" &&
            confirmed.sequence >= current.sequence
          ) {
            useTaskStore.setState({ task: confirmed, connection: "idle" });
            if (confirmed.task_type === "chat") await refresh();
          }
        })
      }
      onClear={() =>
        action(async (signal) => {
          await api<void>("/workspace", { method: "DELETE", signal });
          if (signal.aborted) return;
          useTaskStore.setState({
            task: null,
            pendingChat: null,
            connection: "idle",
          });
          await refresh();
        })
      }
    />
  );
}
