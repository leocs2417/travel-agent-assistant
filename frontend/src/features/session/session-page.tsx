"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { LoginForm, type Credentials } from "@/features/auth/login-form";
import { PlanForm } from "@/features/travel-form/plan-form";
import { Workspace } from "@/features/workspace/workspace";
import { AmapView } from "@/features/workspace/amap-view";
import { api, ApiError, taskPath } from "@/lib/api";
import type { PlanIntent, TaskSnapshot } from "@/lib/contracts";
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
  const { snapshot, loading } = useWorkspaceStore();
  const { task, connection } = useTaskStore();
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
    useWorkspaceStore.setState({ snapshot: data.workspace, loading: false });
    const previous = useTaskStore.getState().task;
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
    page === "workspace" && account && task && !terminal(task)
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
    if (lock.current || !signal || signal.aborted) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await run(signal);
    } catch (cause) {
      if (!signal.aborted) onError(cause);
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

  function submit(intent: PlanIntent) {
    return action(async (signal) => {
      const accepted = await api<{ task_id: string; status: "PENDING" }>(
        "/agent/plan",
        { method: "POST", body: intent, signal },
      );
      if (signal.aborted) return;
      useTaskStore.setState({
        task: {
          task_id: accepted.task_id,
          task_type: "generate",
          workspace_id: snapshot?.id ?? null,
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
        connection: "idle",
      });
      router.push("/workspace");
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
        正在读取会话…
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
            <button
              className="button button-outline"
              onClick={() => {
                if (lifetime.current) void initialize(lifetime.current.signal);
              }}
            >
              重试
            </button>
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
        onIntent={submit}
        busy={busy}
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
      MapView={mapEnabled ? AmapView : undefined}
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
          }
        })
      }
      onClear={() =>
        action(async (signal) => {
          await api<void>("/workspace", { method: "DELETE", signal });
          if (signal.aborted) return;
          useTaskStore.setState({ task: null, connection: "idle" });
          await refresh();
        })
      }
    />
  );
}
