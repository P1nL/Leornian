"use client";

import { createContext, useContext, useLayoutEffect } from "react";
import { motionQuery, slideEase } from "./slide";

export const WaitForContent = createContext<(() => () => void) | null>(null);

type ProgressSlot = { line: HTMLElement; visible: boolean; sidebar: HTMLElement | null };
type ProgressDocument = Document & { leornianProgress?: Set<ProgressSlot> };

function distribute(slots: Set<ProgressSlot>) {
  let available = true;
  for (const slot of slots) {
    const show = available && slot.visible && slot.line.isConnected;
    slot.line.toggleAttribute("data-load-visible", show);
    slot.sidebar?.toggleAttribute("data-sidebar-pending", show);
    if (show) available = false;
  }
}

export function useProgressCompletion() {
  useLayoutEffect(() => {
    const preference = window.matchMedia(motionQuery);
    const owner: ProgressDocument = window.frameElement?.ownerDocument ?? document;
    const slots = owner.leornianProgress ??= new Set<ProgressSlot>();
    const entries = new Map<Element, ProgressSlot>();
    const observer = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver(changes => {
      for (const change of changes) {
        const slot = entries.get(change.target);
        if (slot) slot.visible = change.isIntersecting;
      }
      distribute(slots);
    });
    function release(slot: ProgressSlot) {
      observer?.unobserve(slot.line);
      entries.delete(slot.line);
      slot.line.removeAttribute("data-load-visible");
      slot.sidebar?.removeAttribute("data-sidebar-pending");
      slots.delete(slot);
      distribute(slots);
    }
    function started(event: AnimationEvent) {
      const line = event.target;
      if ((event.animationName !== "dt-load-run" && event.animationName !== "dt-load-static") ||
          !(line instanceof HTMLElement) || !line.classList.contains("dt-load-line") || entries.has(line)) return;
      const run = line.getAnimations({ subtree: true }).find(animation =>
        "animationName" in animation && animation.animationName === event.animationName);
      if (!run?.effect || run.startTime === null) return;
      const sidebar = line.closest<HTMLElement>("[data-sidebar-load]");
      const slot = { line, visible: !observer, sidebar };
      entries.set(line, slot);
      slots.add(slot);
      observer?.observe(line);
      distribute(slots);
      const { delay, duration } = run.effect.getComputedTiming();
      const start = Number(run.startTime) + (delay ?? 0);
      const host = sidebar ?? line.closest<HTMLElement>(".leornian-page-sheet, .leornian-page-stage, .course-slide, .dt-note-thread-stage") ?? document.body;
      const rect = line.getBoundingClientRect();
      const origin = host.getBoundingClientRect();
      const top = line.classList.contains("dt-load-compact") ? rect.bottom - 2 : rect.top;
      void run.finished.then(() => release(slot), () => {
        if (!slots.has(slot)) return;
        if (!line.hasAttribute("data-load-visible") || event.animationName === "dt-load-static" ||
            preference.matches || !host.isConnected || host.closest("[inert]") || !rect.width ||
            sidebar?.querySelector(".dt-load-line")) {
          release(slot);
          return;
        }
        const elapsed = (Number(document.timeline.currentTime) - start) % Number(duration);
        const tail = document.createElement("span");
        tail.className = "dt-load-finish";
        tail.setAttribute("aria-hidden", "true");
        Object.assign(tail.style, {
          left: `${rect.left - origin.left}px`, top: `${top - origin.top}px`, width: `${rect.width}px`,
        });
        tail.style.setProperty("--dt-load-offset", `${-elapsed}ms`);
        observer?.unobserve(line);
        entries.delete(line);
        line.removeAttribute("data-load-visible");
        slot.line = tail;
        entries.set(tail, slot);
        host.append(tail);
        distribute(slots);
        void Promise.allSettled(tail.getAnimations({ subtree: true }).map(animation => animation.finished))
          .then(() => {
            tail.remove();
            release(slot);
            if (!sidebar?.isConnected || !sidebar.animate || preference.matches ||
                sidebar.closest("[inert], [data-startup-sidebar]") || sidebar.querySelector(".dt-load-line")) return;
            const entrance = sidebar.animate([{ transform: "translateX(100%)" }, { transform: "translateX(0)" }],
              { duration: 300, easing: slideEase });
            const cancel = () => entrance.cancel();
            preference.addEventListener("change", cancel);
            const cleanup = () => preference.removeEventListener("change", cancel);
            void entrance.finished.then(cleanup, cleanup);
          });
      });
    }
    function clear() {
      observer?.disconnect();
      for (const slot of entries.values()) release(slot);
    }
    document.addEventListener("animationstart", started);
    window.addEventListener("pagehide", clear);
    return () => {
      document.removeEventListener("animationstart", started);
      window.removeEventListener("pagehide", clear);
      clear();
    };
  }, []);
}

export function LoadProgress({ label, overlay = false, className = "" }: {
  label: string; overlay?: boolean; className?: string;
}) {
  const hold = useContext(WaitForContent);
  useLayoutEffect(() => hold?.(), [hold]);
  if (hold) return null;
  return <span role="status" aria-busy="true" aria-label={label}
    className={`dt-load-line${overlay ? " dt-load-overlay" : ""} ${className}`}>{label}</span>;
}
