import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { GeistSans } from "geist/font/sans";
import "@douyinfe/semi-ui-19/dist/css/semi.min.css";
import "./globals.css";
import { SemiProvider } from "@/components/semi-provider";
import { SessionLifecycle } from "@/features/session/session-lifecycle";
import { previewEnabled } from "@/lib/preview";

export const metadata: Metadata = {
  title: "智能旅行助手",
  icons: { icon: "/brand-icon.svg" },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="zh-CN" className={GeistSans.variable}>
      <body className="app-theme">
        <SemiProvider>
          <a className="skip-link" href="#main">
            跳到主要内容
          </a>
          <Suspense fallback={null}>
            <SessionLifecycle previewAvailable={previewEnabled("1")} />
          </Suspense>
          {children}
        </SemiProvider>
      </body>
    </html>
  );
}
