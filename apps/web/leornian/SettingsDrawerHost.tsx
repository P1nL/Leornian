"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { settingsLink } from "./settings-location";
import { FirstRun } from "./FirstRun";
import { WorkbenchPending } from "./PageStage";

const ProductSettings = dynamic(() => import("./ProductSettings"), { ssr: false });

export function SettingsDrawerHost({ children }: { children: ReactNode }) {
  const [href, setHref] = useState<string | null>(null);
  const [shown, setShown] = useState(false);
  const trigger = useRef<HTMLElement>(null);
  const show = useCallback(() => setShown(true), []);
  useLayoutEffect(() => {
    if (shown || !trigger.current) return;
    trigger.current.focus({ preventScroll: true });
    trigger.current = null;
  }, [shown]);
  useEffect(() => {
    if (!href || shown) return;
    const cancel = (event: KeyboardEvent) => { if (event.key === "Escape") setHref(null); };
    window.addEventListener("keydown", cancel);
    return () => window.removeEventListener("keydown", cancel);
  }, [href, shown]);
  return <>
    <div className="contents" inert={shown || undefined} onClickCapture={event => {
      const anchor = settingsLink(event);
      if (!anchor || /^\/settings(?:\/|$)/.test(window.location.pathname)) {
        if (href && !shown) setHref(null);
        return;
      }
      event.preventDefault();
      trigger.current = anchor;
      setHref(anchor.href);
    }}><FirstRun settingsOpen={shown}>{children}</FirstRun></div>
    {href && !shown && <WorkbenchPending overlay />}
    {href && <ProductSettings key={href} href={href} onShow={show} onDismiss={() => {
      setShown(false);
      setHref(null);
    }} />}
  </>;
}
