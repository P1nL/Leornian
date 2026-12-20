"use client";

import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";

const Dock = createContext<{
  visible: boolean;
  slot: HTMLDivElement | null;
  attach: (slot: HTMLDivElement | null) => void;
  active: boolean;
  setActive: (active: boolean) => void;
} | null>(null);

export const useNoteDock = () => useContext(Dock);
export const NoteAnswerHost = createContext<HTMLDivElement | null>(null);

export function NoteDock({ visible, children }: { visible: boolean; children: ReactNode }) {
  const [slot, attach] = useState<HTMLDivElement | null>(null);
  const [active, setActive] = useState(false);
  return <Dock.Provider value={{ visible, slot, attach, active, setActive }}>{children}</Dock.Provider>;
}

export function useNoteInputSlot() {
  const dock = useNoteDock();
  const slot = dock?.visible ? dock.slot : null;
  const setActive = dock?.setActive;
  useLayoutEffect(() => {
    if (!slot || !setActive) return;
    setActive(true);
    return () => setActive(false);
  }, [slot, setActive]);
  return slot;
}

export function ComposerSlot({ children }: { children: ReactNode }) {
  const dock = useNoteDock();
  return <>
    <div ref={dock?.attach} className="relative z-20 mx-auto w-full min-w-0 max-w-[960px] shrink-0 px-6 pb-5 pt-1 empty:hidden" />
    <div hidden={dock?.active} className={dock?.active ? "hidden" : "contents"}>{children}</div>
  </>;
}
