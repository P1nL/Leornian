"use client";

import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { getSession } from "@/lib/session-api";
import { buildVisiblePath } from "@/lib/message-branches";
import type { NoteThreadView } from "@/features/notes/model/threads";
import { slideEase } from "./slide";

export const NoteSelection = createContext("");

export function selectionPrefix(quote: string) {
  return quote ? `> ${quote.replace(/\n+/g, "\n> ")}\n\n` : "";
}

export function useNoteQuestion(content: string, first: boolean) {
  const quote = useContext(NoteSelection);
  const prefix = first ? selectionPrefix(quote) : "";
  if (!prefix || !content.startsWith(prefix)) return { text: content, prefix: "", quote: "" };
  return { text: content.slice(prefix.length), prefix, quote };
}

export function notePanelTitle(title: string, quote: string, firstQuestion = "") {
  if (!quote) return title;
  const prefix = selectionPrefix(quote);
  const question = firstQuestion.startsWith(prefix) ? firstQuestion.slice(prefix.length).trim() : "";
  const flatten = (text: string) => text.replace(/(^|\s)> /g, "$1").replace(/\s+/g, " ").trim();
  const passage = flatten(quote);
  const label = flatten(title);
  if (!label || passage.startsWith(label.replace(/(?:…|\.\.\.)$/, ""))) return question;
  if (label.startsWith(`${passage} `)) return question || label.slice(passage.length).trim();
  return title;
}

type Preview = { version: string; request: Promise<string>; question?: string };
const PreviewCache = createContext<Map<string, Preview> | null>(null);

export function NotePreviewScope({ children }: { children: ReactNode }) {
  const [cache] = useState(() => new Map<string, Preview>());
  return <PreviewCache.Provider value={cache}>{children}</PreviewCache.Provider>;
}

async function fetchQuestion(id: string, prefix: string) {
  const session = await getSession(id);
  const path = buildVisiblePath(session.messages.map(message => ({
    ...message, parentMessageId: message.parent_message_id,
  })), session.preferences?.selected_branches ?? {});
  const text = path.messages.find(message => message.role === "user")?.content ?? "";
  return text.startsWith(prefix) ? text.slice(prefix.length) : text;
}

export function NoteHistoryTitle({ thread }: { thread: NoteThreadView }) {
  const title = notePanelTitle(thread.label, thread.quote, thread.last_message);
  return title ? <strong>{title}</strong> : <NotePreviewTitle thread={thread} />;
}

export function NotePreviewTitle({ thread }: { thread: NoteThreadView }) {
  const { t } = useTranslation();
  const cache = useContext(PreviewCache);
  const { session_id: id, quote, updated_at: updated } = thread;
  const prefix = selectionPrefix(quote);
  const immediate = prefix && thread.last_message?.startsWith(prefix) ? thread.last_message.slice(prefix.length) : "";
  const version = JSON.stringify([id, updated, quote]);
  const [result, setResult] = useState<{ version: string; question: string }>();
  const entry = cache?.get(id);
  const question = result?.version === version ? result.question : entry?.version === version ? entry.question : undefined;
  useEffect(() => {
    if (!prefix || immediate) return;
    const cached = cache?.get(id);
    if (cached?.version === version && cached.question !== undefined) return;
    const preview: Preview = cached?.version === version ? cached : { version, request: fetchQuestion(id, prefix) };
    cache?.set(id, preview);
    let active = true;
    void preview.request.then(text => {
      preview.question = text;
      if (active) setResult({ version, question: text });
    }, () => {
      if (cache?.get(id) === preview) cache.delete(id);
      if (active) setResult({ version, question: "" });
    });
    return () => { active = false; };
  }, [cache, id, version, prefix, immediate]);
  const fallback = notePanelTitle(thread.title, quote);
  return <strong>{quote ? immediate || question || fallback || (question === undefined ? "…" : t("Open conversation")) : thread.label}</strong>;
}

export function useBubbleExpansion(editing: boolean) {
  const row = useRef<HTMLDivElement>(null);
  const previous = useRef<DOMRect | undefined>(undefined);
  function measure() {
    previous.current = row.current?.querySelector(editing ? "[data-message-edit]" : "[data-turn-bubble]")?.getBoundingClientRect();
  }
  useLayoutEffect(() => {
    const target = row.current?.querySelector<HTMLElement>(editing ? "[data-message-edit]" : "[data-turn-bubble]");
    const from = previous.current;
    previous.current = undefined;
    if (!target || !from?.width || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const to = target.getBoundingClientRect();
    const animation = target.animate([
      { width: `${from.width}px`, height: `${from.height}px`, overflow: "clip" },
      { width: `${to.width}px`, height: `${to.height}px`, overflow: "clip" },
    ], { duration: editing ? 220 : 180, easing: slideEase });
    return () => animation.cancel();
  }, [editing]);
  return { row, measure };
}
