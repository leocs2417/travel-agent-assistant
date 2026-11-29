"use client";

import { useEffect, useState } from "react";
import { checkHealth } from "@/lib/health";

const messages = {
  pending: "正在检查后端连接…",
  available: "后端可用",
  unavailable: "后端不可用",
};

export default function Home() {
  const [status, setStatus] = useState<keyof typeof messages>("pending");

  useEffect(() => {
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), 5000);
    let active = true;

    void checkHealth(controller.signal).then((available) => {
      clearTimeout(deadline);
      if (active) {
        setStatus(available ? "available" : "unavailable");
      }
    });

    return () => {
      active = false;
      clearTimeout(deadline);
      controller.abort();
    };
  }, []);

  return (
    <main className="mx-auto max-w-2xl p-8">
      <h1 className="text-2xl font-semibold">Travel Agent Assistant</h1>
      <p role="status" className="mt-4">
        {messages[status]}
      </p>
    </main>
  );
}
