"use client";

import { useSyncExternalStore } from "react";
import { browserStorage } from "@/shared/storage";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";

const event = "leornian:starter-visibility";

function subscribe(update: () => void) {
  window.addEventListener(event, update);
  window.addEventListener("storage", update);
  return () => {
    window.removeEventListener(event, update);
    window.removeEventListener("storage", update);
  };
}

export function useStarterVisibility() {
  const workspace = useActiveWorkspaceId();
  const key = `leornian.starters.${workspace}`;
  const saved = useSyncExternalStore(subscribe, () => browserStorage.readRaw("local", key), () => null);
  const starters = saved !== "hidden" && saved !== "hidden-no-recent";
  const recent = saved !== "no-recent" && saved !== "hidden-no-recent";
  function change(show: boolean, activity: boolean) {
    const next = show ? (activity ? "all" : "no-recent") : (activity ? "hidden" : "hidden-no-recent");
    const ok = browserStorage.writeRaw("local", key, next);
    if (ok) window.dispatchEvent(new Event(event));
    return ok;
  }
  return { starters, recent, change };
}
