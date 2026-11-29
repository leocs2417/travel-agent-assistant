import Link from "next/link";
import { Button } from "@/components/ui/button";
import type { TaskSnapshot } from "@/lib/contracts";

const stages: Record<string, string> = {
  normalize_requirements: "核对旅行需求",
  retrieve_pois: "检索并核对景点",
  draft_itinerary: "编排行程草案",
  enrich_itinerary: "补充路线与天气",
  finalize_itinerary: "计算时间和预算",
  validate_itinerary: "校验行程",
  repair_itinerary: "修正行程",
  classify_intent: "正在理解你的需求",
  answer_query: "正在查看当前行程",
  resolve_scope: "正在确定调整范围",
  revise_itinerary: "正在调整行程",
  enrich_changes: "正在补充景点及交通信息",
  validate_revision: "正在校验修改结果",
  repair_revision: "正在修正行程",
  finalize_revision: "正在整理修改结果",
};
export function TaskProgress({
  task,
  busy,
  reconnecting,
  onCancel,
  planHref,
}: {
  task: TaskSnapshot;
  busy?: boolean;
  reconnecting?: boolean;
  onCancel: () => void;
  planHref: string;
}) {
  const chat = task.task_type === "chat";
  const active = task.status === "RUNNING" || task.status === "PENDING";
  const title =
    task.status === "PENDING"
      ? "等待启动"
      : task.status === "RUNNING"
        ? (stages[task.stage] ?? (chat ? "正在处理请求" : "正在生成"))
        : task.status === "FAILED"
          ? chat
            ? "处理失败"
            : "生成失败"
          : task.status === "CANCELLED"
            ? "已取消"
            : chat
              ? "正在同步对话"
              : "行程已提交";
  return (
    <section className="task-bar" aria-label="任务进度">
      <div aria-live="polite">
        <strong>{title}</strong>
        {reconnecting && <p>连接中断，正在重连</p>}
        {"event" in task && task.event === "task_warning" && (
          <p>{task.message}</p>
        )}
        {task.error && <p className="field-error">{task.error.message}</p>}
      </div>
      {active && (
        <Button variant="outline" onClick={onCancel} disabled={busy}>
          {chat ? "取消任务" : "取消生成"}
        </Button>
      )}
      {task.status === "FAILED" && !chat && (
        <Link href={planHref} className="text-link">
          重新规划
        </Link>
      )}
    </section>
  );
}
