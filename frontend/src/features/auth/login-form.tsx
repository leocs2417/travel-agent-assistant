"use client";

import { useState } from "react";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button, Input } from "@douyinfe/semi-ui-19";
import { IconEyeClosed, IconEyeOpened } from "@douyinfe/semi-icons";
import Link from "next/link";
import { useController, useForm } from "react-hook-form";
import { z } from "zod";
import { Brand } from "@/components/app-header";
import { ApiError } from "@/lib/api";

export const loginSchema = z.object({
  username: z.string().trim().min(1, "请输入用户名").max(128, "用户名过长"),
  password: z.string().min(1, "请输入密码").max(1024, "密码过长"),
});
export type Credentials = z.infer<typeof loginSchema>;

export function LoginForm({
  onLogin,
  sessionExpired,
  sessionPending,
  sessionError,
  onRetrySession,
  preview = false,
}: {
  sessionExpired?: boolean;
  sessionPending?: boolean;
  sessionError?: string;
  onRetrySession?: () => void;
  onLogin?: (credentials: Credentials) => Promise<void>;
  preview?: boolean;
}) {
  const [visible, setVisible] = useState(false);
  const [failure, setFailure] = useState("");
  const {
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<Credentials>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: "", password: "" },
  });

  const { field: usernameField } = useController({
    control,
    name: "username",
  });
  const { field: passwordField } = useController({ control, name: "password" });

  async function submit(credentials: Credentials) {
    if (!onLogin || sessionPending) return;
    setFailure("");
    try {
      await onLogin(credentials);
    } catch (error) {
      setFailure(
        error instanceof ApiError
          ? "登录失败：" + error.message
          : "登录失败，请检查用户名与密码后重试。",
      );
    }
  }

  return (
    <main id="main" className="login-grid">
      <section className="login-content">
        <div className="login-brand">
          <Brand />
        </div>
        <div className="login-card">
          <header className="page-heading">
            <h1>欢迎回来</h1>
            <p>登录你的 AI 旅行规划助手</p>
          </header>
          {sessionExpired && (
            <p className="notice" role="status">
              会话已失效，请重新登录。
            </p>
          )}
          <form
            noValidate
            onSubmit={handleSubmit(submit)}
            className="form-stack"
          >
            <div className="field">
              <label htmlFor="username">用户名</label>
              <Input
                id="username"
                placeholder="输入用户名"
                autoComplete="username"
                aria-invalid={!!errors.username}
                aria-describedby={
                  errors.username ? "username-error" : undefined
                }
                {...usernameField}
              />
              {errors.username && (
                <p id="username-error" className="field-error">
                  {errors.username.message}
                </p>
              )}
            </div>
            <div className="field">
              <label htmlFor="password">密码</label>
              <div className="password-field">
                <Input
                  id="password"
                  placeholder="输入密码"
                  autoComplete="current-password"
                  type={visible ? "text" : "password"}
                  aria-invalid={!!errors.password}
                  aria-describedby={
                    errors.password ? "password-error" : undefined
                  }
                  {...passwordField}
                />
                <Button
                  theme="borderless"
                  className="password-toggle"
                  aria-label={visible ? "隐藏密码" : "显示密码"}
                  aria-pressed={visible}
                  icon={
                    visible ? (
                      <IconEyeClosed size="large" />
                    ) : (
                      <IconEyeOpened size="large" />
                    )
                  }
                  onClick={() => setVisible(!visible)}
                />
              </div>
              {errors.password && (
                <p id="password-error" className="field-error">
                  {errors.password.message}
                </p>
              )}
            </div>
            {failure && (
              <p role="alert" className="notice danger">
                {failure}
              </p>
            )}
            {sessionError && (
              <div className="notice danger" role="alert">
                <p>{sessionError}</p>
                {onRetrySession && (
                  <Button theme="borderless" onClick={onRetrySession}>
                    重试
                  </Button>
                )}
              </div>
            )}
            {!onLogin && <p className="notice">登录服务尚未接入。</p>}
            <Button
              htmlType="submit"
              theme="solid"
              className="login-submit"
              disabled={!onLogin || sessionPending}
              loading={isSubmitting}
            >
              {isSubmitting ? "正在登录" : "登录"}
            </Button>
          </form>
          {preview && (
            <p className="preview-caption">
              合成预览 · 请使用测试输入{" "}
              <Link href="/workspace?preview=1" className="text-link">
                查看示例行程
              </Link>
            </p>
          )}
        </div>
      </section>
      <aside className="login-visual" aria-label="产品介绍">
        <div className="login-visual-copy">
          <h2>
            把想去的地方，
            <br />
            排进每天的行程。
          </h2>
          <p>在地图和时间轴上查看景点、交通与预算。</p>
        </div>
      </aside>
    </main>
  );
}
