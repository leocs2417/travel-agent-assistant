"use client";
import { Button, Modal } from "@douyinfe/semi-ui-19";

/*
 * 替换行程确认框。
 * Semi Modal 的 role 为 "dialog"（非 Radix 的 "alertdialog"），
 * E2E 断言已同步适配；Escape 关闭与遮罩点击默认开启。
 * 注意 Semi Modal 的显示 prop 是 visible（非 Radix 的 open）。
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onConfirm: () => void;
}) {
  return (
    <Modal
      visible={open}
      onCancel={() => onOpenChange(false)}
      title="替换当前行程？"
      width={440}
      centered
      footer={
        <>
          <Button theme="borderless" onClick={() => onOpenChange(false)}>
            返回修改
          </Button>
          <Button
            theme="solid"
            onClick={() => {
              onOpenChange(false);
              onConfirm();
            }}
          >
            确认生成并替换
          </Button>
        </>
      }
    >
      <p className="confirm-desc">
        新行程完成前仍可查看原行程。生成失败或取消时，原行程会保留。
      </p>
    </Modal>
  );
}
