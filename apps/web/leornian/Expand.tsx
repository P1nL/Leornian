"use client";

import { forwardRef, useCallback, useLayoutEffect, useRef, useState, type ComponentPropsWithoutRef, type ReactNode } from "react";

type ExitMode = "flow" | "popup";

function useExpansion(open: boolean, mode: ExitMode) {
  const root = useRef<HTMLDivElement>(null);
  const [rendered, setRendered] = useState(open);
  if (open && !rendered) setRendered(true);

  useLayoutEffect(() => {
    const node = root.current;
    node?.toggleAttribute("inert", !open);
    if (open || !rendered) return;
    const animations = node?.getAnimations?.().filter(animation =>
      "transitionProperty" in animation &&
      animation.transitionProperty === (mode === "flow" ? "grid-template-rows" : "opacity"),
    ) ?? [];
    if (!animations.length) {
      setRendered(false);
      return;
    }
    let interrupted = false;
    void Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
      if (!interrupted) setRendered(false);
    });
    return () => { interrupted = true; };
  }, [mode, open, rendered]);

  return { root, rendered };
}

export function Expand({ open, children, className, ...props }: Omit<ComponentPropsWithoutRef<"div">, "children"> & {
  open: boolean;
  children: ReactNode | (() => ReactNode);
}) {
  const { root, rendered } = useExpansion(open, "flow");
  return (
    <div {...props} ref={root} data-expand-state={open ? "open" : "closed"}
      aria-hidden={open ? props["aria-hidden"] : true}>
      <div data-expand-clip>
        <div className={className}>{rendered ? typeof children === "function" ? children() : children : null}</div>
      </div>
    </div>
  );
}

export const Popup = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<"div"> & {
  open: boolean;
  enterFrom?: "up" | "down" | "side";
}>(function Popup({ open, enterFrom, children, ...props }, ref) {
  const { root, rendered } = useExpansion(open, "popup");
  const attach = useCallback((node: HTMLDivElement | null) => {
    root.current = node;
    if (typeof ref === "function") return ref(node);
    if (ref) ref.current = node;
  }, [ref, root]);

  if (!rendered) return null;
  return (
    <div {...props} ref={attach} data-popup-state={open ? "open" : "closed"} data-popup-motion={enterFrom ?? ""}
      aria-hidden={open ? props["aria-hidden"] : true}>
      {children}
    </div>
  );
});
