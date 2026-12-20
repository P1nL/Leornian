"use client";

import {
  useLayoutEffect,
  useRef,
  useState,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { shortcutKeys, type Shortcut } from "@/lib/shortcuts";
import {
  placeTooltip,
  type TooltipPosition,
  type TooltipSide,
} from "./tooltip-position";

export default function TooltipLayer({
  anchorRef,
  ownerDocument,
  id,
  label,
  description,
  shortcut,
  side,
  onMount,
}: {
  anchorRef: RefObject<HTMLElement | null>;
  ownerDocument: Document;
  id: string;
  label: string;
  description?: string;
  shortcut?: Shortcut;
  side: TooltipSide;
  onMount: () => void;
}) {
  const tooltipRef = useRef<HTMLSpanElement>(null);
  const [position, setPosition] = useState<TooltipPosition | null>(null);

  useLayoutEffect(() => {
    const view = ownerDocument.defaultView;
    if (!view) return;
    onMount();
    let frame: number;
    let previous: TooltipPosition | undefined;
    const update = () => {
      if (!anchorRef.current || !tooltipRef.current) return;
      const next = placeTooltip(
        anchorRef.current.getBoundingClientRect(),
        tooltipRef.current.getBoundingClientRect(),
        side, view.innerWidth, view.innerHeight,
      );
      if (previous?.left !== next.left || previous.top !== next.top || previous.side !== next.side) {
        previous = next;
        setPosition(next);
      }
      frame = view.requestAnimationFrame(update);
    };
    update();
    return () => view.cancelAnimationFrame(frame);
  }, [anchorRef, onMount, ownerDocument, side]);

  return createPortal(
    <span
      ref={tooltipRef}
      id={id}
      role="tooltip"
      data-side={position?.side ?? side}
      style={
        position
          ? { left: position.left, top: position.top }
          : { left: 0, top: 0 }
      }
      className={`pointer-events-none fixed z-[1000] max-w-72 rounded-lg bg-[var(--foreground)] px-2.5 py-1.5 text-left text-[11px] font-medium leading-snug text-[var(--background)] shadow-lg [overflow-wrap:anywhere] ${position ? "opacity-100" : "opacity-0"}`}
    >
      {shortcut ? (
        <span className="flex items-center gap-2">
          <span>{label}</span>
          <kbd className="inline-flex items-center gap-0.5 font-sans text-[11px] font-normal tracking-wide opacity-60">
            {shortcutKeys(shortcut).map((key) => (
              <span key={key}>{key}</span>
            ))}
          </kbd>
        </span>
      ) : (
        <span className="block">{label}</span>
      )}
      {description ? (
        <span className="mt-0.5 block font-normal opacity-80">
          {description}
        </span>
      ) : null}
    </span>,
    ownerDocument.body,
  );
}
