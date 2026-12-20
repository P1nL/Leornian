"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { ReplyContext } from "./InlineReply";

type Companion = {
  surface: "reading" | "note";
  owner: string;
  prefill: (text: string) => void;
};

const CompanionContext = createContext<Companion | null>(null);

export function CompanionReplies({ surface, owner, prefill, children }: Companion & { children: ReactNode }) {
  const value = useMemo(() => ({ surface, owner, prefill }), [surface, owner, prefill]);
  return <CompanionContext.Provider value={value}>{children}</CompanionContext.Provider>;
}

export function useCompanionReply(reply?: ReplyContext): ReplyContext | undefined {
  const companion = useContext(CompanionContext);
  if (!companion || !reply) return reply;
  return {
    scope: `${companion.surface}:${companion.owner}:${reply.scope}`,
    surface: companion.surface, sessionId: reply.sessionId, prefill: companion.prefill,
  };
}
