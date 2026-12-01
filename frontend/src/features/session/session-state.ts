import { api, ApiError } from "@/lib/api";
import {
  useAuthStore,
  useTaskStore,
  useWorkspaceStore,
  type Account,
  type WorkspaceResponse,
} from "./stores";

let session = new AbortController();
let checking: Promise<void> | undefined;
let workspaceRead: Promise<void> | undefined;

export function sessionSignal() {
  return session.signal;
}

function initializationSignal(signal: AbortSignal) {
  return useAuthStore.getState().initialized
    ? signal
    : AbortSignal.any([signal, AbortSignal.timeout(15_000)]);
}

export function message(cause: unknown) {
  if (cause instanceof DOMException && cause.name === "TimeoutError")
    return "连接超时，请重试。";
  return cause instanceof ApiError ? cause.message : "请求未能完成，请重试。";
}

export function invalidateWorkspaceRead() {
  workspaceRead = undefined;
}

function resetSessionData() {
  session.abort();
  session = new AbortController();
  checking = undefined;
  invalidateWorkspaceRead();
  useWorkspaceStore.setState({
    snapshot: null,
    status: "idle",
    error: "",
    mapAllowed: false,
  });
  useTaskStore.setState({ task: null, pendingChat: null, connection: "idle" });
}

export function clearSession(expired: boolean) {
  resetSessionData();
  useAuthStore.setState(({ account, version }) => ({
    account: null,
    status: "anonymous",
    expired,
    version: account ? version + 1 : version,
    error: "",
  }));
}

export function confirmAccount(account: Account) {
  const previous = useAuthStore.getState().account;
  const changed = !!previous && previous.id !== account.id;
  if (changed) resetSessionData();
  useAuthStore.setState(({ version }) => ({
    account,
    status: "authenticated",
    expired: false,
    version: changed ? version + 1 : version,
    error: "",
  }));
}

export function handleUnauthorized(cause: unknown) {
  if (!(cause instanceof ApiError) || cause.status !== 401) return false;
  const { account, expired } = useAuthStore.getState();
  clearSession(!!account || expired);
  return true;
}

export function checkSession(revalidate = false) {
  if (checking) return checking;
  const { status, account } = useAuthStore.getState();
  if (!revalidate && status !== "idle") return;
  if (!account) useAuthStore.setState({ status: "checking", error: "" });
  const signal = session.signal;
  const request = api<Account>("/auth/me", {
    signal: initializationSignal(signal),
  })
    .then((account) => {
      if (!signal.aborted) confirmAccount(account);
    })
    .catch((cause: unknown) => {
      if (signal.aborted || handleUnauthorized(cause)) return;
      if (!account)
        useAuthStore.setState({ status: "error", error: message(cause) });
    })
    .finally(() => {
      if (checking === request) checking = undefined;
    });
  checking = request;
  return request;
}

export function readWorkspace(fresh = false) {
  if (!useAuthStore.getState().account) return Promise.resolve();
  if (workspaceRead && !fresh) return workspaceRead;
  const signal = session.signal;
  const taskAtStart = useTaskStore.getState().task?.task_id;
  useWorkspaceStore.setState(({ snapshot, status }) => ({
    status: snapshot && status === "ready" ? status : "loading",
    error: "",
  }));
  const request = api<WorkspaceResponse>("/workspace", {
    signal: initializationSignal(signal),
  })
    .then((data) => {
      if (signal.aborted || workspaceRead !== request) return;

      const { task: previous, pendingChat: pending } = useTaskStore.getState();
      const active = data.active_task;
      const taskChanged = previous?.task_id !== taskAtStart;
      if (
        pending &&
        !taskChanged &&
        (pending.workspaceId !== data.workspace?.id ||
          pending.revision !== data.workspace.revision ||
          (previous?.task_id === pending.taskId &&
            previous.status === "SUCCEEDED") ||
          (active && active.task_id !== pending.taskId))
      ) {
        useTaskStore.setState({ pendingChat: null });
      }
      if (
        active &&
        (!previous ||
          (previous.task_id === active.task_id
            ? previous.sequence < active.sequence
            : !taskChanged))
      ) {
        useTaskStore.setState({ task: active });
      }
      useWorkspaceStore.setState({
        snapshot: data.workspace,
        status: "ready",
        mapAllowed: data.map_sdk_allowed !== false,
      });
    })
    .catch((cause: unknown) => {
      if (signal.aborted || workspaceRead !== request) return;
      if (!handleUnauthorized(cause)) {
        useWorkspaceStore.setState(({ status }) => ({
          status: status === "ready" ? status : "error",
          error: message(cause),
        }));
      }
      throw cause;
    })
    .finally(() => {
      if (workspaceRead === request) workspaceRead = undefined;
    });
  workspaceRead = request;
  return request;
}

export function retryWorkspace() {
  void readWorkspace().catch(() => {
    // The shared store already records the failure or clears an expired session.
  });
}
