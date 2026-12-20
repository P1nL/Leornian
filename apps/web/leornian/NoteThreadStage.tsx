"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { motionQuery, slide } from "./slide";
import { useSlideSurface } from "./useSlideSurface";

export function NoteThreadStage({ threadKey, order, ready, children }: {
  threadKey: string; order: number; ready: boolean; children: ReactNode;
}) {
  const { sheet, tray, capture, trackScroll, clear, showPrevious } = useSlideSurface(threadKey);
  const previousOrder = useRef(order);
  const motion = useRef<ReturnType<typeof slide> | null>(null);
  useLayoutEffect(() => {
    const current = sheet.current?.querySelector<HTMLElement>(".dt-note-companion-thread");
    const preference = window.matchMedia(motionQuery);
    const stop = () => {
      motion.current?.cancel();
      motion.current = null;
      clear();
    };
    const old = showPrevious();
    const outgoing = old?.node.querySelector<HTMLElement>(".dt-note-companion-thread");
    if (!current || !outgoing || preference.matches) {
      previousOrder.current = order;
      stop();
      return;
    }
    if (!ready) {
      motion.current?.cancel();
      motion.current = null;
      return;
    }
    const direction = order < previousOrder.current ? -1 : 1;
    previousOrder.current = order;
    const running = motion.current;
    const remaining = running?.remaining() ?? 1;
    running?.cancel();
    const reverse = running && running.direction !== direction;
    motion.current = slide(current, outgoing, direction, reverse ? 1 - remaining : remaining,
      !!running && !reverse, stop);
    preference.addEventListener("change", stop);
    return () => preference.removeEventListener("change", stop);
  }, [threadKey, ready, sheet, showPrevious, clear]);
  useLayoutEffect(() => () => motion.current?.cancel(), []);

  return <div className="dt-note-thread-stage">
    <div key={threadKey} ref={capture} onScrollCapture={trackScroll}>{children}</div>
    <div ref={tray} className="dt-note-thread-still" aria-hidden inert />
  </div>;
}
