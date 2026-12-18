import { useEffect, useState } from "react";
import type { Saved } from "./types";

export const spaceBase = /^\/spaces\/[^/]+(?=\/|$)/.exec(window.location.pathname)?.[0] ?? "";
export const apiUrl = (path: string) => spaceBase + "/api" + path;

export class ApiError extends Error {
  readonly issues: { path: (string | number)[]; message: string }[];

  constructor(message: string, issues: ApiError["issues"] = [], readonly status?: number) {
    super(message);
    this.issues = issues;
  }
}

export async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(apiUrl(path), init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(body?.message ?? "The request failed (" + response.status + ").", body?.issues, response.status);
  }
  return response;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json() as Promise<T>;
}

export function json(record: unknown, method = "POST", signal?: AbortSignal): RequestInit {
  return { method, signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(record) };
}

export function saveRecord<T extends { id: string }>(resource: string, record: T, token?: string) {
  return token
    ? api<Saved<T>>("/" + resource + "/" + record.id, json({ record, token }, "PUT"))
    : api<Saved<T>>("/" + resource, json(record));
}

export function useResource<T>(path: string | null, revision = 0) {
  const key = path === null ? null : path + "#" + revision;
  const [result, setResult] = useState<{ key: string; path: string; data?: T; error?: unknown }>();
  useEffect(() => {
    if (path === null || key === null) return;
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal }).then(
      data => setResult({ key, path, data }),
      error => { if (!controller.signal.aborted) setResult({ key, path, error }); },
    );
    return () => controller.abort();
  }, [path, key]);
  return {
    data: result?.key === key ? result.data : undefined,
    lastData: result?.data,
    lastDataForPath: result?.path === path ? result.data : undefined,
    error: result?.key === key ? result.error : undefined,
    pending: key !== null && result?.key !== key,
  };
}

export function useDebounced<T>(value: T, delay: number): T {
  const [current, setCurrent] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setCurrent(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return current;
}

export function query(values: Record<string, string | number | boolean | null | undefined>): string {
  const params = new URLSearchParams();
  for (const [field, value] of Object.entries(values)) {
    if (value !== "" && value !== null && value !== undefined) params.set(field, String(value));
  }
  return params.size ? "?" + params.toString() : "";
}

export const assetImage = (id: string, variant = "thumbnail", version?: string, size?: number) =>
  apiUrl("/assets/" + encodeURIComponent(id) + "/image") + query({ variant, v: version, size });
