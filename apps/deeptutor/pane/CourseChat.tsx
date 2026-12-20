import { memo, useEffect, useLayoutEffect, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { Square } from "lucide-react";
import { ChatUserBubble, ChatUserText } from "@/leornian/ChatUserBubble";
import { readStoredChatResponseTimeout } from "@/context/app-shell-storage";
import type { ReplyUsage } from "@/features/chat/messages/ReplyFooter";
import { LearningSourceReader } from "../../librechat/LearningSourceReader";
import { NativeArtifacts, useNative, type RenderArtifactSource } from "../../librechat/NativeLearning";
import type { ReplyOutcome } from "../../librechat/NativeMessageExtras";
import type NativeReplyParts from "../../librechat/NativeReplyParts";
import type { ReplyConnection } from "../../librechat/NativeTeaching";
import { nativeRequest, nativeStore } from "../../librechat/native-client.mjs";
import { courseRepliesEvent, type CourseReplyPresentation, type StudyFrame } from "../web/leornian/study-contract";
import { Button, InlineAlert } from "./dt-ui";
import { CourseArtifactFrame } from "./CourseArtifactFrame";

const CourseReplySlot = memo(function CourseReplySlot(props: Omit<CourseReplyPresentation, "footer"> & {
  children?: ReactNode;
  usage?: ReplyUsage;
}) {
  const slot = useRef<HTMLDivElement>(null);
  const footer = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    const element = slot.current;
    return () => {
      if (element && frame?.courseReplies?.delete(element))
        frame.dispatchEvent(new Event(courseRepliesEvent));
    };
  }, []);
  useLayoutEffect(() => {
    const frame = window.frameElement as StudyFrame | null;
    if (!frame || !slot.current) return;
    const { children: _children, usage, ...reply } = props;
    (frame.courseReplies ??= new Map()).set(slot.current, {
      ...reply, footer: footer.current ? { target: footer.current, usage } : undefined,
    });
    frame.dispatchEvent(new Event(courseRepliesEvent));
  }, [props]);
  return <>
    <div ref={slot} data-course-reply-slot="" />
    {props.children}
    {!props.generating && (props.text.trim() || props.usage) ? <div ref={footer} data-course-reply-slot="" /> : null}
  </>;
});

export function CourseUser({ messageId, text, entering }: { messageId: string; text: string; entering?: boolean }) {
  return <article id={`turn-${messageId}`} data-chat-message-role="user" aria-label="你"
    data-course-entrance={entering ? "user" : undefined}
    className="group flex justify-end break-words">
    <div className="flex min-w-0 max-w-[75%] flex-col items-end gap-1.5">
      <ChatUserBubble><ChatUserText>{text}</ChatUserText></ChatUserBubble>
    </div>
  </article>;
}

export function CourseAssistant({
  messageId, children, live = false,
}: { messageId?: string; children: ReactNode; live?: boolean }) {
  return <article id={!live && messageId ? `turn-${messageId}` : undefined} data-course-reply
    data-chat-message-role="assistant" data-live-message={live ? messageId : undefined} aria-label="导师回复"
    className="min-w-0 w-full break-words">
    {children}
  </article>;
}

const outcomeText: Record<string, string> = {
  failed: "这次回复未能完成。",
  empty: "未生成回复。",
  waiting_input: "请补充信息后继续。",
  waiting_config: "请配置语言模型后继续。",
  waiting_dependency: "正在等待所需的学习资料或工具。",
  blocked_protocol: "回复未通过检查，已暂停。",
  superseded: "学习内容已变更，这次回复未继续。",
};

function CourseOutcome({ outcome }: { outcome: ReplyOutcome }) {
  if (outcome.status === "cancelled") return (
    <div data-reply-outcome="cancelled" role="status" className="mt-3 flex items-center gap-2 text-sm text-[var(--muted-foreground)]">
      <Square className="size-3.5" aria-hidden="true" />
      <span>已停止</span>
    </div>
  );
  const tone = outcome.status === "failed" || outcome.status === "empty" ? "danger"
    : outcome.status === "waiting_dependency" || outcome.status === "waiting_input" ? "info" : "warning";
  return <InlineAlert data-reply-outcome={outcome.status} tone={tone} className="mt-3 w-full max-w-[min(520px,90%)]">
    {outcome.errorCode === "delivery_review_incomplete" || outcome.status === "waiting_config"
      ? outcome.message : outcomeText[outcome.status] ?? outcome.message}
    {outcome.requiredInput?.length ? <ul className="mt-1 list-disc ps-4">
      {outcome.requiredInput.map((text, index) => <li key={index}>{text}</li>)}
    </ul> : null}
  </InlineAlert>;
}

function CourseReplyConnection({ connection }: { connection: ReplyConnection }) {
  return <InlineAlert data-reply-connection={connection} tone={connection === "reconnecting" ? "info" : "warning"}
    className="mt-3 w-full max-w-[min(520px,90%)]">
    {connection === "reconnecting" ? "连接中断，正在重新连接…" : "连接中断，已停止等待回复。"}
  </InlineAlert>;
}

export function CourseLiveFrame(props: { messageId?: string; connection?: ReplyConnection; children: ReactNode }) {
  const state = useNative();
  const [idle, setIdle] = useState("");
  const run = !props.connection && state.snapshot?.runs.find(item => item.turn_id === props.messageId?.split(":")[0] &&
    ["queued", "running"].includes(item.status) && !item.cancel_requested);
  const progress = run ? (() => {
    const live = state.live[run.conversation_id];
    const latest = state.snapshot?.events.findLast(event => event.payload.conversation_id === run.conversation_id);
    return [run.id, latest?.sequence, live?.stepsSequence, live?.thinking.length, live?.text.length].join(":");
  })() : "";
  useEffect(() => {
    if (!progress) return;
    const timer = window.setTimeout(() => setIdle(progress), readStoredChatResponseTimeout() * 1000);
    return () => window.clearTimeout(timer);
  }, [progress]);
  return <CourseAssistant messageId={props.messageId} live>
    {props.children}
    {props.connection && <CourseReplyConnection connection={props.connection} />}
    {progress && idle === progress && <p role="status" className="mt-3 text-sm text-[var(--muted-foreground)]">
      还在等待回复。你可以继续等待，或停止生成。
    </p>}
  </CourseAssistant>;
}

function ResumeReply({ turnId }: { turnId: string }) {
  const { snapshot } = useNative();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = snapshot?.runs.find(item => item.turn_id === turnId);
  const task = snapshot?.delivery_tasks.find(item => item.run_id === run?.id &&
    (item.status === "blocked_protocol" || item.status === "waiting_config"));
  if (!task?.can_resume) return null;
  return <div className="mt-2 text-sm">
    <Button size="sm" variant="ghost" disabled={busy} onClick={async () => {
      setBusy(true);
      setError("");
      try {
        await nativeRequest(`/v1/delivery-tasks/${task.id}/resume`, {
          method: "POST", body: JSON.stringify({ additional_instruction: "" }),
        });
        await nativeStore.refresh();
      } catch (problem) { setError((problem as Error).message); }
      finally { setBusy(false); }
    }}>{task.reason_code === "review_payment_required" ? "继续审核" : "继续原回复"}</Button>
    {error && <InlineAlert tone="danger" className="mt-2">暂时无法继续原回复，请稍后再试。</InlineAlert>}
  </div>;
}

export function CoursePendingMessage({ id, text, phase, turnId, reconnecting }: {
  id: string; text: string; phase: "waiting" | "accepted" | "stopped" | "connection_lost"; turnId?: string; reconnecting: boolean;
}) {
  const waiting = phase === "waiting" || phase === "accepted";
  const outcomeCopy = phase === "stopped" ? (turnId ? "已停止等待回复。" : "已停止等待。")
    : "连接中断，无法确认消息是否已送达。";
  return <div data-course-pending={phase} className="course-transcript">
    <CourseUser messageId={`${id}:pending`} text={text} entering />
    <CourseAssistant>
      {waiting && <CourseReplySlot scope={id} text="" generating />}
      {reconnecting && <CourseReplyConnection connection="reconnecting" />}
      {!waiting && <CourseOutcome outcome={{ status: phase, message: outcomeCopy }} />}
    </CourseAssistant>
  </div>;
}

const renderCourseSource: RenderArtifactSource = (content, error) => (
  <section aria-label="引用原文" className="course-citation">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-medium">{content?.title ?? "引用原文"}</h4>
      <Button size="sm" variant="ghost" onClick={(event) => {
        const citation = event.currentTarget.closest("[data-component-id]");
        nativeStore.closeSource();
        citation?.querySelector<HTMLButtonElement>('[data-learning-component="source-reference"] button')?.focus();
      }}>收起原文</Button>
    </div>
    <div aria-live="polite"><LearningSourceReader content={content} error={error} /></div>
  </section>
);

export function OriginalReply({ scope, actorId, conversationId, originScope, text }: {
  scope: string; actorId: string; conversationId: string; originScope: string; text: string;
}) {
  return <CourseAssistant messageId={scope}>
    <CourseReplySlot scope={scope} actorId={actorId} conversationId={conversationId}
      originScope={originScope} text={text} generating={false} />
  </CourseAssistant>;
}

export function CourseReplyParts({
  turnId, conversationId, actorId, replyId, steps, reasoning, text, generating, status, outcome, startedAt, endedAt,
  usage, materialDemandId,
}: ComponentProps<typeof NativeReplyParts> & { usage?: ReplyUsage }) {
  const scope = `${actorId ?? conversationId}:${replyId?.includes(":stage:") ? replyId : turnId}`;
  return <CourseReplySlot key={scope} scope={scope} text={text} steps={steps} reasoning={reasoning}
    actorId={actorId} conversationId={conversationId} materialDemandId={materialDemandId ?? undefined}
    generating={generating} startedAt={startedAt} endedAt={endedAt} progress={status} usage={usage}
    label={!generating && outcome ? "回复未完成" : undefined}>
    {!generating && <div className="learning-demo" data-learning-demo
      data-node-reply={!replyId || replyId === `${turnId}:assistant` ? turnId : undefined}>
      <NativeArtifacts messageId={replyId ?? `${turnId}:assistant`} renderSource={renderCourseSource} frame={CourseArtifactFrame} />
    </div>}
    {!generating && outcome && <CourseOutcome outcome={outcome} />}
    {!generating && (outcome?.status === "blocked_protocol" || outcome?.status === "waiting_config") &&
      <ResumeReply key={turnId} turnId={turnId} />}
  </CourseReplySlot>;
}
