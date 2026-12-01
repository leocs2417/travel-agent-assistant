"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Dropdown } from "@douyinfe/semi-ui-19";
import { IconChevronDown, IconExit } from "@douyinfe/semi-icons";

export function Brand() {
  return (
    <span className="brand">
      <span className="brand-icon" aria-hidden />
      智能旅行助手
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
        <Link href={"/workspace" + query} aria-label="智能旅行助手工作台">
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
          <Dropdown
            trigger="click"
            position="bottomRight"
            render={
              <Dropdown.Menu>
                {preview ? (
                  <Dropdown.Item icon={<IconExit size="small" />}>
                    <Link href="/login?preview=1">离开预览</Link>
                  </Dropdown.Item>
                ) : (
                  <Dropdown.Item
                    icon={<IconExit size="small" />}
                    onClick={onLogout}
                  >
                    退出登录
                  </Dropdown.Item>
                )}
              </Dropdown.Menu>
            }
          >
            <button
              type="button"
              className="account-trigger"
              aria-label="用户菜单"
            >
              <span className="avatar">{account?.slice(0, 1) ?? "访"}</span>
              <span className="account-name">{account ?? "预览访客"}</span>
              <IconChevronDown size="small" aria-hidden />
            </button>
          </Dropdown>
        )}
      </div>
    </header>
  );
}
