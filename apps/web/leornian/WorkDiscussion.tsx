"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { ChatStateAdapterProvider, useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { ChatMessageList } from "@/features/chat/messages/ChatMessageList";
import { hasPendingAskUser } from "@/lib/ask-user-state";
import { setupWrite } from "./first-run-client";
import { useWorkDock, type WorkBar } from "./WorkSurface";
import styles from "./WorkSurface.module.css";

type Schema = components["schemas"];
export type WorkReference = Schema["WorkContext"];
type Discussion = Schema["WorkDiscussion"];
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
  return JSON.stringify([target.work_id, target.plan_id, target.plan_revision, target.node_key,
    target.path, target.selection?.start_offset, target.selection && target.revision,
    target.selection && Array.from(target.selection.before_text).length]);
}

function WorkMessages({ target, freeze, work, setBar, clear, prepare, refresh, propose, zh,
  history, choose, current }: Props & {
  target: WorkReference;
  freeze: (target?: WorkReference) => void;
  history?: Discussion;
  choose: (item?: Discussion | "whole") => void;
}) {
  const dock = useWorkDock();
  const {
    state, loadSession, sendMessage, submitUserReply, regenerateLastMessage, cancelStreamingTurn,
    loadMessageTrace, switchBranch,
  } = useChatStateAdapter();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [browsing, browse] = useState(false);
  const [related, setRelated] = useState<Discussion[]>([]);
  const toggleDiscussions = useCallback(() => browse(value => !value), []);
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
        link: reference.plan_id ? {
          plan_id: reference.plan_id, plan_revision: reference.plan_revision, node_key: reference.node_key,
        } : null,
        path: history?.path ?? reference.path ?? "",
        start_offset: history?.start_offset ?? selection?.start_offset ?? 0,
        selection_length: history?.selection_length ?? Array.from(selection?.before_text ?? "").length,
        revision: history?.revision ?? (selection ? reference.revision : ""),
      });
      if (aborted) return;
      if (history && history.session_id !== thread.session_id) {
        throw Error(zh ? "讨论范围已变化，请重新打开作品。" : "Reopen the work to refresh access.");
      }
      setRelated(thread.related ?? []);
      const saved = sessionStorage.getItem(`work:message:${thread.session_id}`);
      if (!history && saved) setText(saved);
      setId(thread.session_id);
      await loadSession(thread.session_id, { signal: signal.signal });
    })().catch(e => { if (!aborted) setError(String(e)); });
    return () => { aborted = true; signal.abort(); };
  }, [anchor, history, loadSession, work.id, zh]);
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
    if (history) return;
    if (value.trim()) freeze(latest.current);
    else freeze(undefined);
    if (id) {
      if (value) sessionStorage.setItem(`work:message:${id}`, value);
      else sessionStorage.removeItem(`work:message:${id}`);
    }
    setText(value);
  }, [id, freeze, history]);
  const ready = !history && !!id && id === state.sessionId;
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
  const title = history ? `${work.title} › ${history.path} · ${zh ? "历史讨论" : "History"}`
    : target.path ? `${work.title} › ${target.path}` : work.title;
  const quote = target.selection?.before_text;
  useLayoutEffect(() => {
    setBar({
      workId: work.id, sessionId: ready ? id : undefined, title, course: !!target.plan_id,
      browsing, toggleDiscussions, archived: !!history,
      value: text, quote, clearQuote: clear, change, send, cancel: cancelStreamingTurn,
      streaming: state.isStreaming && !waiting, ready: ready && !pending,
    });
  }, [work.id, id, ready, title, target.plan_id, text, quote, clear, change, send,
    cancelStreamingTurn, state.isStreaming, waiting, pending, setBar, history, browsing, toggleDiscussions]);

  if (!messages.length && !error && !browsing && !history) return null;
  const quoteMain = (content: string) => <button type="button"
    className="text-xs text-muted-foreground hover:text-foreground"
    onClick={() => dock?.quoteMain(`「${title}」\n${content.slice(0, 800)}${content.length > 800 ? "…" : ""}`)}>
    {zh ? "引用到主对话" : "Quote in main chat"}
  </button>;
  return <section className={styles.discussion} data-local={!!quote}>
    {browsing && <div className={styles.threadList}>
      <button onClick={() => { browse(false); choose("whole"); }}>{zh ? "整件作品讨论" : "Discuss the entire work"}</button>
      {(current.path || current.selection) && <button onClick={() => choose()}>
        {zh ? "返回当前讨论" : "Current discussion"} · {current.path || work.title}
      </button>}
      {related.map(item => <button key={item.session_id} onClick={() => choose(item)}>
        {item.path || work.title}
        {!!item.selection_length && ` · ${zh ? "选区" : "Selection"} ${item.start_offset! + 1}–${item.start_offset! + item.selection_length}`}
      </button>)}
    </div>}
    {history && <button onClick={() => choose()}>{zh ? "返回当前讨论" : "Current discussion"}</button>}
    {!!messages.length && <button type="button" onClick={() => setCollapsed(!collapsed)} aria-expanded={!collapsed}>
      Leo {collapsed ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
    </button>}
    {error && <p role="alert" className={styles.error}>{error}</p>}
    <div hidden={collapsed} ref={list} className={styles.messages} onScroll={ev => {
      const viewport = ev.currentTarget;
      follow.current = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 72;
    }}>
      {history ? messages.map(message => <div key={message.id} className="py-2">
        <p className="text-xs text-muted-foreground">{message.role === "user" ? zh ? "你" : "You" : "Leo"}</p>
        <p className="whitespace-pre-wrap break-words">{message.content}</p>
        {message.role === "assistant" && message.content && quoteMain(message.content)}
      </div>) : <ChatMessageList messages={messages} isStreaming={state.isStreaming} sessionId={state.sessionId}
        language={state.language} onCopyAssistantMessage={content => navigator.clipboard.writeText(content)}
        onRegenerateMessage={() => void send("", true)} onSubmitUserReply={submitUserReply}
        selectedBranches={state.selectedBranches} onSwitchBranch={switchBranch} showModeBadge={false}
        onLoadMessageTrace={messageId => loadMessageTrace(id, messageId)}
        compactActions assistantActions={message => message.content
          ? <>
            {quote && propose && <button type="button" className="text-xs text-muted-foreground hover:text-foreground"
              onClick={() => {
                const code = message.content.match(/```[^\n]*\n([\s\S]*?)\n```/);
                propose(target, code?.[1] ?? message.content);
              }}>{zh ? "对比选区" : "Compare with selection"}</button>}
            {quoteMain(message.content)}
          </>
          : null} />}
    </div>
  </section>;
}

export default function WorkDiscussion(props: Props) {
  const [pinned, setPinned] = useState<WorkReference>();
  const [view, setView] = useState<Discussion | "whole">();
  const history = view && view !== "whole" ? view : undefined;
  const target = view
    ? { ...props.current, path: undefined, selection: undefined, revision: undefined }
    : pinned ?? props.current;
  const reset = props.clear;
  const clear = useCallback(() => { setPinned(undefined); setView(undefined); reset(); }, [reset]);
  const key = history?.session_id ?? threadKey(target);
  return <ChatStateAdapterProvider key={key} noteScope={`works:${key}`}>
    <WorkMessages {...props} clear={clear} target={target} freeze={setPinned} history={history}
      choose={setView} />
  </ChatStateAdapterProvider>;
}
