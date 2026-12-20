"use client";

import type { ReactNode } from "react";

export async function setupRead<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/leornian/${path}`, { cache: "no-store", ...init });
  const data = await response.json();
  if (!response.ok) throw Error(data.message || data.detail?.message || `HTTP ${response.status}`);
  return data;
}

export function setupWrite<T>(path: string, method: "PUT" | "POST", data: object, key?: string) {
  return setupRead<T>(path, { method, headers: {
    "Content-Type": "application/json", ...(key ? { "Idempotency-Key": key } : {}),
  }, body: JSON.stringify(data) });
}

export function SetupStatus({ complete, label, children }: { complete: boolean; label: string; children: ReactNode }) {
  return <span className="lr-first-status" data-complete={complete}>
    <span className="lr-first-choice" inert={complete} aria-hidden={complete || undefined}>{children}</span>
    <svg className="lr-first-check" viewBox="0 0 24 24" role="img" aria-label={label} aria-hidden={!complete || undefined}>
      <circle cx="12" cy="12" r="9.5" pathLength="1" />
      <path d="m7.8 12.1 2.8 2.8 5.7-6" pathLength="1" />
    </svg>
  </span>;
}
