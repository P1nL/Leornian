"use client";

import { m, useIsPresent, useReducedMotion, type HTMLMotionProps } from "framer-motion";
import { forwardRef } from "react";
import { shelfEase, slideEase as easing } from "./slide";

function readingMotionAllowed() {
  return !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function markReadingLocation(target: HTMLElement) {
  if (!readingMotionAllowed()) return;
  target.animate?.(
    [{ outline: "2px solid color-mix(in srgb, var(--primary) 42%, transparent)" }, { outline: "2px solid transparent" }],
    { duration: 480, easing },
  );
}

const pageAnimations = new WeakMap<HTMLElement, Animation>();
export function animateReadingPage(target: HTMLElement | null, direction: "previous" | "next") {
  if (!target || !readingMotionAllowed() || !target.animate) return;
  pageAnimations.get(target)?.cancel();
  pageAnimations.set(target, target.animate(
    [
      { translate: direction === "next" ? "8px 0" : "-8px 0" },
      { translate: "none" },
    ],
    { duration: 180, easing },
  ));
}

export const ReadingOverlay = forwardRef<HTMLDivElement, HTMLMotionProps<"div"> & {
  kind?: "dialog" | "sheet" | "popover" | "inline";
}>(function ReadingOverlay({ kind = "dialog", ...props }, ref) {
  const present = useIsPresent();
  const reduced = useReducedMotion();
  return <m.div {...props} ref={ref} data-reading-overlay={kind} data-reading-leaving={!present}
    inert={!present} aria-hidden={!present || props["aria-hidden"]}
    initial={false} exit={{ opacity: 0 }}
    transition={{ duration: reduced ? 0 : present ? 0.18 : 0.12, ease: shelfEase }} />;
});
