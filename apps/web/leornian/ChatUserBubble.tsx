import type { ReactNode } from "react";
import { LearningText } from "@/components/common/LearningText";
import { CONVERSATION_BODY_SIZE } from "./conversation-typography";

export function ChatUserBubble({ children }: { children: ReactNode }) {
  return (
    <div
      data-turn-bubble="true"
      className="rounded-2xl bg-[var(--secondary)] px-4 py-2.5 leading-relaxed text-[var(--foreground)] shadow-sm"
    >
      {children}
    </div>
  );
}

export function ChatUserText({ children }: { children: string }) {
  return <div dir="auto" className="whitespace-pre-wrap"><LearningText size={CONVERSATION_BODY_SIZE}>{children}</LearningText></div>;
}
