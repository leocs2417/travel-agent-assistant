"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronDown, Compass, LogOut } from "lucide-react";
import * as Dropdown from "@radix-ui/react-dropdown-menu";

export function Brand() {
  return (
    <span className="brand">
      <span className="brand-icon">
        <Compass size={19} aria-hidden />
      </span>
      Travel Agent Assistant
    </span>
  );
}

export function AppHeader({
  preview = false,
  account,
  onLogout,
}: {
  preview?: boolean;
  account?: string;
  onLogout?: () => void;
}) {
  const pathname = usePathname();
  const query = preview ? "?preview=1" : "";
  return (
    <header className="app-header">
      <div className="shell header-inner">
        <Link
          href={"/workspace" + query}
          aria-label="Travel Agent Assistant 工作台"
        >
          <Brand />
        </Link>
        <nav aria-label="主要导航" className="header-nav">
          <Link
            href={"/plan" + query}
            aria-current={pathname === "/plan" ? "page" : undefined}
          >
            规划
          </Link>
          <Link
            href={"/workspace" + query}
            aria-current={pathname === "/workspace" ? "page" : undefined}
          >
            行程
          </Link>
        </nav>
        {(preview || account) && (
          <Dropdown.Root>
            <Dropdown.Trigger className="account-trigger" aria-label="用户菜单">
              <span className="avatar">{account?.slice(0, 1) ?? "访"}</span>
              <span className="account-name">{account ?? "预览访客"}</span>
              <ChevronDown size={14} aria-hidden />
            </Dropdown.Trigger>
            <Dropdown.Portal>
              <Dropdown.Content
                align="end"
                sideOffset={8}
                className="menu-content"
              >
                {preview ? (
                  <Dropdown.Item asChild>
                    <Link href="/login?preview=1">
                      <LogOut size={16} />
                      离开预览
                    </Link>
                  </Dropdown.Item>
                ) : (
                  <Dropdown.Item onSelect={onLogout}>
                    <LogOut size={16} />
                    退出登录
                  </Dropdown.Item>
                )}
              </Dropdown.Content>
            </Dropdown.Portal>
          </Dropdown.Root>
        )}
      </div>
    </header>
  );
}
