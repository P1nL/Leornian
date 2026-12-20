"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { ChatStateAdapterProvider, useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import { hasPendingAskUser } from "@/lib/ask-user-state";
import { setupWrite } from "./first-run-client";
import type { WorkBar } from "./WorkSurface";
import styles from "./WorkSurface.module.css";

type Schema = components["schemas"];
export type WorkReference = Schema["WorkContext"];
type Props = {
  work: Schema["WorkSummary"];
  current: WorkReference;
  zh: boolean;
  setBar: (bar?: WorkBar) => void;
  clear: () => void;
  refresh: () => void;
  prepare: (target: WorkReference) => Promise<WorkReference>;
  propose?: (target: WorkReference, replacement: string) => void;
};

function threadKey(target: WorkReference) {
  return JSON.stringify([target.work_id, target.path, target.selection?.start_offset,
    target.selection?.before_text.length, target.selection && target.revision]);
}

function WorkMessages({ target, freeze, work, setBar, clear, prepare, refresh, propose, zh }: Props & {
  target: WorkReference;
  freeze: (target?: WorkReference) => void;
}) {
  const {
    state, loadSession, sendMessage, submitUserReply, regenerateLastMessage, cancelStreamingTurn,
    loadMessageTrace, switchBranch,
  } = useChatStateAdapter();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [id, setId] = useState("");
  const messages = state.messages;
  const last = messages[messages.length - 1];
  const waiting = hasPendingAskUser(last?.events);
  const [text, setText] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const latest = useRef(target);
  useLayoutEffect(() => { latest.current = target; }, [target]);
  const anchor = threadKey(target);
  const started = useRef(false);
  const busy = useRef(false);

  useEffect(() => {
    let aborted = false;
    const reference = latest.current;
    const selection = reference.selection;
    const signal = new AbortController();
    (async () => {
      const thread = await setupWrite<Schema["WorkThread"]>(`v1/works/${work.id}/threads`, "POST", {
        path: reference.path ?? "", start_offset: selection?.start_offset ?? 0,
        selection_length: Array.from(selection?.before_text ?? "").length,
        revision: selection ? reference.revision : "",
      });
      if (aborted) return;
      const saved = sessionStorage.getItem(`work:message:${thread.session_id}`);
      if (saved) setText(saved);
      setId(thread.session_id);
      await loadSession(thread.session_id, { signal: signal.signal });
    })().catch(e => { if (!aborted) setError(String(e)); });
    return () => { aborted = true; signal.abort(); };
  }, [anchor, loadSession, work.id]);
  useEffect(() => {
    if (state.isStreaming) started.current = true;
    else if (started.current) {
      started.current = false;
      refresh();
    }
  }, [state.isStreaming, refresh]);
  useLayoutEffect(() => {
    if (list.current && follow.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages, collapsed]);
  const change = useCallback((value: string) => {
    if (value.trim()) freeze(latest.current);
    else freeze(undefined);
    if (id) {
      if (value) sessionStorage.setItem(`work:message:${id}`, value);
      else sessionStorage.removeItem(`work:message:${id}`);
    }
    setText(value);
  }, [id, freeze]);
  const ready = !!id && id === state.sessionId;
  const send = useCallback(async (value: string, regenerate = false) => {
    if (!ready || busy.current || (state.isStreaming && !waiting)) return;
    setPending(true);
    busy.current = true;
    setError("");
    setCollapsed(false);
    follow.current = true;
    try {
      if (waiting) {
        if (await submitUserReply(value)) change("");
        return;
      }
      const context = await prepare(latest.current);
      const response = await fetch(`/leornian/v1/collaboration/context/${encodeURIComponent(id)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(context),
      });
      if (!response.ok) throw Error((await response.json()).message || String(response.status));
      if (regenerate) regenerateLastMessage();
      else {
        const accepted = await Promise.resolve<unknown>(sendMessage(value));
        if (accepted !== false) change("");
      }
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { busy.current = false; setPending(false); }
  }, [ready, state.isStreaming, waiting, prepare, id, regenerateLastMessage, sendMessage, submitUserReply, change]);
  const title = target.path ? `${work.title} › ${target.path}` : work.title;
  const quote = target.selection?.before_text;
  useLayoutEffect(() => {
    setBar({
      workId: work.id, sessionId: ready ? id : undefined, title, course: !!target.plan_id,
      value: text, quote, clearQuote: clear, change, send, cancel: cancelStreamingTurn,
      streaming: state.isStreaming && !waiting, ready: ready && !pending,
    });
  }, [work.id, id, ready, title, target.plan_id, text, quote, clear, change, send,
    cancelStreamingTurn, state.isStreaming, waiting, pending, setBar]);

  if (!messages.length && !error) return null;
  return <section className={styles.discussion} data-local={!!quote}>
    <button type="button" onClick={() => setCollapsed(!collapsed)} aria-expanded={!collapsed}>
      Leo {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
    </button>
    {error && <p role="alert" className={styles.error}>{error}</p>}
    <div hidden={collapsed} ref={list} className={styles.messages} onScroll={ev => {
      const viewport = ev.currentTarget;
      follow.current = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 72;
    }}>
      <ChatMessageList messages={messages} isStreaming={state.isStreaming} sessionId={state.sessionId}
        language={state.language} onCopyAssistantMessage={content => navigator.clipboard.writeText(content)}
        onRegenerateMessage={() => void send("", true)} onSubmitUserReply={submitUserReply}
        selectedBranches={state.selectedBranches} onSwitchBranch={switchBranch} showModeBadge={false}
        onLoadMessageTrace={messageId => loadMessageTrace(id, messageId)}
        compactActions assistantActions={message => quote && propose && message.content
          ? <button type="button" className="text-xs text-muted-foreground hover:text-foreground"
              onClick={() => {
                const code = message.content.match(/```[^\n]*\n([\s\S]*?)\n```/);
                propose(target, code?.[1] ?? message.content);
              }}>{zh ? "对比选区" : "Compare with selection"}</button>
          : null} />
    </div>
  </section>;
}

export default function WorkDiscussion(props: Props) {
  const [pinned, setPinned] = useState<WorkReference>();
  const target = pinned ?? props.current;
  const reset = props.clear;
  const clear = useCallback(() => { setPinned(undefined); reset(); }, [reset]);
  const key = threadKey(target);
  return <ChatStateAdapterProvider key={key} noteScope={`works:${key}`}>
    <WorkMessages {...props} clear={clear} target={target} freeze={setPinned} />
  </ChatStateAdapterProvider>;
}
