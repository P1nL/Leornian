"use client";

import {
  cloneElement,
  isValidElement,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactElement,
} from "react";
import type { TooltipSide } from "./tooltip-position";
import type { Shortcut } from "@/lib/shortcuts";

const activeHints = new WeakMap<Document, () => void>();
const loadTooltipLayer = () => import("./TooltipLayer");
const TooltipLayer = lazy(loadTooltipLayer);

function isNestedControl(target: EventTarget): boolean {
  return target instanceof Element &&
    Boolean(target.closest("button, a, input, select, textarea"));
}

export interface TooltipProps {
  label: string;
  description?: string;
  children: ReactElement<{ "aria-describedby"?: string }>;
  /** Choose a semantic wrapper when a span cannot contain the trigger. */
  as?: "span" | "div" | "li";
  className?: string;
  side?: TooltipSide;
  delay?: number;
  /** Suppress a tooltip while its trigger owns an open popover or menu. */
  suppressed?: boolean;
  /** Keys that trigger the same action, printed after the label. */
  shortcut?: Shortcut;
}

export function Tooltip({
  label,
  description,
  children,
  as: Wrapper = "span",
  className,
  side = "bottom",
  delay = 350,
  suppressed = false,
  shortcut,
}: TooltipProps) {
  const id = useId();
  const wrapperRef = useRef<HTMLElement>(null);
  const setWrapperRef = useCallback((node: HTMLElement | null) => {
    wrapperRef.current = node;
  }, []);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hoverRef = useRef(false);
  const keyboardFocusRef = useRef(false);
  const pointerFocusRef = useRef(false);

  const [visibleIn, setVisibleIn] = useState<Document | null>(null);
  const [layerMounted, setLayerMounted] = useState(false);
  const renderedVisible = visibleIn !== null && !suppressed;
  const markLayerMounted = useCallback(() => setLayerMounted(true), []);

  const clearTimer = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
  }, []);
  const hide = useCallback(() => {
    clearTimer();

    setVisibleIn(null);
  }, [clearTimer]);
  const show = useCallback(
    (immediate: boolean) => {
      clearTimer();
      const ownerDocument = wrapperRef.current?.ownerDocument;
      if (suppressed || !ownerDocument) return;
      void loadTooltipLayer();
      if (immediate) setVisibleIn(ownerDocument);
      else timerRef.current = setTimeout(() => setVisibleIn(ownerDocument), delay);
    },
    [clearTimer, delay, suppressed],
  );

  useEffect(() => {
    if (!suppressed) return;
    const timeout = window.setTimeout(hide, 0);
    return () => window.clearTimeout(timeout);
  }, [hide, suppressed]);
  useEffect(() => clearTimer, [clearTimer]);

  useEffect(() => {
    if (!renderedVisible || !visibleIn) return;
    activeHints.get(visibleIn)?.();
    activeHints.set(visibleIn, hide);
    const dismissOutside = (event: PointerEvent) => {
      if (!wrapperRef.current?.contains(event.target as Node)) hide();
    };
    const dismissKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide();
    };
    const view = visibleIn.defaultView;
    visibleIn.addEventListener("pointerdown", dismissOutside, true);
    visibleIn.addEventListener("keydown", dismissKey, true);
    view?.addEventListener("scroll", hide, true);
    view?.addEventListener("blur", hide);
    return () => {
      if (activeHints.get(visibleIn) === hide) activeHints.delete(visibleIn);
      visibleIn.removeEventListener("pointerdown", dismissOutside, true);
      visibleIn.removeEventListener("keydown", dismissKey, true);
      view?.removeEventListener("scroll", hide, true);
      view?.removeEventListener("blur", hide);
    };
  }, [hide, renderedVisible, visibleIn]);

  if (!isValidElement(children)) return children;
  const describedBy = [children.props["aria-describedby"], id]
    .filter(Boolean)
    .join(" ");
  const tooltipText = description ? `${label}. ${description}` : label;

  return (
    <Wrapper
      ref={setWrapperRef}
      className={Wrapper === "span" ? `inline-flex ${className ?? ""}` : className}
      onPointerEnter={(event) => {
        if (event.pointerType === "touch" || event.buttons) return;
        if (Wrapper === "li" && isNestedControl(event.target)) return;
        hoverRef.current = true;
        keyboardFocusRef.current = false;
        show(false);
      }}
      onPointerOverCapture={(event) => {
        if (Wrapper !== "li" || !isNestedControl(event.target)) return;
        hoverRef.current = false;
        hide();
      }}
      onPointerLeave={(event) => {
        if (event.pointerType === "touch") return;
        hoverRef.current = false;
        if (!keyboardFocusRef.current) hide();
      }}
      onPointerCancel={() => {
        pointerFocusRef.current = false;
        hide();
      }}
      onPointerDownCapture={(event) => {
        pointerFocusRef.current = true;
        if (Wrapper === "li" && isNestedControl(event.target)) {
          hide();
          return;
        }
        if (event.pointerType !== "touch") {
          keyboardFocusRef.current = false;
          hide();
          return;
        }
        if (renderedVisible) hide();
        else {
          show(true);
          timerRef.current = setTimeout(hide, 3000);
        }
      }}
      onPointerUp={() => {
        queueMicrotask(() => {
          pointerFocusRef.current = false;
        });
      }}
      onFocusCapture={(event) => {
        if (Wrapper === "li" && isNestedControl(event.target)) {
          hide();
          return;
        }
        if (pointerFocusRef.current || event.target.matches(":focus:not(:focus-visible)")) return;
        keyboardFocusRef.current = true;
        show(true);
      }}
      onBlurCapture={(event) => {
        if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
        keyboardFocusRef.current = false;
        if (!hoverRef.current) hide();
      }}
      onKeyDown={(event) => {
        if (["Escape", "Enter", " "].includes(event.key)) hide();
      }}
    >
      {cloneElement(children, { "aria-describedby": describedBy })}
      {!renderedVisible || !layerMounted ? (
        <span id={id} role="tooltip" className="sr-only">
          {tooltipText}
        </span>
      ) : null}
      {renderedVisible && visibleIn
        ? (
            <Suspense fallback={null}>
              <TooltipLayer
                anchorRef={wrapperRef}
                ownerDocument={visibleIn}
                id={id}
                label={label}
                description={description}
                shortcut={shortcut}
                side={side}
                onMount={markLayerMounted}
              />
            </Suspense>
          )
        : null}
    </Wrapper>
  );
}

export { placeTooltip, type TooltipSide } from "./tooltip-position";

export default Tooltip;
