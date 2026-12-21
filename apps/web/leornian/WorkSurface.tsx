"use client";

import dynamic from "next/dynamic";
import {
  createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState,
  type ReactNode,
} from "react";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import type { CourseStudy } from "./study-contract";
import { useLocalDrop } from "./local-works";
import styles from "./WorkSurface.module.css";

const WorkDrawer = dynamic(() => import("./WorkDrawer"), { ssr: false });

export type WorkTarget = { id?: string; path?: string; course?: boolean; file?: string };
export type WorkBar = {
  workId: string;
  sessionId?: string;
  title: string;
  browsing: boolean;
  toggleDiscussions: () => void;
  archived: boolean;
  course: boolean;
  quote?: string;
  clearQuote: () => void;
  value: string;
  change: (value: string) => void;
  send: (value: string) => void;
  cancel: () => void;
  streaming: boolean;
  ready: boolean;
};
type Scope = {
  surface: "course" | "chat";
  sessionId?: string | null;
  open: (target?: WorkTarget) => void;
  quoteMain: (text: string) => void;
  takeQuote: () => string | undefined;
  active: boolean;
  bar?: WorkBar;
};
const WorkDock = createContext<Scope | null>(null);
export const useWorkDock = () => useContext(WorkDock);
export const openWork = (target: WorkTarget) =>
  window.dispatchEvent(new CustomEvent("leornian:open-work", { detail: target }));

export function WorkSurface({ children, course, sessionId }: {
  children: ReactNode;
  course?: CourseStudy;
  sessionId?: string | null;
}) {
  const scope = useActiveWorkspaceId();
  const [request, setRequest] = useState<{ target: WorkTarget; owner: string }>();
  const [bar, setBar] = useState<WorkBar>();
  const [leaving, setLeaving] = useState(false);
  const layer = useRef<HTMLDivElement>(null);
  const previous = useRef<HTMLElement | null>(null);
  const owner = JSON.stringify([scope, course?.session?.actorId, course?.conversation]);
  const destination = JSON.stringify([owner, sessionId]);
  const pendingQuote = useRef<{ destination: string; text: string } | undefined>(undefined);
  const active = request?.owner === owner;
  useLocalDrop();

  const open = useCallback((target: WorkTarget = {}) => {
    if (layer.current?.closest("[inert], [aria-hidden=true]")) return;
    if (!layer.current?.hasAttribute("popover")) {
      previous.current = document.activeElement as HTMLElement;
    }
    setLeaving(false);
    setRequest({ target, owner });
  }, [owner]);
  const leave = useCallback(() => setLeaving(true), []);
  const finish = useCallback(() => {
    setLeaving(false);
    setRequest(undefined);
    setBar(undefined);
  }, []);
  useEffect(() => {
    const local = (event: Event) => open((event as CustomEvent<WorkTarget>).detail);
    window.addEventListener("leornian:open-local-work", local);
    window.addEventListener("leornian:open-work", local);
    return () => {
      window.removeEventListener("leornian:open-local-work", local);
      window.removeEventListener("leornian:open-work", local);
    };
  }, [open]);
  useLayoutEffect(() => {
    if (request && !active) queueMicrotask(finish);
  }, [request, active, finish]);
  useLayoutEffect(() => {
    const root = layer.current;
    if (!root || !active) return;
    root.setAttribute("popover", "manual");
    root.showPopover?.();
    // Keep the actual input mounted in the foreground, even inside a transformed lesson pane.
    const siblings: HTMLElement[] = [];
    for (let el: HTMLElement | null = root; el && el !== document.body; el = el.parentElement) {
      for (const item of Array.from(el.parentElement?.children ?? [])) {
        if (item !== el && item instanceof HTMLElement && !item.inert) {
          item.inert = true;
          siblings.push(item);
        }
      }
    }
    root.focus({ preventScroll: true });
    return () => {
      root.hidePopover?.();
      root.removeAttribute("popover");
      for (const item of siblings) item.inert = false;
      if (previous.current?.isConnected) previous.current.focus({ preventScroll: true });
    };
  }, [active]);
  useLayoutEffect(() => {
    if (!leaving) return;
    const shells = layer.current?.getAnimations?.({ subtree: true }) ?? [];
    const exit = shells.find(animation => animation.effect instanceof KeyframeEffect
      && animation.effect.target === layer.current?.firstElementChild);
    let closed = false;
    void (exit?.finished ?? Promise.resolve()).finally(() => { if (!closed) finish(); }).catch(() => {});
    return () => { closed = true; };
  }, [leaving, finish]);
  function dismiss() {
    const close = layer.current?.querySelector<HTMLButtonElement>("[data-close-work]");
    if (close) close.click();
    else leave();
  }
  function quoteMain(text: string) {
    pendingQuote.current = { destination, text };
    dismiss();
  }
  const takeQuote = useCallback(() => {
    const quote = pendingQuote.current;
    pendingQuote.current = undefined;
    return quote?.destination === destination ? quote.text : undefined;
  }, [destination]);
  return <WorkDock.Provider value={{
    surface: course ? "course" : "chat", sessionId: course?.conversation ?? sessionId,
    active, open, quoteMain, takeQuote, bar: active ? bar : undefined,
  }}>
    <div ref={layer} className={active ? styles.overlay : "contents"}
      role={active ? "dialog" : undefined} aria-modal={active || undefined}
      aria-label={active ? bar?.title || "作品" : undefined} tabIndex={active ? -1 : undefined}
      data-leaving={leaving || undefined}
      onMouseDown={event => { if (active && event.target === event.currentTarget) dismiss(); }}
      onKeyDown={event => {
        if (active && event.key === "Escape" && !event.defaultPrevented && !event.nativeEvent.isComposing) {
          event.preventDefault();
          event.stopPropagation();
          if (bar?.quote) bar.clearQuote();
          else dismiss();
        }
      }}>
      <div className={active ? styles.shell : "contents"} inert={leaving || undefined}>
        {active && <WorkDrawer target={request.target} course={course} setBar={setBar} close={leave} />}
        <div className={active ? styles.footer : "contents"} hidden={active && !bar}>{children}</div>
      </div>
    </div>
  </WorkDock.Provider>;
}
