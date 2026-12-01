import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistSans } from "geist/font/sans";
import "@douyinfe/semi-ui-19/dist/css/semi.min.css";
import "./globals.css";
import { SemiProvider } from "@/components/semi-provider";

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
          {children}
        </SemiProvider>
      </body>
    </html>
  );
}
