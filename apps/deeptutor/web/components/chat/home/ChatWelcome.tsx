"use client";

import { createContext, useCallback, useContext } from "react";
import { PaneSliding } from "@/leornian/SlidingPane";
import { WelcomeOwl } from "@/leornian/WelcomeOwl";

export const WelcomeSlot = createContext<((slot: HTMLDivElement | null, sliding: boolean) => void) | null>(null);

export function WelcomeMark() {
  return <div className="flex h-full items-center justify-center gap-[16px]">
    <WelcomeOwl />
    <h1 className="w-[224px] min-w-0">
      <span className="sr-only">Leornian</span>
      <span
        aria-hidden="true"
        className="block aspect-[633/121] bg-[#0717f8] dark:bg-[#d8f837]"
        style={{ mask: 'url("/brand/leornian-wordmark.svg") center / contain no-repeat' }}
      />
    </h1>
  </div>;
}

export default function ChatWelcome() {
  const register = useContext(WelcomeSlot);
  const sliding = useContext(PaneSliding);
  const attach = useCallback((node: HTMLDivElement | null) => register?.(node, sliding), [register, sliding]);
  return (
    <div className="flex w-full flex-1 min-h-0 items-end justify-center overflow-hidden pb-14 px-6">
      <div ref={attach} data-chat-welcome="" className="h-[60px] w-full max-w-[960px]">
        {!register && <WelcomeMark />}
      </div>
    </div>
  );
}
