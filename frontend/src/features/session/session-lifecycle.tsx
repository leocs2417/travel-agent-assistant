"use client";

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  checkSession,
  handleUnauthorized,
  readWorkspace,
  retryWorkspace,
} from "./session-state";
import {
  terminal,
  useAuthStore,
  useTaskStore,
  useWorkspaceStore,
} from "./stores";
import { useTaskStream } from "./use-task-stream";

async function refreshAfterTask() {
  try {
    await readWorkspace(true);
  } catch {
    // The workspace read already handles expiry and records other failures.
  }
}

export function SessionLifecycle({
  previewAvailable,
}: {
  previewAvailable: boolean;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const preview = useSearchParams().getAll("preview");
  const enabled =
    (pathname === "/login" ||
      pathname === "/plan" ||
      pathname === "/workspace") &&
    !(previewAvailable && preview.length === 1 && preview[0] === "1");
  const status = useAuthStore((state) => state.status);
  const workspaceStatus = useWorkspaceStore((state) => state.status);
  const snapshot = useWorkspaceStore((state) => state.snapshot);
  const task = useTaskStore((state) => state.task);

  useEffect(() => {
    if (enabled) void checkSession();
  }, [enabled]);

  useEffect(() => {
    if (!enabled || status !== "authenticated") return;
    if (workspaceStatus === "idle") retryWorkspace();
  }, [enabled, status, workspaceStatus]);

  useEffect(() => {
    if (!enabled) return;
    if (
      !useAuthStore.getState().initialized &&
      ((status === "anonymous" && pathname === "/login") ||
        (status === "authenticated" && workspaceStatus === "ready"))
    ) {
      useAuthStore.setState({ initialized: true });
    }
    if (status === "anonymous" && pathname !== "/login") {
      router.replace("/login");
    } else if (
      status === "authenticated" &&
      pathname === "/login" &&
      workspaceStatus === "ready"
    ) {
      router.replace(
        snapshot || (task && !terminal(task)) ? "/workspace" : "/plan",
      );
    }
  }, [enabled, pathname, router, snapshot, status, task, workspaceStatus]);

  useEffect(() => {
    if (!enabled || status !== "authenticated") return;
    const check = () => {
      if (document.visibilityState === "visible") void checkSession(true);
    };
    document.addEventListener("visibilitychange", check);
    return () => document.removeEventListener("visibilitychange", check);
  }, [enabled, status]);

  useTaskStream(
    enabled && status === "authenticated" && task && !terminal(task)
      ? task.task_id
      : null,
    refreshAfterTask,
    handleUnauthorized,
  );
  return null;
}
