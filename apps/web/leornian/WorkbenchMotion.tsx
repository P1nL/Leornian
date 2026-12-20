"use client";

import { m, useIsPresent, useReducedMotion, type HTMLMotionProps } from "framer-motion";
import { forwardRef, useLayoutEffect, useRef, type ReactNode } from "react";

import { shelfEase as easing, slideEase } from "./slide";

export function useCalendarMotion<T extends HTMLElement>(view: string, date: string) {
  const root = useRef<T>(null);
  const previous = useRef({ view, date });
  useLayoutEffect(() => {
    const before = previous.current;
    previous.current = { view, date };
    if (before.view !== view || before.date === date) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const offset = date > before.date ? 8 : -8;
    const animation = root.current?.animate?.(
      [{ translate: `${offset}px 0` }, { translate: "none" }],
      { duration: 220, easing: slideEase },
    );
    return () => animation?.cancel();
  }, [view, date]);
  return root;
}

export const WorkbenchPopover = forwardRef<HTMLDivElement, HTMLMotionProps<"div">>(
  function WorkbenchPopover(props, ref) {
    const present = useIsPresent();
    const reduced = useReducedMotion();
    return (
      <m.div {...props} ref={ref} data-workbench-popover="" inert={!present}
        aria-hidden={!present || props["aria-hidden"]}
        initial={reduced ? false : { opacity: 0, y: -5 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: reduced ? 0 : -4 }}
        transition={{ duration: reduced ? 0 : present ? 0.18 : 0.12, ease: easing }}
      />
    );
  },
);

export const TaskCardMotion = forwardRef<HTMLDivElement, {
  cardId: string;
  tracking: boolean;
  children: ReactNode;
}>(function TaskCardMotion({ cardId, tracking, children }, ref) {
  const present = useIsPresent();
  const reduced = useReducedMotion();
  return (
    <m.div ref={ref} inert={!present} aria-hidden={!present || undefined}
      layout={reduced || tracking ? false : "position"}
      layoutId={reduced || tracking ? undefined : cardId}
      initial={reduced ? false : { y: -6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: reduced ? 0 : -4 }}
      transition={{ duration: reduced ? 0 : present ? 0.18 : 0.12, ease: easing }}
    >
      {children}
    </m.div>
  );
});
