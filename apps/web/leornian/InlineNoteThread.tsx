"use client";

import { useContext, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { NotebookPen, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ChatStateAdapterProvider, useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { useInlineViewer } from "./InlineViewer";
import { NoteAnswerHost, useNoteInputSlot } from "./NoteDock";

export function NoteSession({ docId, children }: { docId: string; children: ReactNode }) {
  const [host] = useState(() => {
    const element = document.createElement("div");
    element.contentEditable = "false";
    return element;
  });
  return <ChatStateAdapterProvider noteScope={docId}>
    <NoteAnswerHost.Provider value={host}><NoteDemoSurface>{children}</NoteDemoSurface></NoteAnswerHost.Provider>
  </ChatStateAdapterProvider>;
}

function NoteDemoSurface({ children }: { children: ReactNode }) {
  const { state } = useChatStateAdapter();
  const [active, select] = useState<string | null>(null);
  const { viewer } = useInlineViewer(state.sessionId, !!active, () => {}, active, select);
  return <>
    <div className={viewer ? "hidden" : "contents"} inert={!!viewer}>{children}</div>
    {viewer?.content}
  </>;
}

export function InlineNoteThread({ composer, quote, children, onClose }: {
  composer: ReactNode; quote: string; children: ReactNode; onClose: () => void;
}) {
  const slot = useNoteInputSlot();
  const host = useContext(NoteAnswerHost);
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  if (!slot || !host) return null;
  return <>
    {createPortal(<div style={{ pointerEvents: "auto" }}
      className="min-w-0 rounded-[26px] border border-[var(--border)] bg-[var(--card)] focus-within:border-[var(--muted-foreground)]/50 [&_.dt-note-composer]:border-0 [&_.dt-note-composer]:bg-transparent [&_.dt-note-composer]:shadow-none">
      <div className="mx-4 flex items-center gap-2 border-b border-[var(--border)] py-2 text-xs text-muted-foreground">
        <NotebookPen size={14} className="shrink-0 text-[var(--primary)]" />
        <span className="shrink-0 font-medium text-foreground">{zh ? "笔记" : "Note"}</span>
        <span className="min-w-0 flex-1 truncate">{quote || t("Empty line")}</span>
        <span className="shrink-0">{zh ? "不计入主对话" : "Separate from chat"}</span>
        <button type="button" className="dt-note-icon-button" aria-label={zh ? "退出笔记提问" : "Exit note question"} onClick={onClose}>
          <X size={15} />
        </button>
      </div>
      {composer}
    </div>, slot)}
    {children && createPortal(<aside className="my-3 min-w-0 border-l-2 border-[var(--primary)] pl-3 text-sm">
      <div className="mb-1 flex items-center justify-between text-xs text-muted-foreground">
        <span>Leo</span>
        <button type="button" className="dt-note-icon-button" aria-label={t("Close")} onClick={onClose}><X size={14} /></button>
      </div>
      {children}
    </aside>, host)}
  </>;
}
