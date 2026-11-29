const base = "/api/v1";
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(
  path: string,
  options: { method?: string; body?: object; signal?: AbortSignal } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(base + path, {
      method: options.method,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
      headers:
        options.body === undefined
          ? undefined
          : { "Content-Type": "application/json" },
      signal: options.signal,
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "NETWORK_ERROR", "网络连接失败，请重试。");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const error = body?.error ?? body;
    throw new ApiError(
      response.status,
      typeof error?.code === "string" ? error.code : "HTTP_ERROR",
      typeof error?.message === "string"
        ? error.message
        : "请求未能完成，请重试。",
    );
  }
  return response.status === 204
    ? (undefined as T)
    : ((await response.json()) as T);
}

export const taskPath = (id: string) => "/tasks/" + encodeURIComponent(id);
export const taskEventsUrl = (id: string) => base + taskPath(id) + "/events";
