// Every call to the server goes through here. Changes are sent as JSON (the server
// refuses anything else), and the browser adds the Origin header the server checks.
import { useCallback, useEffect, useState } from "react";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export async function call<T>(method: Method, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch("/api" + path, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers: method === "GET" ? { Accept: "application/json" } : { Accept: "application/json", "Content-Type": "application/json" },
      body: method === "GET" ? undefined : JSON.stringify(body ?? {}),
      redirect: "manual",
    });
  } catch {
    throw new ApiError("Can't reach the app. Check your connection and try again.", 0);
  }
  if (response.type === "opaqueredirect" || response.status === 401) {
    throw new ApiError("Your sign-in has run out. Reload the page to sign in again.", 401);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError((data && data.error) || "Something went wrong. Try again.", response.status);
  return data as T;
}

/** Send a file: the one change that isn't JSON. The server's view needs @accepts_upload,
 * and the X-Upload header is one only this app's own pages can add. */
export async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  const response = await fetch("/api" + path, { method: "POST", body: form, credentials: "same-origin", headers: { "X-Upload": "1" } })
    .catch(() => { throw new ApiError("Can't reach the app. Check your connection and try again.", 0); });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError((data && data.error) || "That file didn't upload. Try again.", response.status);
  return data as T;
}

export const get = <T,>(path: string) => call<T>("GET", path);
export const post = <T,>(path: string, body: unknown = {}) => call<T>("POST", path, body);
export const patch = <T,>(path: string, body: unknown) => call<T>("PATCH", path, body);
export const del = <T,>(path: string) => call<T>("DELETE", path);

/** Load something from the server for a page, with what's happening while it loads. */
export function useGet<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let stale = false;
    get<T>(path).then((d) => { if (!stale) { setData(d); setError(null); } }, (e: ApiError) => { if (!stale) setError(e); });
    return () => { stale = true; };
  }, [path, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload, setData };
}
