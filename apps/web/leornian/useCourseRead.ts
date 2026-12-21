"use client";

import { useCallback, useEffect, useState } from "react";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { connectLearner, courseHost } from "./course-host";

export const modelConfigurationChanged = "leornian:model-configuration-changed";

export function useCourseRead<T>(path: string) {
  const scope = useActiveWorkspaceId();
  const key = JSON.stringify([scope, path]);
  const [state, setState] = useState<{ key: string; retry: number; data?: T; error?: string }>();
  const [retry, setRetry] = useState(0);
  const reload = useCallback(() => setRetry(current => current + 1), []);
  useEffect(() => {
    if (path !== "/v1/model-configuration") return;
    window.addEventListener(modelConfigurationChanged, reload);
    return () => window.removeEventListener(modelConfigurationChanged, reload);
  }, [path, reload]);
  useEffect(() => {
    const abort = new AbortController();
    (async () => {
      if (path !== "/service-status") await connectLearner(courseHost(scope));
      const response = await fetch(`/leornian${path}`, { cache: "no-store", signal: abort.signal });
      if (!response.ok) throw Error((await response.json()).message || `HTTP ${response.status}`);
      const data: T = await response.json();
      if (!abort.signal.aborted) setState({ key, retry, data });
    })().catch((error) => {
      if (!abort.signal.aborted) setState({ key, retry, error: error.message });
    });
    return () => abort.abort();
  }, [scope, key, path, retry]);
  return {
    ...(state?.key === key ? state : {}),
    refreshing: state?.key !== key || state.retry !== retry,
    update: (result: { data: T } | { error: string }) => setState({ key, retry, ...result }),
    reload,
  };
}
