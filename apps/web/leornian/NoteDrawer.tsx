"use client";

import { useLayoutEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

function NoteDrawerGrip() {
  const { t } = useTranslation();
  const grip = useRef<HTMLDivElement>(null);
  const drag = useRef<{ pointer: number; start: number; width: number } | null>(null);
  useLayoutEffect(() => {
    const handle = grip.current!;
    const panel = handle.parentElement!;
    const observer = new ResizeObserver(() => {
      const available = panel.parentElement!.clientWidth;
      if (available) handle.setAttribute("aria-valuenow", String(Math.round(panel.offsetWidth / available * 100)));
    });
    observer.observe(panel);
    observer.observe(panel.parentElement!);
    return () => observer.disconnect();
  }, []);

  function resize(event: PointerEvent<HTMLDivElement>) {
    const start = drag.current;
    if (start?.pointer !== event.pointerId) return;
    const width = start.width + start.start - event.clientX;
    event.currentTarget.parentElement!.style.setProperty("--note-user-width", `${width}px`);
  }

  return <div ref={grip} className="dt-note-drawer-grip" role="separator" tabIndex={0}
    aria-label={t("Resize viewer")} aria-orientation="vertical"
    onPointerDown={event => {
      if (event.button !== 0 || drag.current) return;
      event.preventDefault();
      const handle = event.currentTarget;
      handle.setPointerCapture(event.pointerId);
      drag.current = { pointer: event.pointerId, start: event.clientX, width: handle.parentElement!.getBoundingClientRect().width };
    }}
    onPointerMove={resize}
    onPointerUp={event => {
      if (drag.current?.pointer !== event.pointerId) return;
      if (drag.current.start !== event.clientX) resize(event);
      drag.current = null;
    }}
    onLostPointerCapture={() => { drag.current = null; }}
    onDoubleClick={event => event.currentTarget.parentElement!.style.removeProperty("--note-user-width")}
    onKeyDown={event => {
      const panel = event.currentTarget.parentElement!;
      if (event.key === "Enter") panel.style.removeProperty("--note-user-width");
      else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        panel.style.setProperty("--note-user-width", `${panel.offsetWidth + (event.key === "ArrowLeft" ? 24 : -24)}px`);
      } else return;
      event.preventDefault();
    }}
  />;
}

export function NoteDrawer({ open, inline, enabled, children }: {
  open: boolean; inline: boolean; enabled: boolean; children: ReactNode;
}) {
  const track = useRef<HTMLDivElement>(null);
  const last = useRef<ReactNode>(null);
  const [retained, setRetained] = useState(false);
  useLayoutEffect(() => {
    if (open && enabled && !inline) {
      last.current = children;
      setRetained(true);
    }
  });
  useLayoutEffect(() => {
    if (open && enabled && !inline) return;
    const finish = () => {
      last.current = null;
      setRetained(false);
    };
    const transitions = track.current?.getAnimations?.() ?? [];
    if (!enabled || inline || !transitions.length) {
      finish();
      return;
    }
    let interrupted = false;
    void Promise.allSettled(transitions.map(animation => animation.finished)).then(() => {
      if (!interrupted) finish();
    });
    return () => { interrupted = true; };
  }, [open, inline, enabled]);

  if (!enabled) return null;
  if (inline) return <div className="dt-note-companion-track" data-companion-open="false">{children}</div>;
  return <div ref={track} className="dt-note-companion-track" data-companion-open={open}
    inert={!open} aria-hidden={!open}>
    {(open || retained) && <div className="dt-note-companion-slot">{open ? children : last.current}</div>}
    {open && <NoteDrawerGrip />}
  </div>;
}
