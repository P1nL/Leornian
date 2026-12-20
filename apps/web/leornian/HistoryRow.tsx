"use client";

import { m, useIsPresent, useReducedMotion } from "framer-motion";
import { forwardRef, type ReactNode } from "react";
import { shelfEase } from "./SlidingPane";

export const HistoryRow = forwardRef<HTMLDivElement, { enabled: boolean; children: ReactNode }>(
  function HistoryRow({ enabled, children }, ref) {
    const present = useIsPresent();
    const reduced = useReducedMotion();
    if (!enabled || reduced) return <div ref={ref} className="dt-session-row relative">{children}</div>;
    return <m.div ref={ref} className="dt-session-row relative"
      inert={!present} aria-hidden={!present || undefined}
      layout="position"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: present ? .18 : .12, ease: shelfEase }}>
      {children}
    </m.div>;
  },
);
