"use client";

import { useEffect } from "react";
import { api, ApiError, taskEventsUrl, taskPath } from "@/lib/api";
import type { TaskEvent, TaskSnapshot } from "@/lib/contracts";
import { terminal, useTaskStore } from "./stores";

const eventNames = [
  "task_snapshot",
  "task_started",
  "stage_changed",
  "task_warning",
  "task_succeeded",
  "task_failed",
  "task_cancelled",
] satisfies TaskEvent["event"][];

export function useTaskStream(
  id: string | null,
  refresh: () => Promise<void>,
  onError: (error: unknown) => void,
) {
  useEffect(() => {
    if (!id) return;
    const source = new EventSource(taskEventsUrl(id));
    const lifetime = new AbortController();
    let probed = false;
    const ownsTask = () =>
      !lifetime.signal.aborted && useTaskStore.getState().task?.task_id === id;
    useTaskStore.setState({ connection: "connecting" });

    function apply(snapshot: TaskSnapshot) {
      if (!ownsTask() || snapshot.task_id !== id) return;
      const current = useTaskStore.getState().task;
      if (
        current &&
        (terminal(current) || snapshot.sequence <= current.sequence)
      )
        return;
      useTaskStore.setState({ task: snapshot });
      if (terminal(snapshot)) {
        source.close();
        useTaskStore.setState({ connection: "idle" });
        if (snapshot.status === "SUCCEEDED" || snapshot.task_type === "chat")
          void refresh().catch(onError);
      }
    }
    function receive(event: MessageEvent<string>) {
      try {
        const snapshot = JSON.parse(event.data) as TaskEvent;
        if (
          snapshot.event === event.type &&
          String(snapshot.sequence) === event.lastEventId
        )
          apply(snapshot);
      } catch {
        // A subsequent snapshot or reconciliation can recover an invalid event.
      }
    }
    source.onopen = () => {
      if (!ownsTask()) return;
      probed = false;
      useTaskStore.setState({ connection: "open" });
    };
    source.onerror = () => {
      const current = useTaskStore.getState().task;
      if (!ownsTask() || !current || terminal(current)) return;
      useTaskStore.setState({ connection: "reconnecting" });
      if (probed) return;
      probed = true;
      void api<TaskSnapshot>(taskPath(id), { signal: lifetime.signal })
        .then(apply)
        .catch((error: unknown) => {
          if (!ownsTask()) return;
          if (error instanceof ApiError && error.status === 404) {
            source.close();
            useTaskStore.setState({ task: null, connection: "idle" });
            void refresh().catch(onError);
          } else if (error instanceof ApiError && error.status === 401) {
            source.close();
            onError(error);
          } else {
            probed = false;
          }
        });
    };
    for (const name of eventNames) source.addEventListener(name, receive);
    return () => {
      lifetime.abort();
      source.close();
    };
  }, [id, refresh, onError]);
}
