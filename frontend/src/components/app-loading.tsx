"use client";

import { Button, Spin } from "@douyinfe/semi-ui-19";
import { Brand } from "./app-header";

export function AppLoading({
  error,
  onRetry,
}: {
  error?: string;
  onRetry?: () => void;
}) {
  return (
    <main
      id="main"
      className="grid min-h-dvh place-items-center bg-background px-6"
    >
      <div className="grid justify-items-center gap-5 text-center">
        <Brand />
        {error ? (
          <>
            <p role="alert" className="notice danger">
              {error}
            </p>
            {onRetry && (
              <Button theme="solid" onClick={onRetry}>
                重试
              </Button>
            )}
          </>
        ) : (
          <div role="status" aria-label="应用加载中">
            <Spin size="middle" />
          </div>
        )}
      </div>
    </main>
  );
}
