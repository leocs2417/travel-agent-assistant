"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AppLoading } from "@/components/app-loading";
import { LoginForm, type Credentials } from "@/features/auth/login-form";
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
  checkSession,
  clearSession,
  confirmAccount,
  handleUnauthorized,
  invalidateWorkspaceRead,
  message,
  readWorkspace,
  retryWorkspace,
  sessionSignal,
} from "./session-state";
import {
  terminal,
  useAuthStore,
  useTaskStore,
  useWorkspaceStore,
  type Account,
} from "./stores";

class ChatHandled extends Error {}

type SessionPageProps = {
  page: "login" | "plan" | "workspace";
  mapEnabled?: boolean;
};

export function SessionPage(props: SessionPageProps) {
  const version = useAuthStore((state) => state.version);
  return <SessionView key={version} {...props} />;
}

function SessionView({ page, mapEnabled = false }: SessionPageProps) {
  const router = useRouter();
  const {
    account,
    status: authStatus,
    initialized,
    expired,
    error: authError,
  } = useAuthStore();
  const {
    snapshot,
    status: workspaceStatus,
    error: workspaceError,
    mapAllowed,
  } = useWorkspaceStore();
  const { task, connection, pendingChat } = useTaskStore();
  const [operation, setOperation] = useState<"chat" | "undo" | null>(null);
  const [chatError, setChatError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lifetime = useRef<AbortController | null>(null);
  const lock = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    return () => controller.abort();
  }, []);

  function onError(cause: unknown) {
    if (!handleUnauthorized(cause)) setError(message(cause));
  }

  async function action(
    run: (signal: AbortSignal) => Promise<void>,
    survivesNavigation = false,
  ) {
    const pageSignal = lifetime.current?.signal;
    if (lock.current || !pageSignal || pageSignal.aborted) return false;
    const signal = survivesNavigation
      ? sessionSignal()
      : AbortSignal.any([pageSignal, sessionSignal()]);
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
      if (!pageSignal.aborted) setBusy(false);
    }
  }

  async function login(credentials: Credentials) {
    if (lock.current || useAuthStore.getState().status !== "anonymous") return;
    const pageSignal = lifetime.current?.signal;
    if (!pageSignal || pageSignal.aborted) return;
    const signal = sessionSignal();
    lock.current = true;
    try {
      const user = await api<Account>("/auth/login", {
        method: "POST",
        body: credentials,
        signal,
      });
      if (!signal.aborted) confirmAccount(user);
    } catch (cause) {
      if (!signal.aborted) throw cause;
    } finally {
      lock.current = false;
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
    if (
      !useAuthStore.getState().account ||
      useWorkspaceStore.getState().status !== "ready" ||
      conflictActive()
    )
      return;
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
      await readWorkspace(true);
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
            await readWorkspace(true);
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
        invalidateWorkspaceRead();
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
    }, true);

  const retryAuth =
    authStatus === "error" ? () => void checkSession(true) : undefined;
  const retryContent =
    retryAuth ?? (workspaceError ? retryWorkspace : undefined);
  const contentPending =
    !account || workspaceStatus === "idle" || workspaceStatus === "loading";

  if (page === "login")
    return (
      <LoginForm
        onLogin={login}
        sessionExpired={expired}
        sessionPending={authStatus !== "anonymous"}
        sessionError={authError || workspaceError}
        onRetrySession={retryContent}
      />
    );

  if (!initialized)
    return (
      <AppLoading error={authError || workspaceError} onRetry={retryContent} />
    );

  if (page === "plan")
    return (
      <PlanForm
        hasWorkspace={!!account && !!snapshot}
        sessionPending={!account || workspaceStatus !== "ready"}
        onRetrySession={retryContent}
        onIntent={(intent) => {
          void submit(intent);
        }}
        busy={busy}
        blocked={!!account && !!task && !terminal(task)}
        error={error || authError || workspaceError}
        account={account?.username}
        onLogout={logout}
      />
    );
  return (
    <Workspace
      data={account ? snapshot : null}
      task={account ? (task ?? undefined) : undefined}
      contentPending={contentPending}
      onRetryContent={retryContent}
      reconnecting={connection === "reconnecting"}
      account={account?.username}
      onLogout={logout}
      error={error || authError || workspaceError}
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
      MapView={account && mapEnabled && mapAllowed ? AmapView : undefined}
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
            if (confirmed.task_type === "chat") await readWorkspace(true);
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
          await readWorkspace(true);
        })
      }
    />
  );
}
