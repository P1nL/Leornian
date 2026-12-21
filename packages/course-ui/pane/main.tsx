import "regenerator-runtime/runtime.js";
import { Fragment, lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { Expand } from "@/leornian/Expand";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider, QueryObserver } from "@tanstack/react-query";
import { HashRouter, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import { BookOpen, ChevronRight, Folder, Layers } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { nativeRequest, nativeStore } from "../src/native-client.mjs";
import { ReviewDue } from "../src/ReviewDue";
import { materialFileFormat } from "../src/native-material-upload.mjs";
import { readCourseModel, setCourseModel } from "../src/native-intake.mjs";
import { nativeMessages } from "../src/native-messages.mjs";
import { useNative } from "../src/NativeLearning";
import { ArtifactExpansionHost } from "../src/LearningUI";
import {
  NativeLiveReply,
  NativeTeachingRows,
  useTeachingState,
  writeTeachingControl,
  type ReplyConnection,
} from "../src/NativeTeaching";
import { useCourseComposer } from "../src/useCourseComposer";
import { bankSidebarEvent, routeConfirmationEvent, studyEvent, type CourseHistoryPage, type CourseSession, type StudyFrame } from "@/leornian/study-contract";
import { NodeSheet, RouteNodes } from "../src/QuestionBank";
import { useProgressCompletion } from "@/leornian/LoadProgress";
import { bankDirectoryQuery, bankLocation, bankTarget, useBankUpdates } from "../src/question-bank-data";
import NativeModels, { type ModelReadback } from "../src/NativeModels";
import MaterialInbox, { materialInboxQuery } from "./MaterialInbox";
import NativeExecution, { type EnvironmentReadback } from "../src/NativeExecution";
import NativeRouteConfirmation from "../src/NativeRouteConfirmation";
import type { ReplyOutcome } from "../src/reply-types";
import { CourseAssistant, CourseLiveFrame, CoursePendingMessage, CourseReplyParts, CourseUser, OriginalReply } from "./CourseChat";
import { CoursePageReady, CourseSlide } from "./CoursePageReady";
import { Button, EmptyState, InlineAlert } from "./web-ui";
import { ReadPlaceholder } from "./CourseUI";
import { connectHostAppearance, sizeCourseFrame } from "./host-appearance";
import { CourseArtifactDialog } from "./CourseArtifactDialog";
import { courseOutline, courseReplyTurn } from "./course-outline";
import { useCourseReplyUsage } from "./course-reply-usage";
import "./pane.css";
import "./course-tools.css";
import "./course-artifacts.css";
import "@/leornian/expansion-motion.css";
type S = components["schemas"];
type CourseMessage = {
  messageId: string;
  conversationId: string;
  isCreatedByUser: boolean;
  text: string;
  createdAt: string;
  leornianBranchId?: string;
  leornianFocus?: S["TeachingFocus"];
  leornianOutcome?: ReplyOutcome;
  content?: { type: string; think?: string; leornian_steps?: S["ThinkingStep"][] }[];
};
const query = new QueryClient({ defaultOptions: { queries: { retry: false } } });
const StudyTools = lazy(() => import("./StudyTools"));
query.setQueryDefaults(["question-bank"], { cacheTime: Infinity });
query.setQueryDefaults(["material-inbox"], { cacheTime: Infinity });
query.setQueryDefaults(["course-history"], { cacheTime: Infinity });
const readCache = (window.frameElement as StudyFrame | null)?.courseReadCache;
if (readCache) {
  if (readCache.snapshot?.actor.id === readCache.actorId) nativeStore.restoreSnapshot(readCache.snapshot);
  for (const { key, data } of readCache.entries.values()) query.setQueryData(key, data);
}
const readView = () => new URLSearchParams(window.location.search).get("view") || "study";
function observeView(notify: () => void) {
  window.addEventListener("popstate", notify);
  return () => window.removeEventListener("popstate", notify);
}

function subscribeBankSlot(notify: () => void) {
  const frame = window.frameElement;
  frame?.addEventListener(bankSidebarEvent, notify);
  return () => frame?.removeEventListener(bankSidebarEvent, notify);
}

const readBankSlot = () => (window.frameElement as StudyFrame | null)?.bankSidebar;
const coursePlans = (snapshot: S["Snapshot"]) => {
  const goals = new Set(snapshot.goals.map(goal => goal.id));
  return snapshot.plans.filter(plan => goals.has(plan.goal_id));
};

function BankDirectory({ snapshot, hash, open }: { snapshot: S["Snapshot"]; hash: string; open: (hash: string) => void }) {
  const search = hash.split("?")[1] ?? "";
  const target = bankTarget(search);
  const [selection, select] = useState({ plan: target?.planId ?? "", expanded: target?.planId ?? "" });
  const planId = target?.planId ?? "";
  if (selection.plan !== planId) select({ plan: planId, expanded: planId });
  const plans = coursePlans(snapshot);
  return <>
    <div className="dt-navigation-heading"><h2>路线与节点 <span className="dt-navigation-count">{plans.length}</span></h2></div>
    {!plans.length && <p className="dt-navigation-empty">有了学习路线后，就能在这里按节点查看题目。</p>}
    {plans.map(plan => {
      const expanded = selection.expanded === plan.id;
      return <section key={plan.id}>
        <button type="button" className="dt-navigation-row" aria-expanded={expanded}
          onClick={() => select({ plan: planId, expanded: expanded ? "" : plan.id })}>
          <Folder size={16} strokeWidth={1.6} aria-hidden />
          <span className="min-w-0 flex-1 truncate">{(plan.active ?? plan.latest).document.title}</span>
          <ChevronRight size={14} aria-hidden className={`dt-nav-disclosure-caret${expanded ? " rotate-90" : ""}`} />
        </button>
        <Expand open={expanded} data-sidebar-load="">
          <RouteNodes actorId={snapshot.actor.id} plan={plan} target={target} openNode={node => {
            const next = bankLocation("/c/new", search, node);
            open(`#${next.pathname}?${next.search}`);
          }} />
        </Expand>
      </section>;
    })}
  </>;
}

function BankSidebarPortal() {
  const slot = useSyncExternalStore(subscribeBankSlot, readBankSlot);
  const { snapshot, error } = useNative();
  if (!slot) return null;
  return createPortal(snapshot
    ? <BankDirectory key={snapshot.actor.id} snapshot={snapshot} hash={slot.hash} open={slot.open} />
    : error ? <p className="dt-navigation-empty" role="status">暂时无法读取路线。{" "}
      <button type="button" className="underline" onClick={() => void nativeStore.refresh().catch(() => {})}>重新读取</button></p>
      : <ReadPlaceholder label="正在读取路线…" />, slot.element);
}

function Bank({ snapshot }: { snapshot: S["Snapshot"] }) {
  const target = bankTarget(useLocation().search);
  const { connection } = useNative();
  const plan = coursePlans(snapshot).find(item => item.id === target?.planId);
  return <section className="bank-workspace dt-bank" aria-label="节点题包">
    {target && plan ? <NodeSheet key={`${plan.id}:${target.revision}:${target.nodeKey}`}
      snapshot={snapshot} plan={plan} target={target} connected={connection === "已连接"}><CoursePageReady /></NodeSheet>
      : <><CoursePageReady /><EmptyState className="course-empty" icon={<Layers size={20} />}
        title={target ? "这条路线不在当前题库中" : "选择一个学习节点"}
        description="从左栏「题库」展开路线，选择节点查看题包、生成直播和历史回放。" /></>}
  </section>;
}
type LocalTurn = ReturnType<typeof useCourseComposer>["localTurn"];

async function readTurns(id: string, limit: number, signal: AbortSignal) {
  const result: S["Turn"][] = [];
  let before = "";
  do {
    const size = Math.min(100, limit + 1 - result.length);
    const page: S["Turn"][] = await nativeRequest(
      `/v1/conversations/${id}/history?limit=${size}${before ? `&before=${before}` : ""}`,
      { signal },
    );
    result.push(...page);
    before = page.length === size ? page[page.length - 1].id : "";
  } while (before && result.length < limit + 1);
  return { turns: result.slice(0, limit).reverse(), more: result.length > limit };
}

function courseMessages(snapshot: S["Snapshot"], id: string, turns: S["Turn"][], plan?: S["LearningPlan"]): CourseMessage[] {
  return nativeMessages(snapshot, id, plan ? turns.map(turn => courseReplyTurn(turn, plan)) : turns);
}

function materialObserver(actorId: string, conversationId: string): CourseSession["observeMaterial"] {
  return (id, listener, live = true) => {
    const observer = new QueryObserver<S["MaterialPreparationProgress"]>(query, {
      queryKey: ["course-material-progress", actorId, conversationId, id],
      queryFn: async ({ signal }) => {
        const progress = await nativeRequest(`/v1/material-demands/${id}/progress`, { signal });
        if (progress.demand_id !== id) throw Error("资料任务不匹配");
        return progress;
      },
      staleTime: 2500,
      refetchInterval: progress => live && (!progress || !["ready", "cancelled", "idle"].includes(progress.status)) ? 3000 : false,
    });
    const publish = () => {
      const result = observer.getCurrentResult();
      listener({ progress: result.data, unavailable: result.isError });
    };
    const unsubscribe = observer.subscribe(publish);
    publish();
    return unsubscribe;
  };
}

function courseSession(snapshot: S["Snapshot"], id: string, observeMaterial: CourseSession["observeMaterial"], plan?: S["LearningPlan"]): CourseSession {
  const recentTurns = snapshot.turns.find(page => page.conversation_id === id)?.turns;
  const materialTurn = recentTurns?.findLast(turn => turn.material_demand_id);
  const runIds = new Set(snapshot.runs.filter(run => run.conversation_id === id).map(run => run.id));
  const counts = new Map<string, number>();
  for (const activity of snapshot.tool_activities) {
    if (runIds.has(activity.run_id))
      counts.set(activity.name, (counts.get(activity.name) ?? 0) + 1);
  }
  return {
    actorId: snapshot.actor.id,
    materialDemandId: materialTurn?.material_demand_id ?? undefined,
    observeMaterial,
    canSave: !!recentTurns?.some(turn => turn.purpose !== "item_supply"),
    async readTranscript(signal) {
      const { turns } = await readTurns(id, Infinity, signal);
      return courseMessages(snapshot, id, turns, plan).flatMap(message => message.text.trim() ? [{
        role: message.isCreatedByUser ? "user" : "assistant",
        content: message.text,
      }] : []);
    },
    tools: Array.from(counts, ([name, count]) => ({ name, count }))
      .sort((first, second) => second.count - first.count || first.name.localeCompare(second.name)),
  };
}

type CourseAttachments = ReturnType<typeof useCourseComposer>["attachments"];

function Messages({ id, snapshot, plan, connectionInterrupted, replyConnection, localTurn, attachments }: {
  id: string; snapshot: S["Snapshot"]; connectionInterrupted: boolean; replyConnection?: ReplyConnection;
  localTurn: LocalTurn; plan?: S["LearningPlan"]; attachments: CourseAttachments;
}) {
  const { actor: { id: actorId }, cursor } = snapshot;
  const origin = snapshot.conversations.find(course => course.id === id)?.origin;
  const historyKey = ["course-history", actorId, id];
  const cached = query.getQueryData<CourseHistoryPage>(historyKey);
  const [history, setHistory] = useState(cached),
    [limit, setLimit] = useState(cached?.limit ?? 30),
    [error, setError] = useState("");
  const { turns = [], more = false } = history ?? {};
  const replyUsage = useCourseReplyUsage(snapshot, id, turns.length > 0);
  useEffect(() => {
    if (cached?.cursor === cursor && cached.limit === limit) return;
    const c = new AbortController();
    void readTurns(id, limit, c.signal).then(result => {
      if (!c.signal.aborted) {
        const page = { ...result, cursor, limit };
        query.setQueryData(historyKey, page);
        setHistory(page);
        setError("");
      }
    }).catch(() => {
      if (!c.signal.aborted) setError("暂时无法读取对话记录。");
    });
    return () => c.abort();
  }, [actorId, id, cursor, limit]);
  const recentTurn = localTurn
    ? snapshot.turns.find(page => page.conversation_id === id)?.turns.find(turn => localTurn.turnId
      ? turn.id === localTurn.turnId
      : !localTurn.previousTurns.has(turn.id) && !turn.teaching_intent_id && turn.user_text === localTurn.text)
    : undefined;
  const historyHasTurn = turns.some(turn => turn.id === (localTurn?.turnId ?? recentTurn?.id));
  const transcriptTurns = recentTurn && !historyHasTurn ? [...turns, recentTurn] : turns;
  const rows: { message: CourseMessage }[] = courseMessages(snapshot, id, transcriptTurns, plan)
    .map((message) => ({ message }));
  const params = new URLSearchParams(useLocation().search);
  const selectedTurn = params.get("turn");
  const { displaySession, teaching } = useTeachingState(id);
  const needsFocus = plan?.active && params.get("stage") !== "planning" && !displaySession;
  const waitingForFocus = needsFocus && (!teaching || teaching.loading);
  useEffect(() => {
    if (waitingForFocus || !selectedTurn || !/^[0-9a-f-]{36}$/i.test(selectedTurn) || !turns.length) return;
    const el = document.getElementById(`turn-${selectedTurn}:user`);
    if (el) el.scrollIntoView({block:"center"});
    else if (more && turns.length===limit) setLimit(n=>n+100);
  }, [selectedTurn,turns,more,limit,waitingForFocus]);
  if (waitingForFocus && !history && !localTurn) return <ReadPlaceholder label="正在读取当前学习节点…" />;
  if (needsFocus && teaching?.error) return <><CoursePageReady />
    <InlineAlert tone="danger" action={<Button size="sm" variant="secondary"
      onClick={() => void nativeStore.refreshTeaching()}>重新读取</Button>}>暂时无法读取当前学习节点。</InlineAlert>
  </>;
  return (
    <>
      <CoursePageReady ready={!waitingForFocus && Boolean(history || error || localTurn || connectionInterrupted)} />
      {!history && !error && !localTurn && !connectionInterrupted && <ReadPlaceholder label="正在读取对话…" />}
      {more && <Button size="sm" variant="ghost" onClick={() => setLimit((n) => n + 30)}>查看更早对话</Button>}
      {error && !connectionInterrupted && <InlineAlert tone="danger">{error}</InlineAlert>}
      <div className="course-transcript">
        {origin && !more && <OriginalDialogue key={`${actorId}:${id}`} actorId={actorId}
          conversationId={id} sessionId={origin.session_id} attachments={attachments} />}
        <NativeTeachingRows rows={rows} renderRows={list => list.map(({ message }) => {
          if (message.isCreatedByUser)
            return <CourseUser key={message.messageId} messageId={message.messageId} text={message.text} />;
          const thought = message.content?.find(part => part.type === "think");
          const turnId = message.messageId.split(":")[0];
          const turn = transcriptTurns.find(item => item.id === turnId);
          const finalReply = message.messageId.endsWith(":assistant");
          return <CourseAssistant key={message.messageId} messageId={message.messageId}>
            <CourseReplyParts turnId={turnId} actorId={snapshot.actor.id} conversationId={id}
              materialDemandId={finalReply ? turn?.material_demand_id : undefined}
              replyId={message.messageId} text={message.text ?? ""} reasoning={thought?.think ?? ""}
              steps={thought?.leornian_steps} outcome={message.leornianOutcome} generating={false}
              startedAt={turn?.created_at} endedAt={message.createdAt}
              usage={finalReply ? replyUsage.get(turnId) : undefined} />
          </CourseAssistant>;
        })} />
        <NativeLiveReply conversationId={id} courseView connection={replyConnection} Frame={CourseLiveFrame} Reply={CourseReplyParts} />
        {localTurn && !historyHasTurn && !recentTurn && <CoursePendingMessage key={localTurn.id} {...localTurn} />}
      </div>
    </>
  );
}

function OriginalDialogue({ actorId, conversationId, sessionId, attachments }: {
  actorId: string; conversationId: string; sessionId: string; attachments: CourseAttachments;
}) {
  const [messages, setMessages] = useState<components["schemas"]["OriginMessage"][]>();
  const [limit, setLimit] = useState(6);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState("");
  const [fileError, setFileError] = useState("");
  const transfer = useRef<AbortController | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void nativeRequest(`/v1/conversations/${conversationId}/origin`, { signal: controller.signal })
      .then(rows => { if (!controller.signal.aborted) setMessages(rows); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => { controller.abort(); transfer.current?.abort(); };
  }, [actorId, conversationId]);
  async function selectOriginalFile(messageId: number, file: S["OriginAttachment"]) {
    if (pending || attachments.uploading) return;
    const controller = new AbortController();
    transfer.current = controller;
    setPending(file.id);
    setFileError("");
    try {
      const path = `/leornian/v1/conversations/${conversationId}/origin/${messageId}/attachments/${encodeURIComponent(file.id)}`;
      const response = await fetch(`${path}?revision=${encodeURIComponent(file.revision)}`, {
        cache: "no-store", signal: controller.signal,
      });
      if (!response.ok) throw Error("原对话附件已更新或不可用。");
      const bytes = await response.blob();
      if (bytes.size !== file.size) throw Error("原文件大小已变化，请重新选择。");
      if (!controller.signal.aborted && nativeStore.getSnapshot().snapshot?.actor.id === actorId)
        await attachments.upload([new File([bytes], file.filename)]);
    } catch (error) {
      if (!controller.signal.aborted) setFileError(error instanceof Error ? error.message : "附件读取失败。");
    } finally {
      if (!controller.signal.aborted) setPending("");
    }
  }
  if (failed) return <p role="status">原对话当前不可用，可继续学习。</p>;
  if (!messages) return <ReadPlaceholder label="正在读取原对话…" />;
  return <>
    {messages.length > limit && <Button variant="ghost" size="sm"
      onClick={() => setLimit(n => n + 20)}>查看更早对话</Button>}
    {messages.slice(-limit).map(message => {
      const key = `origin:${conversationId}:${message.id}`;
      if (message.role === "user") return <Fragment key={key}>
        <CourseUser messageId={key} text={message.content} />
        {message.attachments?.filter(file => materialFileFormat(file.filename)).map(file =>
          <details key={file.id} className="ml-auto max-w-md text-sm text-muted-foreground">
            <summary className="cursor-pointer break-words">{file.filename}</summary>
            <p>选用后，文件可按本课授权用于查阅、索引、规划、教学、命题和审题。</p>
            <Button size="sm" variant="secondary" loading={pending === file.id}
              disabled={Boolean(pending) || attachments.uploading}
              onClick={() => void selectOriginalFile(message.id, file)}>选为本课资料</Button>
          </details>)}
      </Fragment>;
      return <OriginalReply key={key} scope={key} actorId={actorId} conversationId={conversationId}
        originScope={`chat:${sessionId}:${message.id}`} text={message.content} />;
    })}
    {fileError && <InlineAlert tone="danger">{fileError}</InlineAlert>}
  </>;
}

function ResumeGuidance({ conversationId }: { conversationId: string }) {
  const { session, active, automaticActive, ready, unresolved } = useTeachingState(conversationId);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  if (!session || session.focus.kind !== "node" || (session.mode === "guided" && !session.paused)) return null;
  return <div className="mt-3">
    <Button size="sm" variant="secondary" disabled={!ready || !!(active && !automaticActive) || unresolved || busy}
      onClick={async () => {
        setBusy(true);
        setError("");
        try {
          const guided = session.mode === "guided" ? session
            : await writeTeachingControl(conversationId, session, { action: "set_mode", mode: "guided" });
          if (guided.paused) await writeTeachingControl(conversationId, guided, { action: "resume" });
        } catch (problem) { setError((problem as Error).message); }
        finally { setBusy(false); }
      }}>恢复引导</Button>
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
  </div>;
}

function subscribeRouteConfirmation(notify: () => void) {
  const frame = window.frameElement;
  frame?.addEventListener(routeConfirmationEvent, notify);
  return () => frame?.removeEventListener(routeConfirmationEvent, notify);
}

const readRouteConfirmation = () => (window.frameElement as StudyFrame | null)?.routeConfirmationSlot;

function CourseRouteConfirmation({ conversationId, actorId }: { conversationId: string; actorId: string }) {
  const slot = useSyncExternalStore(subscribeRouteConfirmation, readRouteConfirmation);
  const target = slot?.actorId === actorId && slot.conversationId === conversationId ? slot.element : null;
  const [mount, setMount] = useState<{ target: HTMLElement; element: HTMLDivElement } | null>(null);
  useLayoutEffect(() => {
    if (!target) {
      setMount(null);
      return;
    }
    const element = target.ownerDocument.createElement("div");
    target.replaceChildren(element);
    setMount({ target, element });
    return () => element.remove();
  }, [target]);
  return <NativeRouteConfirmation conversationId={conversationId} singleAction
    actionTarget={mount && mount.target === target ? mount.element : null} />;
}

function Study({ snapshot }: { snapshot: S["Snapshot"] }) {
  const { conversationId = "new" } = useParams(),
    navigate = useNavigate(),
    state = useNative();
  const composer = useCourseComposer(conversationId, "配置语言模型后可继续讨论", true);
  const [, redrawModel] = useState(0);
  const [cancelState, setCancelState] = useState<{ runId: string; pending: boolean; error?: string }>();
  const cancelInFlight = useRef("");
  const center = useRef<HTMLElement>(null);
  const localTurnId = composer.localTurn?.id;
  useEffect(() => {
    if (!localTurnId) return;
    const scroll = window.requestAnimationFrame(() => center.current?.scrollTo({ top: center.current.scrollHeight }));
    return () => window.cancelAnimationFrame(scroll);
  }, [localTurnId]);
  const run = composer.replyConnection ? undefined : composer.liveRun;
  const stopping = !!(run?.cancel_requested || (cancelState?.runId === run?.id && cancelState?.pending));
  async function stopReply() {
    if (!run || stopping || cancelInFlight.current === run.id) return;
    cancelInFlight.current = run.id;
    setCancelState({ runId: run.id, pending: true });
    let error: string | undefined;
    try {
      await nativeRequest(`/v1/runs/${run.id}/cancel`, { method: "POST" });
    } catch {
      error = "无法确认回复是否已停止。请检查连接后再试。";
    }
    try {
      await nativeStore.refresh();
    } catch {
      error ??= "暂时无法同步回复状态，请检查连接。";
    } finally {
      if (cancelInFlight.current === run.id) cancelInFlight.current = "";
      setCancelState(current => current?.runId === run.id ? { runId: run.id, pending: false, error } : current);
    }
  }
  const c = snapshot.conversations.find((x) => x.id === conversationId);
  const pendingLookup = !c && conversationId !== "new" ? `${snapshot.actor.id}:${conversationId}` : "";
  const [checked, setChecked] = useState("");
  useEffect(() => {
    if (!pendingLookup) return;
    let current = true;
    void nativeStore.ensureConversation(snapshot.actor.id, conversationId)
      .catch(() => {})
      .finally(() => { if (current) setChecked(pendingLookup); });
    return () => { current = false; };
  }, [conversationId, pendingLookup, snapshot.actor.id]);
  const plan = snapshot.plans.find((p) => p.goal_id === c?.goal_id);
  const observeMaterial = useMemo(() => materialObserver(snapshot.actor.id, conversationId), [snapshot.actor.id, conversationId]);
  const conversationSession = useMemo(() => c ? courseSession(snapshot, c.id, observeMaterial, plan) : null, [snapshot, c, observeMaterial, plan]);
  const session = snapshot.teaching_sessions?.find((s) => s.conversation_id === c?.id);
  const focus = session?.focus;
  const node =
    focus?.kind === "node" &&
    focus.plan_id === plan?.id &&
    focus.expected_plan_revision === plan?.active?.revision
      ? focus.node_key ?? null
      : null;
  const outline = plan && c ? courseOutline(snapshot, plan, c.id, node) : null;
  const sourceDeadline = state.reader?.content?.valid_until;
  useEffect(() => {
    if (!sourceDeadline) return;
    let timer: ReturnType<typeof setTimeout>;
    const expire = () => {
      const ms = Date.parse(sourceDeadline) - Date.now();
      if (ms <= 0) nativeStore.expireSource();
      else timer = setTimeout(expire, Math.min(ms, 2147483647));
    };
    expire();
    return () => clearTimeout(timer);
  }, [sourceDeadline, state.reader?.path]);
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    if (!frame) return;
    frame.courseStudy = {
      key: composer.key, conversation: conversationId, found: !!c || conversationId === "new",
      assignedModel: composer.assignedModel,
      selectedModel: readCourseModel(sessionStorage, snapshot.actor.id, conversationId),
      selectModel(selection) {
        if (nativeStore.getSnapshot().snapshot?.actor.id !== snapshot.actor.id) return;
        setCourseModel(sessionStorage, snapshot.actor.id, conversationId, selection);
        redrawModel(version => version + 1);
      },
      refreshModels: () => composer.refreshModels(version => version + 1),
      session: conversationSession,
      followupHint: c && snapshot.turns.find(p=>p.conversation_id===c.id)?.turns.some(t=>t.completed_at && t.purpose==="teaching")
        ? node ? "请用一个小例子讲讲当前节点。" : "我们下一步可以学什么？" : "",
      courses: snapshot.conversations.filter(v => !v.hidden_from_recents && snapshot.goals.some(g => g.id === v.goal_id)).map((v) => ({
        id: v.id, title: snapshot.goals.find((g) => g.id === v.goal_id)?.title ?? "学习会话",
      })),
      openConversation(id) {
        nativeStore.closeSource(); navigate(`/c/${id}`);
      },
      outline,
      editor: { value: composer.value, change: composer.change, submit: composer.submit,
        upload: composer.attachments.upload, disabled: composer.disabled,
        sendDisabled: composer.sendDisabled, maxLength: composer.maxLength,
        stop: run ? { cancel: stopReply, pending: stopping,
          label: stopping ? "正在停止…" : undefined } : composer.stopWaiting
            ? { cancel: composer.stopWaiting, pending: false, label: "停止等待" } : undefined },
      placeholder: composer.placeholder, status: composer.status,
      hasLocalMessage: !!composer.localTurn,
      submissionStatus: composer.submissionStatus,
      cancelError: cancelState?.runId === run?.id && !stopping ? cancelState?.error : undefined,
      notices: composer.notices,
      attachments: composer.attachments.files, attachmentError: composer.attachments.error,
      pacing: composer.pacing, finishLabel: composer.finishLabel, finishDisabled: composer.finishDisabled,
      finish: composer.finish, ended: composer.ended,
    };
    frame.dispatchEvent(new Event(studyEvent));
  });
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    return () => {
      if (frame) { delete frame.courseStudy; frame.dispatchEvent(new Event(studyEvent)); }
    };
  }, []);
  return (
    <div className="dt-study">
      {!c && <CoursePageReady />}
      <section ref={center} className="dt-center">
        {c ? (
          <>
            <Messages key={`${snapshot.actor.id}:${c.id}`} id={c.id} snapshot={snapshot} plan={plan}
              attachments={composer.attachments}
              connectionInterrupted={composer.connectionInterrupted} replyConnection={composer.replyConnection} localTurn={composer.localTurn} />
            {node && <ResumeGuidance key={c.id} conversationId={c.id} />}
            <ReviewDue snapshot={snapshot} conversation={c} />
            <CourseRouteConfirmation conversationId={c.id} actorId={snapshot.actor.id} />
          </>
        ) : pendingLookup && checked !== pendingLookup ? <ReadPlaceholder label="正在读取课程…" />
          : conversationId !== "new" ? <EmptyState icon={<BookOpen size={20} />} title="找不到这段学习会话"
          description="可以切换到已有课程，或从新的学习目标开始。" action={<Button size="sm" variant="secondary"
            onClick={() => navigate("/c/new")}>新建学习目标</Button>} />
          : composer.localTurn && <CoursePendingMessage key={composer.localTurn.id} {...composer.localTurn} />}
      </section>
    </div>
  );
}
function Pane({ view }: { view: string }) {
  const state = useNative(),
    loc = useLocation();
  const aligned = `#${loc.pathname}${loc.search}` === window.location.hash;
  const surface = state.snapshot ? `${state.snapshot.actor.id}:${view}` : null;
  const mountedSurface = useRef<string | null>(null);
  useLayoutEffect(() => {
    if (aligned || mountedSurface.current !== surface) mountedSurface.current = aligned ? surface : null;
  }, [aligned, surface]);
  const models = useRef<ModelReadback | null>(null), environment = useRef<EnvironmentReadback | null>(null);
  useEffect(() => {
    const hash = `#${loc.pathname}${loc.search}`;
    if (view !== "idle" && window.parent !== window && view === readView() && hash === window.location.hash)
      window.parent.postMessage(
        { type: "leornian:navigation", view, hash },
        window.location.origin,
      );
  }, [view, loc]);
  if (view === "idle") return null;
  if (!state.snapshot) return state.error ? <><CoursePageReady /><InlineAlert tone="danger" title="暂时无法读取课程"
    action={<Button size="sm" variant="secondary" onClick={() => void nativeStore.refresh().catch(() => {})}>重新读取</Button>}>
    {state.error}</InlineAlert></> : <ReadPlaceholder label="正在读取课程…" />;
  if (view === "notifications") return <MaterialInbox actorId={state.snapshot.actor.id} />;
  if (view === "toolkit" || view === "memory") return <Suspense fallback={<ReadPlaceholder label="正在打开学习手册" />}>
    <CoursePageReady /><StudyTools key={state.snapshot.actor.id} actor={state.snapshot.actor.id} memoryOnly={view === "memory"} /></Suspense>;
  if (view === "environment") return <NativeExecution readback={environment} setupHref="/first-run" />;
  if (view === "provider-models") {
    const params = new URLSearchParams(loc.search), id = params.get("connection"), operation = params.get("operation");
    if (`#${loc.pathname}${loc.search}` !== window.location.hash || !id || !/^[0-9a-f-]{36}$/i.test(id)
      || (operation !== "ocr" && operation !== "rerank")) return null;
    return <NativeModels connectionId={id} modelScope={operation} readback={models} />;
  }
  if (view === "roles") return <NativeModels view="roles" roleFilter={["ocr", "rerank"]} readback={models} />;
  if (!aligned && mountedSurface.current !== surface) return null;
  const address = loc.pathname + loc.search;
  const target = view === "bank" ? bankTarget(loc.search) : null;
  const identity = target ? `${target.planId}:${target.revision}:${target.nodeKey}` : loc.pathname;
  return <CourseSlide key={surface} identity={identity}>
    {view === "bank" ? <Bank snapshot={state.snapshot} /> : <Study key={address} snapshot={state.snapshot} />}
  </CourseSlide>;
}

function CoursePreload() {
  const { snapshot, connection } = useNative();
  const { pathname } = useLocation();
  const actorId = snapshot?.actor.id;
  const goalId = snapshot?.conversations.find(item => `/c/${item.id}` === pathname)?.goal_id;
  const plan = snapshot?.plans.find(item => item.goal_id === goalId) ?? snapshot?.plans[0];
  const planId = plan?.id, revision = (plan?.active ?? plan?.latest)?.revision;
  useEffect(() => {
    if (!actorId || connection !== "已连接") return;
    const prefetch = () => {
      const current = nativeStore.getSnapshot().snapshot;
      if (current?.actor.id !== actorId) return;
      void query.prefetchQuery(materialInboxQuery(actorId));
      const latest = current.plans.find(item => item.id === planId);
      if (latest) void query.prefetchQuery(bankDirectoryQuery(actorId, latest));
    };
    if (window.requestIdleCallback) {
      const handle = window.requestIdleCallback(prefetch, { timeout: 800 });
      return () => window.cancelIdleCallback(handle);
    }
    const handle = window.setTimeout(prefetch, 100);
    return () => window.clearTimeout(handle);
  }, [actorId, connection, planId, revision]);
  return null;
}

function CourseRuntime() {
  const view = useSyncExternalStore(observeView, readView);
  useEffect(() => nativeStore.onMaterialUpdate((actor: string) => {
    const queryKey = materialInboxQuery(actor).queryKey;
    void query.cancelQueries({ queryKey, fetchStatus: "fetching" })
      .then(() => query.invalidateQueries({ queryKey }));
  }), []);
  useEffect(() => {
    if (!readCache) return;
    const saveSnapshot = () => {
      const { snapshot, error } = nativeStore.getSnapshot();
      if (snapshot?.actor.id === readCache.actorId) readCache.snapshot = snapshot;
      else if (snapshot) {
        delete readCache.snapshot;
        readCache.entries.clear();
      }
      (window.frameElement as StudyFrame | null)?.publishSidebar?.(snapshot, error);
    };
    const frame = window.frameElement as StudyFrame | null;
    if (frame) {
      frame.retrySidebar = () => void nativeStore.refresh().catch(() => {});
      frame.syncTransfer = (actorId, id) => nativeStore.ensureConversation(actorId, id, true);
    }
    const stopSnapshot = nativeStore.subscribe(saveSnapshot);
    saveSnapshot();
    const stopReads = query.getQueryCache().subscribe(event => {
      if (event.type !== "updated" || event.action.type !== "success") return;
      const { queryKey: key, queryHash, state } = event.query;
      if (key[1] === readCache.actorId && (
        key[0] === "course-history" || key[0] === "material-inbox" || (key[0] === "question-bank" && key[2] === "directory")
      )) readCache.entries.set(queryHash, { key, data: state.data as S["BankNode"][] | S["Notification"][] | CourseHistoryPage });
    });
    return () => {
      if (frame) { delete frame.retrySidebar; delete frame.syncTransfer; }
      stopSnapshot();
      stopReads();
    };
  }, []);
  useEffect(() => {
    let stop = nativeStore.start();
    const reconnect = () => { stop(); stop = nativeStore.start(); };
    window.addEventListener("online", reconnect);
    return () => { window.removeEventListener("online", reconnect); stop(); };
  }, []);
  useBankUpdates();
  useProgressCompletion();
  useLayoutEffect(connectHostAppearance, []);
  useLayoutEffect(() => sizeCourseFrame(view), [view]);
  return <>
    <BankSidebarPortal />
    {view === "study" && <CoursePreload />}
    <Routes>
      <Route path="/c/:conversationId" element={<Pane view={view} />} />
      <Route path="*" element={<Pane view={view} />} />
    </Routes>
  </>;
}

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={query}>
    <HashRouter>
      <ArtifactExpansionHost.Provider value={CourseArtifactDialog}>
        <CourseRuntime />
      </ArtifactExpansionHost.Provider>
    </HashRouter>
  </QueryClientProvider>,
);
