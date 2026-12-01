"use client";

// React 19 适配：必须在任何 Semi 组件渲染前执行（semiglobal.config.createRoot）
// 见 https://semi.design/zh-CN/ecosystem/react19
import "@douyinfe/semi-ui-19/react19-adapter";
import ConfigProvider from "@douyinfe/semi-ui-19/lib/es/configProvider";
import type { ReactNode } from "react";

export function SemiProvider({ children }: { children: ReactNode }) {
  return <ConfigProvider>{children}</ConfigProvider>;
}
