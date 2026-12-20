"use client";

import { useEffect } from "react";

type Drop = { payload: { type: string; paths?: string[] } };
type DesktopWindow = Window & {
  __TAURI_INTERNALS__?: {
    invoke: (command: "choose_local_work", input: { directory: boolean }) => Promise<string | null>;
  };
  __TAURI__?: {
    webview: { getCurrentWebview(): {
      onDragDropEvent(handler: (event: Drop) => void): Promise<() => void>;
    } };
  };
};

export async function chooseLocalWork(directory: boolean): Promise<string | null> {
  const bridge = (window as DesktopWindow).__TAURI_INTERNALS__;
  if (bridge) return bridge.invoke("choose_local_work", { directory });
  const zh = document.documentElement.lang.startsWith("zh");
  const label = directory ? (zh ? "文件夹路径" : "Folder path") : (zh ? "文件路径" : "File path");
  return window.prompt(label)?.trim() || null;
}

export function useLocalDrop() {
  useEffect(() => {
    const desktop = (window as DesktopWindow).__TAURI__;
    if (!desktop?.webview) return;
    let alive = true;
    const subscription = desktop.webview.getCurrentWebview().onDragDropEvent(({ payload }) => {
      if (!alive || payload.type !== "drop" || !payload.paths?.length) return;
      window.dispatchEvent(new CustomEvent("leornian:open-local-work", {
        detail: { path: payload.paths[0] },
      }));
    });
    return () => {
      alive = false;
      void subscription.then(release => release());
    };
  }, []);
}
