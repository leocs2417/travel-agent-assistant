"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import Link from "next/link";
import { MessageCircle, Send, Undo2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { PendingChat } from "@/features/session/stores";
import type { TaskSnapshot, WorkspaceSnapshot } from "@/lib/contracts";
import { TaskProgress } from "./task-progress";

export interface ChatActions {
  pending: PendingChat | null;
  mutating: boolean;
  error: string;
  sending: boolean;
  undoing: boolean;
  blocked: boolean;
  needsRefresh: boolean;
  send: (message: string) => Promise<boolean>;
  undo: () => void;
  reconcile: () => void;
}

const examples = ["第一天有哪些景点？", "能把第一天的行程安排得轻松一些吗？"];
const warningLabels: Record<string, string> = {
  COSTS_UNKNOWN: "部分费用未知",
  WEATHER_UNKNOWN: "部分日期暂无天气预报",
  ACCOMMODATION_UNKNOWN: "暂无经核对的住宿建议",
  BUDGET_EXCEEDED: "已知估算超出预算目标",
};

export function UndoButton({
  data,
  actions,
}: {
  data: WorkspaceSnapshot;
  actions: ChatActions;
}) {
  return (
    <Button
      variant="outline"
      onClick={actions.undo}
      disabled={!data.can_undo || actions.blocked || actions.undoing}
    >
      <Undo2 size={16} aria-hidden />
      {actions.undoing ? "正在撤销…" : "撤销最近一次修改"}
    </Button>
  );
}

export function ChatDrawer({
  data,
  actions,
  task,
  reconnecting,
  onCancel,
  planHref,
  open,
  onClose,
}: {
  data: WorkspaceSnapshot;
  actions: ChatActions;
  task?: TaskSnapshot;
  reconnecting?: boolean;
  onCancel: () => void;
  planHref: string;
  open: boolean;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const history = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const follow = useRef(true);
  const [draft, setDraft] = useState("");
  const [validation, setValidation] = useState("");
  const messages = data.conversation ?? [];
  const lastMessage = messages.at(-1)?.id;
  const pending =
    actions.pending?.workspaceId === data.id ? actions.pending : null;
  const failed =
    !!pending &&
    pending.taskId === task?.task_id &&
    (task.status === "FAILED" || task.status === "CANCELLED");
  const pendingVisible = pending && lastMessage === pending.afterId;
  const showTask =
    task?.task_type === "chat" &&
    (task.status !== "SUCCEEDED" || !!pendingVisible);
  const modified = messages.at(-1)?.kind === "MODIFY";
  const warnings = [
    ...new Set(
      data.warnings?.map(
        (warning) => warningLabels[warning.code] ?? warning.suggestion,
      ),
    ),
  ];

  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) {
      element.showModal();
      closeButton.current?.focus();
      follow.current = true;
    } else if (!open && element.open) {
      element.close();
    }
  }, [open]);

  useEffect(() => {
    const viewport = window.visualViewport;
    const element = dialog.current;
    if (!open || !viewport || !element) return;
    function size() {
      if (viewport && element)
        element.style.setProperty("--chat-viewport", viewport.height + "px");
    }
    size();
    viewport.addEventListener("resize", size);
    return () => {
      viewport.removeEventListener("resize", size);
      element.style.removeProperty("--chat-viewport");
    };
  }, [open]);

  useLayoutEffect(() => {
    if (open && follow.current && history.current)
      history.current.scrollTop = history.current.scrollHeight;
  }, [open, lastMessage, pending?.taskId, task?.status]);

  function edit(value: string) {
    setDraft(value);
    setValidation("");
    input.current?.focus();
  }

  async function submit() {
    if (actions.blocked || actions.sending) return;
    const text = draft.trim();
    if (!text || [...text].length > 2000) {
      setValidation(text ? "消息最多 2000 个字符。" : "请输入消息。");
      input.current?.focus();
      return;
    }
    setValidation("");
    follow.current = true;
    if (await actions.send(text))
      setDraft((current) => (current.trim() === text ? "" : current));
  }

  return (
    <dialog
      className="chat-drawer"
      ref={dialog}
      aria-labelledby="chat-title"
      aria-describedby="chat-context"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header className="chat-header">
        <MessageCircle size={21} aria-hidden />
        <div>
          <h2 id="chat-title">AI 行程助手</h2>
          <p id="chat-context">
            {data.requirements.city} · {data.requirements.days} 天行程
          </p>
        </div>
        <Button
          ref={closeButton}
          variant="ghost"
          className="chat-close"
          aria-label="关闭行程助手"
          onClick={onClose}
        >
          <X size={20} aria-hidden />
        </Button>
      </header>
      <div
        className="chat-history"
        ref={history}
        tabIndex={0}
        aria-label="对话记录"
        onScroll={(event) => {
          const area = event.currentTarget;
          follow.current =
            area.scrollHeight - area.scrollTop - area.clientHeight < 64;
        }}
      >
        {!messages.length && !pendingVisible && (
          <div className="chat-empty">
            <h3>想了解或调整哪一段行程？</h3>
            <p>可以询问已安排的景点，也可以提出具体修改。</p>
            <div className="chat-examples">
              {examples.map((example) => (
                <Button
                  key={example}
                  variant="outline"
                  onClick={() => edit(example)}
                >
                  {example}
                </Button>
              ))}
            </div>
          </div>
        )}
        <ol
          className="chat-messages"
          aria-live="polite"
          aria-relevant="additions"
        >
          {messages.map((message) => (
            <li key={message.id} data-role={message.role}>
              <span className="chat-role">
                {message.role === "assistant"
                  ? "行程助手"
                  : message.role === "user"
                    ? "你"
                    : "工作台"}
              </span>
              <div className="chat-bubble">
                {message.role === "assistant" && message.kind === "MODIFY" && (
                  <strong className="chat-applied">行程已更新</strong>
                )}
                <p>{message.content}</p>
                {message.role === "assistant" &&
                  message.kind === "UNSUPPORTED" &&
                  (actions.blocked ? (
                    <span className="hint">任务结束后可新建行程。</span>
                  ) : (
                    <Link href={planHref} className="text-link">
                      新建行程
                    </Link>
                  ))}
              </div>
            </li>
          ))}
          {pendingVisible && (
            <li data-role="user">
              <span className="chat-role">
                {failed ? "你 · 未应用" : "你 · 待同步"}
              </span>
              <div className="chat-bubble">
                <p>{pending.message}</p>
                {failed && (
                  <Button variant="ghost" onClick={() => edit(pending.message)}>
                    重新编辑
                  </Button>
                )}
              </div>
            </li>
          )}
        </ol>
        {modified && warnings.length > 0 && (
          <ul className="chat-warnings" aria-label="行程提示">
            {warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        )}
      </div>
      <footer className="chat-footer">
        {open && showTask && task && (
          <TaskProgress
            task={task}
            busy={actions.mutating}
            reconnecting={reconnecting}
            onCancel={onCancel}
            planHref={planHref}
          />
        )}
        {actions.error && (
          <p role="alert" className="notice danger">
            {actions.error}
          </p>
        )}
        {actions.needsRefresh && (
          <Button
            variant="outline"
            disabled={actions.sending}
            onClick={actions.reconcile}
          >
            刷新对话状态
          </Button>
        )}
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <label htmlFor="chat-input">消息</label>
          <textarea
            ref={input}
            id="chat-input"
            className="input"
            rows={3}
            value={draft}
            aria-invalid={!!validation}
            aria-describedby={
              validation ? "chat-validation" : "chat-instructions"
            }
            placeholder="询问或调整你的行程"
            onChange={(event) => {
              setDraft(event.target.value);
              setValidation("");
            }}
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing &&
                event.nativeEvent.keyCode !== 229
              ) {
                event.preventDefault();
                void submit();
              }
            }}
          />
          {validation && (
            <p id="chat-validation" role="alert" className="field-error">
              {validation}
            </p>
          )}
          <p id="chat-instructions" className="hint">
            Enter 发送，Shift + Enter 换行
          </p>
          <div className="chat-buttons">
            <UndoButton data={data} actions={actions} />
            <Button type="submit" disabled={actions.blocked || actions.sending}>
              <Send size={16} aria-hidden />
              {actions.sending ? "正在发送…" : "发送"}
            </Button>
          </div>
        </form>
      </footer>
    </dialog>
  );
}
