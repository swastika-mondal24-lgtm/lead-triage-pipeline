// All backend calls go through here. Same-origin "/api" works locally (Vite proxy) and on Vercel (rewrite).

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(method: string, path: string, body?: BodyInit, contentType = "application/json"): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { method, body, headers: body ? { "Content-Type": contentType } : undefined });
  } catch {
    throw new ApiError(0, "network", "Cannot reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error;
    throw new ApiError(res.status, err?.code ?? "http_error", err?.message ?? `Request failed (${res.status}).`);
  }
  return data as T;
}

export const getJson = <T>(path: string) => request<T>("GET", path);
export const postJson = <T>(path: string, body?: unknown) =>
  request<T>("POST", path, body === undefined ? undefined : JSON.stringify(body));
export const putJson = <T>(path: string, body: unknown) => request<T>("PUT", path, JSON.stringify(body));
export const patchJson = <T>(path: string, body: unknown) => request<T>("PATCH", path, JSON.stringify(body));
export const postCsv = <T>(path: string, file: File) => request<T>("POST", path, file, "text/csv");