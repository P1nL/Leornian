"use client";

import { createContext, useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { LoadProgress, WaitForContent } from "./LoadProgress";
import { motionQuery, slide } from "./slide";

export { shelfEase } from "./slide";

export const PaneSliding = createContext(false);

export function ShelfModule({ children }: { children: ReactNode }) {
  return <div data-shelf-module className="flow-root">{children}</div>;
}

type Pane = {
  paneKey: string; order?: number; enabled?: boolean;
  id?: string; labelledBy?: string; children: ReactNode; waitLabel?: string;
};

export function SlidingPane(props: Pane) {
  const { paneKey, order = 0, enabled = true } = props;
  const current = useRef<HTMLDivElement>(null);
  const leaving = useRef<HTMLDivElement>(null);
  const previous = useRef(props);
  const motion = useRef<ReturnType<typeof slide> | null>(null);
  const holds = useRef(0);
  const [waiting, setWaiting] = useState(false);
  const hold = useCallback(() => {
    holds.current++;
    setWaiting(true);
    return () => setWaiting(--holds.current > 0);
  }, []);
  const [pair, setPair] = useState<{ key: string; exit?: Pane; direction: number }>({ key: paneKey, direction: 1 });
  if (pair.key !== paneKey) {
    const direction = pair.exit?.paneKey === paneKey ? -pair.direction : order >= (previous.current.order ?? 0) ? 1 : -1;
    const continueSlide = pair.exit && pair.exit.paneKey !== paneKey && direction === pair.direction;
    const exit = waiting ? pair.exit?.paneKey === paneKey ? undefined : pair.exit
      : continueSlide ? pair.exit : previous.current;
    setPair({ key: paneKey, direction, exit: enabled ? exit : undefined });
  }

  useLayoutEffect(() => { previous.current = props; });
  useLayoutEffect(() => {
    if (leaving.current) leaving.current.inert = true;
    if (current.current) current.current.inert = waiting && !!pair.exit;
  }, [pair, waiting]);
  useLayoutEffect(() => {
    if ((holds.current || waiting) && pair.exit && enabled) {
      motion.current?.cancel();
      motion.current = null;
      return;
    }
    const preference = window.matchMedia(motionQuery);
    const stop = () => {
      motion.current?.cancel();
      motion.current = null;
      setPair(value => value.exit ? { ...value, exit: undefined } : value);
    };
    if (!pair.exit) {
      motion.current?.cancel();
      motion.current = null;
      return;
    }
    if (!enabled || preference.matches || !current.current?.animate || !leaving.current) {
      stop();
      return;
    }
    const running = motion.current;
    const remaining = running?.remaining() ?? 1;
    const reverse = running && running.direction !== pair.direction;
    running?.cancel();
    motion.current = slide(current.current, leaving.current, pair.direction, reverse ? 1 - remaining : remaining,
      !!running && !reverse, () => {
        motion.current = null;
        setPair(value => ({ ...value, exit: undefined }));
      });
    preference.addEventListener("change", stop);
    return () => preference.removeEventListener("change", stop);
  }, [pair, enabled, waiting]);
  useLayoutEffect(() => () => motion.current?.cancel(), []);

  function renderPane(pane: Pane, present: boolean) {
    const preparing = present && waiting && !!pair.exit;
    return <div key={pane.paneKey} ref={present ? current : leaving}
      data-sliding-pane={pane.paneKey} data-pane-current={present}
      data-pane-preparing={preparing || undefined}
      style={preparing ? { visibility: "hidden" } : undefined}
      id={pane.id} role={pane.labelledBy ? "tabpanel" : undefined} aria-labelledby={pane.labelledBy}
      aria-hidden={present && !preparing ? undefined : true} inert={!present || preparing}
      className={`absolute inset-0 min-h-0 min-w-0 ${present ? "z-[1]" : "pointer-events-none"}`}
    ><WaitForContent.Provider value={present && pair.exit && pane.waitLabel ? hold : null}>
      <PaneSliding.Provider value={!!pair.exit && !waiting}>{pane.children}</PaneSliding.Provider>
    </WaitForContent.Provider></div>;
  }
  return <>{pair.exit && renderPane(pair.exit, false)}{renderPane(props, true)}
    {pair.exit && waiting && props.waitLabel && <LoadProgress overlay label={props.waitLabel} />}</>;
}
