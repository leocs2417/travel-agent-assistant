import { create } from "zustand";
import type { TaskSnapshot, WorkspaceSnapshot } from "@/lib/contracts";

export interface Account {
  id: string;
  username: string;
}
export interface WorkspaceResponse {
  map_sdk_allowed?: false;
  workspace: WorkspaceSnapshot | null;
  active_task: TaskSnapshot | null;
}
export const useAuthStore = create<{
  account: Account | null;
  status: "idle" | "checking" | "authenticated" | "anonymous" | "error";
  expired: boolean;
  version: number;
  initialized: boolean;
  error: string;
}>(() => ({
  account: null,
  status: "idle",
  expired: false,
  version: 0,
  initialized: false,
  error: "",
}));

export const useWorkspaceStore = create<{
  snapshot: WorkspaceSnapshot | null;
  status: "idle" | "loading" | "ready" | "error";
  error: string;
  mapAllowed: boolean;
}>(() => ({ snapshot: null, status: "idle", error: "", mapAllowed: false }));

export interface PendingChat {
  taskId: string;
  workspaceId: string;
  revision: number;
  message: string;
  afterId: string | undefined;
}

export const useTaskStore = create<{
  task: TaskSnapshot | null;
  pendingChat: PendingChat | null;
  connection: "idle" | "connecting" | "open" | "reconnecting";
}>(() => ({ task: null, pendingChat: null, connection: "idle" }));

export function terminal(task: TaskSnapshot) {
  return task.status !== "PENDING" && task.status !== "RUNNING";
}
