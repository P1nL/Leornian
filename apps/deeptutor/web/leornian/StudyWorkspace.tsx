"use client";

import dynamic from "next/dynamic";
import { ComposerSlot, NoteDock } from "./NoteDock";
import { useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { StudySessionEntry, usePageWaiting } from "./PageStage";
import { SlidingPane } from "./SlidingPane";
import { useTranslation } from "react-i18next";
import { ArrowLeft, Bell, BookmarkPlus, Layers, Map as MapIcon, NotebookPen, PanelRight, Paperclip } from "lucide-react";
import { apiFetch, apiUrl } from "@/lib/api";
import { buildConversationNotebookSave } from "@/lib/conversation-notebook-save";
import { notify } from "@/lib/notifications";
import { buildSessionActivity } from "@/lib/session-activity";
import { useLLMOptions } from "@/hooks/useLLMOptions";
import { CourseSpeech } from "./CourseMedia";
import { MaterialActivityPanel } from "./CourseMaterialActivity";
import { FeaturePage, PageHeader } from "@/components/layout/FeaturePage";
import { PageBarSlot, usePageBarOffers } from "@/components/layout/PageChrome";
import { RouteTimeline } from "./RouteTimeline";
import { CoursePortfolio, type PortfolioSession } from "./CoursePortfolio";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import HeaderActionButton from "@/features/chat/components/HeaderActionButton";
import ChatWelcome from "@/components/chat/home/ChatWelcome";
import LazySessionViewerPanel, { type SessionViewerPanelHandle } from "@/components/chat/home/LazySessionViewerPanel";
import ModelSelector from "@/components/chat/home/ModelSelector";
import ReasoningEffortSelector from "@/components/chat/home/ReasoningEffortSelector";
import { sameLLMSelection } from "@/lib/llm-options";
import { effectiveReasoningEffort } from "@/lib/reasoning-effort";
import StarterSuggestions from "@/components/chat/home/StarterSuggestions";
import StandaloneComposer from "@/components/chat/home/StandaloneComposer";
import NodeTeachingWindow from "./shared/NodeTeachingWindow";
import { coursePageEvent, routeConfirmationEvent, studyEvent, type CourseStudy, type StudyFrame } from "./study-contract";
import type { CourseView } from "./pane-route";
import { programmingLabels, studyFavoriteSource } from "./programming-pages";
import styles from "./StudyWorkspace.module.css";

const CourseReplyPortals = dynamic(() => import("./CourseReplyPortals"), { ssr: false });
const SaveToNotebookModal = dynamic(() => import("@/components/notebook/SaveToNotebookModal"), { ssr: false });
const emptyActivity = buildSessionActivity([]);

const submissionCopy = {
  checking: "正在确认消息是否已送达…",
  reconnecting: "连接中断，正在重新连接…",
  unconfirmed: "暂时无法确认消息是否已送达。",
};

type RouteOutlineLabels = ReturnType<typeof programmingLabels>["routeOutline"];

function CourseRouteOutline({ frame: frameRef, outline, actorId, conversationId, order, labels, open }: {
  frame: RefObject<StudyFrame | null>;
  outline: CourseStudy["outline"];
  actorId: string | undefined;
  conversationId: string;
  order: number;
  labels: RouteOutlineLabels;
  open: boolean;
}) {
  const placeConfirmation = useCallback((element: HTMLDivElement | null) => {
    const targetFrame = frameRef.current;
    if (!targetFrame || !actorId) return;
    if (element) targetFrame.routeConfirmationSlot = { element, actorId, conversationId };
    else if (targetFrame.routeConfirmationSlot?.actorId === actorId &&
      targetFrame.routeConfirmationSlot.conversationId === conversationId) delete targetFrame.routeConfirmationSlot;
    targetFrame.dispatchEvent(new Event(routeConfirmationEvent));
  }, [frameRef, actorId, conversationId]);

  if (!outline) return <section aria-label={labels.title} className="px-5 py-4">
    <p className="text-sm text-muted-foreground">{labels.empty}</p>
  </section>;

  return (
    <section aria-label={labels.title} className="flex h-full min-h-0 flex-col">
      <div className="relative min-h-0 flex-1 overflow-hidden [container-type:inline-size]">
        <SlidingPane paneKey={`${conversationId}:${outline.revisionId}`} order={order} enabled={open}>
          <div role="group" aria-label={labels.details} tabIndex={0}
            className="h-full min-w-0 overflow-y-auto overscroll-contain pt-4 [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-ring">
            <RouteTimeline outline={outline} labels={labels} />
          </div>
        </SlidingPane>
      </div>
      <div ref={placeConfirmation} className={styles.routeConfirmation} />
    </section>
  );
}

function CourseInput({ course, landing, outlineOpen, lesson }: {
  course: CourseStudy; landing: boolean; outlineOpen: boolean; lesson?: Document;
}) {
  const floating = !landing && !!course.pacing;
  const inputBar = useRef<HTMLDivElement>(null);
  const prefill = useRef<((text: string) => void) | null>(null);
  const { options, activeDefault, loading, error, refresh } = useLLMOptions();
  const assigned = course.assignedModel ?? activeDefault;
  const selected = course.selectedModel ?? assigned;
  const option = options.find(item => sameLLMSelection(item, selected));
  const effort = effectiveReasoningEffort(option, course.selectedModel?.reasoning_effort);
  const missing = !loading && !error && !!course.selectedModel && !option;
  const refreshCourse = course.refreshModels;
  useEffect(() => {
    const update = () => refreshCourse?.();
    window.addEventListener("leornian:catalog-saved", update);
    return () => window.removeEventListener("leornian:catalog-saved", update);
  }, [refreshCourse]);
  const { selectModel, selectedModel } = course;
  useEffect(() => {
    if (option && !loading && !error && selectedModel?.reasoning_effort && !effort) {
      selectModel?.({ profile_id: option.profile_id, model_id: option.model_id });
    }
  }, [option, loading, error, selectedModel, selectModel, effort]);
  const status = course.ended ? "本节已结束，仍可继续提问。" : course.status;
  const [fileError,setFileError]=useState(""), [hints,setHints]=useState(false);
  const mounted=useRef(false);
  useLayoutEffect(() => {
    const bar = inputBar.current, root = lesson?.documentElement;
    if (!floating || !bar || !root) return;
    const syncInset = () => root.style.setProperty("--course-input-inset", `${bar.offsetHeight}px`);
    const observer = new ResizeObserver(syncInset);
    syncInset();
    observer.observe(bar);
    return () => {
      observer.disconnect();
      root.style.removeProperty("--course-input-inset");
    };
  }, [floating, lesson]);
  useEffect(()=>{
    mounted.current=true;
    const a=new AbortController();
    void apiFetch(apiUrl("/api/settings/chat-starters"),{signal:a.signal}).then(r=>r.ok?r.json():null)
      .then(v=>{if(!a.signal.aborted)setHints(v?.settings?.ask_hint_enabled===true);}).catch(()=>{});
    const updateHints = (event: Event) => {
      a.abort();
      setHints((event as CustomEvent<boolean>).detail);
    };
    window.addEventListener("leornian:input-hints", updateHints);
    return ()=>{mounted.current=false;a.abort();window.removeEventListener("leornian:input-hints", updateHints);};
  },[]);
  const suggestion = hints && !landing && !course.editor.value && !course.editor.disabled ? course.followupHint : "";
  async function pickFiles(files:File[]) {
    setFileError("");
    try {
      const r=await apiFetch(apiUrl("/api/settings/chat-attachments"),{cache:"no-store"});
      const cap=r.ok ? (await r.json()).effective : null;
      if(!mounted.current)return;
      if(!(cap?.max_file_bytes>0 && cap.max_total_bytes>0)) throw Error("无法读取附件设置，请重新选择文件。");
      if(files.some(f=>f.size>Math.min(20_000_000,cap.max_file_bytes)))throw Error("单个教材超过当前附件大小上限。");
      if(files.reduce((n,f)=>n+f.size,0)>cap.max_total_bytes)throw Error("本次选择的教材总大小超过附件设置，请分批上传。");
      course.editor.upload(files);
    }catch(e){if(mounted.current)setFileError(e instanceof Error?e.message:String(e));}
  }
  return <div ref={inputBar} className={floating ? styles.nodeInput : "contents"}>
    <div data-course-status="" className={`mx-auto w-full shrink-0 px-6 ${landing ? "max-w-[768px]" : "max-w-[960px]"}`}>
      {course.submissionStatus && <InlineAlert data-course-submission={course.submissionStatus}
        tone={course.submissionStatus === "unconfirmed" ? "warning" : "info"} className="mb-2 px-3 py-2 text-xs">
        {submissionCopy[course.submissionStatus]}
      </InlineAlert>}
      {course.cancelError && <InlineAlert tone="danger" className="mb-2 px-3 py-2 text-xs">{course.cancelError}</InlineAlert>}
      {missing && <InlineAlert tone="warning" className="mb-2 px-3 py-2 text-xs">
        已选模型不可用，请重新选择。<button type="button" className="underline" onClick={() => course.selectModel?.(null)}>恢复跟随模型分配</button>
      </InlineAlert>}
      {course.notices.map(notice => <InlineAlert key={notice} tone="warning" className="mb-2 px-3 py-2 text-xs">
        {notice}
      </InlineAlert>)}
      <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        {!landing && <CourseSpeech lesson={lesson} />}
        <span className={status ? "ml-auto min-w-0 pb-2" : "sr-only"} role="status">{status}</span>
        {course.finishLabel && <button type="button" className="mb-2 underline disabled:opacity-50" disabled={course.finishDisabled}
          onClick={course.finish}>{course.finishLabel}</button>}
      </div>
    </div>
    <ComposerSlot><StandaloneComposer
      editor={{
        ...course.editor, upload:pickFiles, accept: ".pdf,.docx,.epub,.pptx,.xlsx,.bib,.txt,.md,.markdown,.html,.htm,.png,.jpg,.jpeg,.py,.js,.ts,.c,.cpp,.rs,.go,.java",
        fileCount: course.attachments.length, fileDescription: "EPUB、PPTX、XLSX、PDF、DOCX、BibTeX、TXT、Markdown、HTML 或图片",
        sendDisabled: course.editor.sendDisabled || missing,
        modelControl: !loading && !error && !options.length
          ? <ModelSelector options={options} activeDefault={null} value={null} loading={false} error={false}
              settingsLink={{ href: "/settings/connections", label: "配置提供方" }} />
          : <>
            <ModelSelector options={options} activeDefault={assigned} value={course.selectedModel ?? null}
              loading={loading} error={error} onRefresh={() => void refresh({ force: true })}
              onChange={value => course.selectModel?.(!value || sameLLMSelection(value, assigned) ? null
                : { profile_id: value.profile_id, model_id: value.model_id })} />
            <ReasoningEffortSelector option={option ?? null} value={effort} disabled={loading || course.editor.disabled}
              onChange={value => {
                if (!option) return;
                const choice = { profile_id: option.profile_id, model_id: option.model_id };
                if (value) course.selectModel?.({ ...choice,
                  reasoning_effort: value as NonNullable<CourseStudy["selectedModel"]>["reasoning_effort"] });
                else course.selectModel?.(sameLLMSelection(choice, assigned) ? null : choice);
              }} />
          </>,
      }}
      hasMessages={!landing}
      inputPlaceholder={course.conversation === "new" ? undefined : course.placeholder}
      inputPlaceholderCompletion={suggestion || undefined}
      showCapabilityChip={false} partnerControls={false} prefillInputRef={prefill}
      inputHeader={<>
        {course.pacing && <NodeTeachingWindow {...course.pacing} enabled={course.pacing.enabled && !outlineOpen}
          lessonDocument={lesson} draft={course.editor.value}
          lineClassName={styles.pacingLine} hintClassName={styles.pacingHint} />}
        {course.attachments.length > 0 && <ul aria-label="已选择的学习资料" aria-live="polite"
          className="flex flex-wrap gap-2 px-4 pt-3 text-xs">
          {course.attachments.map((f) => <li key={f.id} className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--muted)] px-2 py-1">
            <Paperclip size={13} /><span className="max-w-48 truncate" title={f.name}>{f.name}</span><span>{f.status}</span>
          </li>)}
        </ul>}
        {[course.attachmentError, fileError].filter(Boolean).map((notice) =>
          <p key={notice} role="alert" className="px-4 pt-2 text-xs text-[var(--foreground)]">{notice}</p>)}
      </>}
    /></ComposerSlot>
    {landing && <StarterSuggestions personalAdvice={false} disabled={course.editor.disabled}
      onPick={(text) => prefill.current?.(text)} />}
  </div>;
}

function CourseFavoriteButton({ course }: { course: CourseStudy }) {
  const { t, i18n } = useTranslation();
  const request = useRef<AbortController | null>(null);
  const [loading, setLoading] = useState(false);
  const [selection, setSelection] = useState<ReturnType<typeof buildConversationNotebookSave> | null>(null);
  useLayoutEffect(() => () => request.current?.abort(), []);

  async function open() {
    if (!course.session?.canSave || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    const labels = programmingLabels(i18n.language);
    try {
      const messages = await course.session.readTranscript(controller.signal);
      if (controller.signal.aborted) return;
      if (!messages.length) {
        notify(t("No messages in this session."));
        return;
      }
      setSelection(buildConversationNotebookSave(messages, {
        source: studyFavoriteSource,
        fallbackTitle: course.courses.find(item => item.id === course.conversation)?.title || labels.study,
        activeCapability: "mastery_path",
        language: i18n.language,
        sessionId: course.conversation,
      }));
    } catch {
      if (!controller.signal.aborted) notify(labels.favoriteReadError, { tone: "error" });
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return <>
    <HeaderActionButton icon={BookmarkPlus} label={t("Save to Notebook")}
      title={loading ? t("Loading...") : course.session?.canSave ? undefined : t("No messages in this session.")}
      disabled={loading || !course.session?.canSave} onClick={open} />
    {selection && <SaveToNotebookModal open payload={selection.payload} messages={selection.modalMessages}
      onClose={() => setSelection(null)} />}
  </>;
}

export default function StudyWorkspace({ frame, view, children, leaveBank }: {
  frame: RefObject<StudyFrame | null>; view: CourseView; children: ReactNode; leaveBank?: () => void;
}) {
  const [course, setCourse] = useState<CourseStudy>();
  const [materialTarget, setMaterialTarget] = useState<{ sessionKey: string; id: string; request: number } | null>(null);
  const viewer = useRef<SessionViewerPanelHandle | null>(null);
  const shownDrafts = useRef(new Map<string, string>());
  const [dismissedOutlines, setDismissedOutlines] = useState(() => new Map<string, string>());
  const { t, i18n } = useTranslation();
  const labels = programmingLabels(i18n.language);
  const outlineLabels = labels.routeOutline;
  const hasInstanceBar = usePageBarOffers("instance");
  const beginStudyEntry = useContext(StudySessionEntry);
  useLayoutEffect(() => {
    const el = frame.current;
    if (!el) return;
    let previous: CourseStudy | undefined;
    const read = () => {
      const next = el.courseStudy;
      if (next) {
        if (previous?.conversation === "new" && !previous.hasLocalMessage && (next.conversation !== "new" || next.hasLocalMessage)) {
          beginStudyEntry?.();
        }
        previous = next;
        setCourse(next);
      } else queueMicrotask(() => {
        if (frame.current === el && !el.courseStudy) {
          previous = undefined;
          setCourse(undefined);
        }
      });
    };
    read();
    el.addEventListener(studyEvent, read);
    return () => el.removeEventListener(studyEvent, read);
  }, [frame, beginStudyEntry]);
  const study = view === "study", fresh = course?.conversation === "new";
  const session = study ? course?.session : null;
  const sessionKey = !study || !course ? null : session
    ? `study:${session.actorId}:${course.conversation}` : fresh ? `study:${course.key}` : null;
  const revisionId = course?.outline?.revisionId;
  const portfolioSession = useMemo<PortfolioSession>(() => ({}), [sessionKey, revisionId]);
  const confirmed = session && course?.outline?.confirmed && course.outline.points.length
    ? course.outline : undefined;
  const outlineActor = revisionId ? session?.actorId : undefined;
  const [panel, setPanel] = useState({ sessionKey, outlineActor, instance: 0, open: false, outline: false });
  if (panel.sessionKey !== sessionKey) {
    const keepOutline = panel.open && panel.outline && !!sessionKey && !!outlineActor &&
      panel.outlineActor === outlineActor && dismissedOutlines.get(sessionKey) !== revisionId;
    setPanel({ sessionKey, outlineActor, instance: keepOutline ? panel.instance : panel.instance + 1,
      open: keepOutline, outline: keepOutline });
    setMaterialTarget(null);
  } else if (panel.outlineActor !== outlineActor) {
    setPanel({ ...panel, outlineActor });
  }
  const viewerOpen = panel.open;
  const outlineOpen = viewerOpen && panel.outline;
  const setOutlineActive = useCallback((outline: boolean) => {
    setPanel(previous => previous.outline === outline ? previous : { ...previous, outline });
  }, []);
  const closeViewer = () => {
    if (outlineOpen && sessionKey && revisionId) {
      setDismissedOutlines(previous => new Map(previous).set(sessionKey, revisionId));
    }
    setPanel(previous => ({ ...previous, open: false }));
  };
  const openViewer = () => {
    setPanel(previous => previous.sessionKey === sessionKey && !previous.open ? { ...previous, open: true } : previous);
  };
  const selectedMaterial = materialTarget?.sessionKey === sessionKey ? materialTarget : null;
  const materialId = selectedMaterial?.id ?? session?.materialDemandId;
  const openMaterial = useCallback((id: string) => {
    if (!sessionKey) return;
    setMaterialTarget(previous => ({ sessionKey, id, request: (previous?.request ?? 0) + 1 }));
    viewer.current?.focusActivityHome();
  }, [sessionKey]);
  const draftId = course?.outline && !course.outline.confirmed ? course.outline.revisionId : null;
  if (outlineOpen && panel.sessionKey === sessionKey && sessionKey && dismissedOutlines.has(sessionKey)) {
    const next = new Map(dismissedOutlines);
    next.delete(sessionKey);
    setDismissedOutlines(next);
  }
  useEffect(() => {
    const handle = viewer.current;
    if (!sessionKey || !draftId || !handle?.focusStudyOutline || shownDrafts.current.get(sessionKey) === draftId) return;
    shownDrafts.current.set(sessionKey, draftId);
    if (!outlineOpen) handle.focusStudyOutline();
  }, [sessionKey, draftId, outlineOpen]);
  const landing = study && !!course && fresh && !course.hasLocalMessage;
  const [welcome, setWelcome] = useState<boolean | null>(null);
  usePageWaiting(!!beginStudyEntry && !!course && !fresh && welcome === true, true);
  const conversation = course?.conversation;
  useLayoutEffect(() => {
    const host = frame.current;
    if (!host || !study || !conversation) return;
    const update = () => {
      if (!fresh && welcome && host.coursePageReady?.split("#/c/")[1]?.split("?")[0] !== conversation) return;
      setWelcome(landing);
    };
    update();
    host.addEventListener(coursePageEvent, update);
    return () => host.removeEventListener(coursePageEvent, update);
  }, [frame, study, conversation, fresh, landing, welcome]);
  const input = study && course?.found && <CourseInput key={course.key} course={course} landing={landing}
    outlineOpen={outlineOpen} lesson={frame.current?.contentDocument ?? undefined} />;
  return (
    <FeaturePage className={study ? styles.studyPage : view === "bank" ? styles.bankPage : undefined}>
    <NoteDock visible={viewerOpen}>
    <div data-preview-open={study ? "false" : undefined} data-viewer-open={study ? viewerOpen : undefined}
      className={study ? `chat-preview-shell flex h-full min-h-0 flex-col overflow-hidden bg-[var(--background)] ${styles.studyShell}` : undefined}>
      {!study && (view === "bank"
        ? <>
          <PageHeader title={labels.bank} icon={Layers} />
          {leaveBank && <button type="button" className="mb-3 inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
            onClick={leaveBank}><ArrowLeft size={16} aria-hidden />返回会话</button>}
        </>
        : <PageHeader title="教材更新" description="查看新版教材影响的路线和课时，再决定是否更新。" icon={Bell} />)}
      {study && course && <div className="dt-chat-head mx-auto flex w-full max-w-[960px] flex-wrap items-center justify-between gap-x-3 gap-y-1.5 px-6 pt-3 pb-0">
        <PageBarSlot name="instance" className="min-w-0 flex-1">
          {course.courses.length ? <select aria-label="学习会话" className="dt-chat-title max-w-full truncate rounded-lg bg-transparent px-2 py-1 text-sm"
            value={course.conversation} onChange={(e) => course.openConversation(e.target.value)}>
            <option value="new">新建学习目标</option>
            {course.courses.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select> : !hasInstanceBar && <span className="dt-chat-title px-2 text-sm">学习对话</span>}
        </PageBarSlot>
        <PageBarSlot name="actions" className="flex shrink-0 items-center gap-0.5">
          <HeaderActionButton icon={MapIcon} label={outlineLabels.title} active={outlineOpen} disabled={!sessionKey}
            onClick={() => outlineOpen ? closeViewer() : viewer.current?.focusStudyOutline?.()} />
          <CourseFavoriteButton key={sessionKey ?? "new"} course={course} />
          <HeaderActionButton icon={NotebookPen} label={t("Markdown note")} disabled={!session}
            title={session ? undefined : t("Start a conversation first")}
            onClick={() => viewer.current?.openMarkdownNoteTab()} />
          <HeaderActionButton icon={PanelRight} label={t("Activity")} active={viewerOpen && !outlineOpen} disabled={!session}
            title={session ? undefined : t("Start a conversation first")}
            onClick={() => { setMaterialTarget(null); viewer.current?.focusActivityHome(); }} />
        </PageBarSlot>
      </div>}
      <div className={study ? `flex min-h-0 min-w-0 flex-1 flex-col ${styles.studyBody}` : undefined}>
        <div className={study ? `relative min-h-0 flex-1 overflow-clip ${styles.transcript}` : undefined}>
          <div data-study-transcript={study || undefined} className={study ? "h-full" : "contents"} inert={landing}>{children}</div>
          {study && welcome !== null && <div className="pointer-events-none absolute inset-0 [&>[data-sliding-pane]]:flex [&>[data-sliding-pane]]:flex-col">
            <SlidingPane paneKey={welcome ? "welcome" : "messages"} order={welcome ? 0 : 1}
              enabled={fresh ? landing : !beginStudyEntry}>
              {welcome && (!fresh || landing) && <>
                <div className="flex min-h-0 flex-1"><ChatWelcome /></div>
                {landing && <div className="pointer-events-auto contents">{input}</div>}
                <div aria-hidden="true" className="shrink-0 grow-[1.4]" />
              </>}
            </SlidingPane>
          </div>}
        </div>
        {study && <CourseReplyPortals frame={frame} materials={session && course ? {
          actorId: session.actorId, conversationId: course.conversation, observe: session.observeMaterial, open: openMaterial, study: course,
        } : undefined} />}
        {!landing && input}
      </div>
      {sessionKey && course && <LazySessionViewerPanel key={panel.instance} ref={viewer}
        open={viewerOpen} sessionId={session ? course.conversation : null} sessionKey={sessionKey}
        noteScope={session ? `study:${session.actorId}` : undefined} allowNewTabs={false}
        studyOutline={{ label: outlineLabels.title, onActiveChange: setOutlineActive,
          content: <CourseRouteOutline frame={frame} outline={course.outline} labels={outlineLabels}
            order={course.courses.findIndex(item => item.id === course.conversation)}
            actorId={session?.actorId} conversationId={course.conversation} open={outlineOpen} /> }}
        studyPortfolio={confirmed?.planId ? {
          label: outlineLabels.portfolio.title,
          content: <CoursePortfolio key={confirmed.revisionId} planId={confirmed.planId}
            outline={confirmed} labels={outlineLabels.portfolio} session={portfolioSession} />,
        } : undefined}
        activity={session ? { ...emptyActivity, tools: session.tools, isEmpty: session.tools.length === 0 } : emptyActivity}
        configSection={viewerOpen && session && materialId ? <MaterialActivityPanel key={materialId} id={materialId}
          observe={session.observeMaterial} focusRequest={selectedMaterial?.request ?? 0} /> : undefined}
        onClose={closeViewer} onAutoOpen={openViewer} />}
    </div>
    </NoteDock>
    </FeaturePage>
  );
}
