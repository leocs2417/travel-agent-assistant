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
  const active = task.status === "RUNNING" || task.status === "PENDING";
  const title =
    task.status === "PENDING"
      ? "等待启动"
      : task.status === "RUNNING"
        ? (stages[task.stage] ?? "正在生成")
        : task.status === "FAILED"
          ? "生成失败"
          : task.status === "CANCELLED"
            ? "已取消"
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
          取消生成
        </Button>
      )}
      {task.status === "FAILED" && (
        <Link href={planHref} className="text-link">
          重新规划
        </Link>
      )}
    </section>
  );
}
