import { create } from "zustand";
import type { TaskSnapshot, WorkspaceSnapshot } from "@/lib/contracts";

export interface Account {
  id: string;
  username: string;
}
export interface WorkspaceResponse {
  workspace: WorkspaceSnapshot | null;
  active_task: TaskSnapshot | null;
}
export const useAuthStore = create<{
  account: Account | null;
  expired: boolean;
}>(() => ({ account: null, expired: false }));

export const useWorkspaceStore = create<{
  snapshot: WorkspaceSnapshot | null;
  loading: boolean;
}>(() => ({ snapshot: null, loading: true }));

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

export function clearSession(expired: boolean) {
  useAuthStore.setState({ account: null, expired });
  useWorkspaceStore.setState({ snapshot: null, loading: false });
  useTaskStore.setState({ task: null, pendingChat: null, connection: "idle" });
}

export function terminal(task: TaskSnapshot) {
  return task.status !== "PENDING" && task.status !== "RUNNING";
}
