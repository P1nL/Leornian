"use client";

import { memo, useCallback, useLayoutEffect, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { ActivityRow, ActivityStack, type ActivityState } from "@/components/activity";
import AssistantResponse from "@/components/common/AssistantResponse";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { ReplyFooter } from "@/features/chat/messages/ReplyFooter";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { AssistantActivity } from "@/features/chat/trace/TracePresentation";
import { hasVisibleMarkdownContent } from "@/lib/markdown-display";
import { MaterialTraceRow, useMaterialReading } from "./CourseMaterialActivity";
import { CourseCitations, courseCitations } from "./CourseCitations";
import { courseRepliesEvent, type CourseReplyPresentation, type CourseSession, type StudyFrame, type CourseStudy } from "./study-contract";

type Step = NonNullable<CourseReplyPresentation["steps"]>[number];
type MaterialActions = { actorId: string; conversationId: string; observe: CourseSession["observeMaterial"]; open: (id: string) => void; study?: CourseStudy };
const states: Record<Step["status"], ActivityState> = {
  running: "running", completed: "done", waiting: "awaiting",
  failed: "error", cancelled: "error", unknown: "awaiting",
};
const statuses: Record<Step["status"], string> = {
  running: "进行中", completed: "已完成", waiting: "等待依赖",
  failed: "未完成", cancelled: "已停止", unknown: "结果未知",
};
const emptyEvents: StreamEvent[] = [];

function seconds(value?: string | null) {
  return value ? Date.parse(value) / 1000 : NaN;
}

const CourseReply = memo(function CourseReply({ reply, seenAnswers, materials }: {
  reply: CourseReplyPresentation;
  seenAnswers: Set<string>;
  materials?: MaterialActions;
}) {
  const { t } = useTranslation();
  const { scope, text, steps = [], generating, label, progress, startedAt, endedAt } = reply;
  const enterAnswer = useCallback((element: HTMLDivElement | null) => {
    if (!element || seenAnswers.has(scope)) return;
    seenAnswers.add(scope);
    if (element.closest("[data-course-switch]")) return;
    element.dataset.courseEntrance = "assistant";
  }, [scope, seenAnswers]);
  const key = `leornian.thinking-disclosure.v1:${scope}`;
  const [open, setOpen] = useState<boolean | undefined>(() => {
    try {
      const value = JSON.parse(sessionStorage.getItem(key) ?? "null")?.open;
      return typeof value === "boolean" ? value : undefined;
    } catch { return undefined; }
  });
  const thinking = steps.filter(step => step.kind === "thinking");
  const reasoning = reply.reasoning?.trim();
  const details = thinking.map(step => step.detail).filter(detail => detail.trim());
  const extra = reasoning && ![...details, details.join("\n\n")].some(detail => detail.trim() === reasoning)
    ? reasoning : "";
  const fallbackStep = thinking.length === 1 && !thinking[0].detail.trim() ? thinking[0].id : undefined;
  const separateThought = extra && !fallbackStep;
  const material = materials && reply.actorId === materials.actorId && reply.conversationId === materials.conversationId
    ? materials : undefined;
  const sources = material && reply.materialDemandId && !generating ? courseCitations(text) : undefined;
  const linked = material && !steps.some(step => step.tool_name === "material_preparation") ? reply.materialDemandId : undefined;
  const onlyMaterial = !steps.length && !separateThought;
  const probe = useMaterialReading(onlyMaterial ? linked : undefined, material?.observe, generating);
  const implicitMaterial = !onlyMaterial || (probe?.progress && probe.progress.status !== "idle") ? linked : undefined;
  const starts = [seconds(startedAt), ...steps.map(step => seconds(step.started_at))].filter(Number.isFinite);
  const ends = [seconds(endedAt), ...steps.map(step => seconds(step.completed_at))].filter(Number.isFinite);
  const timed = starts.length > 0 && (generating || ends.length > 0);
  return <>
    {(generating || label || timed || steps.length > 0 || separateThought || implicitMaterial) ? <AssistantActivity
      events={emptyEvents} content={text} isStreaming={generating} className="mb-3"
      statusLabel={label} traceOpen={open}
      traceBounds={timed ? { started_at: Math.min(...starts), ended_at: ends.length ? Math.max(...ends) : null } : undefined}
      onTraceToggle={value => {
        setOpen(value);
        try { sessionStorage.setItem(key, JSON.stringify({ open: value })); } catch {}
      }}
      processContent={steps.length || separateThought || implicitMaterial ? <ActivityStack>
        {material && implicitMaterial && <MaterialTraceRow id={implicitMaterial} observe={material.observe} onOpen={material.open} />}
        {steps.map(step => {
          if (step.tool_name === "material_preparation" && step.material_demand_id && material)
            return <MaterialTraceRow key={step.id} id={step.material_demand_id} observe={material.observe} onOpen={material.open} recorded />;
          const detail = step.detail.trim() || (step.id === fallbackStep ? extra : "");
          const thought = step.kind === "thinking";
          const active = generating && step.status === "running";
          const preview = (detail || step.summary).split("\n")[0];
          const title = thought && detail ? t("Exploring") : step.title;
          const status = step.status === "completed" || active ? undefined : statuses[step.status];
          return <ActivityRow key={step.id} state={states[step.status]}
            title={status ? <span className="inline-flex max-w-full flex-wrap items-baseline gap-x-2">
              <span>{title}</span>
              <span className="whitespace-nowrap font-normal not-italic">{status}</span>
            </span> : title}
            detail={status ? undefined : preview || undefined}
            className={thought && detail ? "italic" : ""} breathing={active}
            followOpen={active && thought} autoScrollDetail={active && thought}>
            {detail || (preview && preview !== step.summary) || (!active && step.status !== "completed" && step.summary)
              ? <MarkdownRenderer content={detail || step.summary} variant="trace" allowHtml={false} /> : null}
          </ActivityRow>;
        })}
        {separateThought && <ActivityRow state={generating ? "running" : "done"}
          title={t("Exploring")} detail={extra.split("\n")[0]} className="italic"
          breathing={generating} followOpen={generating} autoScrollDetail={generating}>
          <MarkdownRenderer content={extra} variant="trace" allowHtml={false} />
        </ActivityRow>}
      </ActivityStack> : undefined}
    /> : null}
    {text ? <div ref={text.trim() ? enterAnswer : undefined}>
      <AssistantResponse content={sources?.content ?? text} allowHtml={false}
        replyContext={!generating && !label && material?.study ? {
            scope: reply.originScope ?? `course:${material.conversationId}:${scope}`, sessionId: material.conversationId,
            course: true, outline: material.study.outline ?? undefined,
            prefill: prompt => {
              const editor = material.study?.editor;
              if (editor && !editor.disabled && editor.value.length + prompt.length + 1 <= editor.maxLength)
                editor.change(editor.value ? `${editor.value}\n${prompt}` : prompt);
            },
          } : undefined} />
      {sources?.refs.length && reply.materialDemandId
        ? <CourseCitations key={reply.materialDemandId} demandId={reply.materialDemandId} refs={sources.refs} /> : null}
    </div>
      : generating && !steps.length && !reasoning && progress
        ? <p role="status" className="text-sm text-[var(--muted-foreground)]">{progress}</p> : null}
    {reply.footer && createPortal(
      <ReplyFooter content={hasVisibleMarkdownContent(text) ? text : undefined} usage={reply.footer.usage} />,
      reply.footer.target,
    )}
  </>;
});

export default function CourseReplyPortals({ frame, materials }: { frame: RefObject<StudyFrame | null>; materials?: MaterialActions }) {
  const [replies, setReplies] = useState<[HTMLElement, CourseReplyPresentation][]>([]);
  const [seenAnswers] = useState(() => new Set<string>());
  useLayoutEffect(() => {
    const element = frame.current;
    if (!element) return;
    const read = () => {
      const entries = element.courseReplies;
      if (entries) {
        for (const target of entries.keys()) {
          if (target.ownerDocument !== element.contentDocument || !target.isConnected) entries.delete(target);
        }
      }
      setReplies(entries ? [...entries] : []);
    };
    element.addEventListener(courseRepliesEvent, read);
    element.addEventListener("load", read);
    read();
    return () => {
      element.removeEventListener(courseRepliesEvent, read);
      element.removeEventListener("load", read);
    };
  }, [frame]);
  return replies.map(([target, reply]) => createPortal(
    <CourseReply reply={reply} seenAnswers={seenAnswers} materials={materials} />, target, reply.scope,
  ));
}
