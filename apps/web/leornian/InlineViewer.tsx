"use client";

import { useCallback, useEffect, useState } from "react";

export type ViewerRequest = {
  sessionId: string;
  id: string;
  label: string;
  mount: (element: HTMLDivElement | null) => void;
};

export function expandInline(request: ViewerRequest) {
  window.dispatchEvent(new CustomEvent("leornian:expand-inline", { detail: request }));
}

function InlineTarget({ mount }: Pick<ViewerRequest, "mount">) {
  const attach = useCallback((element: HTMLDivElement | null) => mount(element), [mount]);
  return <div className="h-full overflow-auto p-4" ref={attach} />;
}

export function useInlineViewer(sessionId: string | null, open: boolean, reveal: () => void,
  activeTab: string | null, select: (id: string | null) => void, close?: () => void) {
  const [item, setItem] = useState<ViewerRequest | null>(null);
  const openInline = useCallback((request: ViewerRequest) => {
    if (request.sessionId !== sessionId) return;
    setItem(request);
    select("inline-demo");
    reveal();
  }, [sessionId, select, reveal]);
  useEffect(() => {
    if (!sessionId) return;
    function expand(event: Event) {
      openInline((event as CustomEvent<ViewerRequest>).detail);
    }
    window.addEventListener("leornian:expand-inline", expand);
    return () => window.removeEventListener("leornian:expand-inline", expand);
  }, [sessionId, openInline]);
  useEffect(() => {
    if (!item) return;
    if (!open || item.sessionId !== sessionId || activeTab !== "inline-demo") {
      if (activeTab === "inline-demo") select(null);
      return;
    }
    function release(event: Event) {
      const request = (event as CustomEvent<{ id: string; user: boolean }>).detail;
      if (request.id === item?.id) {
        setItem(null);
        select(null);
        if (request.user) close?.();
      }
    }
    window.addEventListener("leornian:release-inline", release);
    return () => window.removeEventListener("leornian:release-inline", release);
  }, [item, activeTab, sessionId, open, select, close]);
  if (item && (item.sessionId !== sessionId || activeTab !== "inline-demo")) setItem(null);
  const viewer = item && open && item.sessionId === sessionId && activeTab === "inline-demo" ? {
    label: item.label,
    content: <InlineTarget key={item.id} mount={item.mount} />,
  } : null;
  return { openInline, viewer };
}
