"use client";
import * as AlertDialog from "@radix-ui/react-alert-dialog";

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
    <AlertDialog.Root open={open} onOpenChange={onOpenChange}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className="dialog-overlay" />
        <AlertDialog.Content className="dialog-content">
          <AlertDialog.Title className="section-title">
            替换当前行程？
          </AlertDialog.Title>
          <AlertDialog.Description className="muted mt-3">
            新行程完成前仍可查看原行程。生成失败或取消时，原行程会保留。
          </AlertDialog.Description>
          <div className="mt-6 flex flex-wrap justify-end gap-2">
            <AlertDialog.Cancel className="button button-outline">
              返回修改
            </AlertDialog.Cancel>
            <AlertDialog.Action
              className="button button-primary"
              onClick={onConfirm}
            >
              确认生成并替换
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
