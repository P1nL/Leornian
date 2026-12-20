"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ActivityFold, ActivityRow, FoldCaret, StatusDot, type ActivityState } from "@/components/activity";
import type { CourseMaterialProgress, CourseSession, MaterialReading } from "./study-contract";

type Step = NonNullable<CourseMaterialProgress["steps"]>[number];
type Observe = CourseSession["observeMaterial"];
type Language = 0 | 1;
const names = {
  sources: ["选择资料", "Select sources"], acquisition: ["获取正文", "Fetch sources"],
  parsing: ["解析正文", "Parse text"], ocr: ["识别图文", "Recognize images"],
  quality: ["检查内容", "Check content"], chunking: ["分段整理", "Split text"],
  embedding: ["生成向量", "Generate embeddings"], indexing: ["建立索引", "Build index"],
  retrieval: ["核对教材依据", "Check evidence"],
} as const satisfies Record<Step["key"], readonly [string, string]>;
const groups = [
  { title: ["获取资料", "Get materials"], keys: ["sources", "acquisition"] },
  { title: ["解析与整理", "Process materials"], keys: ["parsing", "ocr", "quality", "chunking", "embedding", "indexing"] },
  { title: ["检索与核对", "Retrieve and check"], keys: ["retrieval"] },
] as const satisfies readonly { title: readonly [string, string]; keys: readonly Step["key"][] }[];
const states = {
  completed: ["已完成", "Done"], running: ["进行中", "In progress"], pending: ["待处理", "Pending"],
  waiting: ["等待中", "Waiting"], unknown: ["待确认", "Unconfirmed"], cancelled: ["已停止", "Stopped"],
} as const;
const tones: Record<Step["status"], ActivityState> = {
  completed: "done", running: "running", pending: "done", waiting: "awaiting", unknown: "awaiting", cancelled: "error",
};

function useLanguage(): Language {
  const { i18n } = useTranslation();
  return (i18n.resolvedLanguage || i18n.language || "zh").startsWith("zh") ? 0 : 1;
}

export function useMaterialReading(id?: string, observe?: Observe, live = true) {
  const [result, setResult] = useState<{ id: string; observe: Observe; value: MaterialReading }>();
  useEffect(() => {
    if (id && observe) return observe(id, value => setResult({ id, observe, value }), live);
  }, [id, observe, live]);
  return result && result.id === id && result.observe === observe ? result.value : undefined;
}

function currentStep(steps: readonly Step[]) {
  for (const state of ["unknown", "waiting", "running"] as const) {
    const step = steps.find(item => item.status === state);
    if (step) return step;
  }
}

function count(step: Step, language: Language) {
  if (!step.total) return "";
  const units = { chunks: ["段", "chunks"], checks: ["组", "checks"], documents: ["份", "documents"] };
  return `${step.completed}/${step.total} ${units[step.unit ?? "documents"][language]}`;
}

function summary(reading: MaterialReading | undefined, language: Language) {
  const progress = reading?.progress, zh = language === 0;
  if (reading?.unavailable) return zh ? "暂时无法读取资料进度" : "Progress unavailable";
  if (!progress) return zh ? "正在读取资料进度" : "Loading progress";
  if (progress.status === "ready") return zh ? "资料已就绪" : "Materials ready";
  if (progress.status === "cancelled") return zh ? "资料处理已停止" : "Preparation stopped";
  if (progress.status === "blocked_unknown") return zh ? "资料处理结果待确认" : "Result unconfirmed";
  if (progress.status === "waiting_config") {
    if (progress.reason_code === "ocr_configuration_required") return zh ? "等待配置图文识别" : "Image recognition needs setup";
    if (progress.reason_code === "dt_search_unavailable") return zh ? "等待配置搜索引擎" : "Search needs setup";
    return zh ? "等待模型配置" : "Waiting for model setup";
  }
  if (progress.status === "waiting_dependency") {
    if (progress.reason_code === "material_discovery_exhausted") return zh ? "未找到足够的资料" : "Not enough evidence found";
    if (progress.reason_code === "node_material_review_failed") return zh ? "资料核对未完成" : "Evidence check incomplete";
    return zh ? "等待补齐资料" : "Waiting for materials";
  }
  if (progress.status === "idle") return zh ? "暂无资料处理记录" : "No preparation recorded";
  const step = currentStep(progress.steps ?? []);
  return step ? (zh ? `正在${names[step.key][0]}` : names[step.key][1]) : zh ? "正在准备资料" : "Preparing materials";
}

export function MaterialTraceRow({ id, observe, onOpen, recorded = false }: {
  id: string; observe: Observe; onOpen: (id: string) => void; recorded?: boolean;
}) {
  const language = useLanguage(), reading = useMaterialReading(id, observe), progress = reading?.progress;
  if (progress?.status === "idle" && !recorded) return null;
  const step = currentStep(progress?.steps ?? []), title = summary(reading, language);
  const running = !reading?.unavailable && progress?.status === "processing";
  const tone = reading?.unavailable ? "awaiting" : progress?.status === "cancelled" ? "error"
    : progress?.status === "ready" || progress?.status === "idle" ? "done" : running ? "running" : "awaiting";
  const detail = !reading?.unavailable && step && (step.unit !== "documents" || progress?.current_documents) ? count(step, language) : "";
  return <ActivityRow state={tone} title={
    <button type="button" onClick={() => onOpen(id)} title={language ? "Open in Activity" : "在活动中查看"}
      className="group inline-flex w-full items-baseline gap-2 rounded-sm text-left hover:text-foreground focus-visible:outline-ring">
      <span className={running ? "dt-breathing-text motion-reduce:animate-none" : ""}>{title}</span>
      {detail && <span className="text-xs font-normal tabular-nums text-muted-foreground">{detail}</span>}
      <ChevronRight size={13} aria-hidden className="self-center opacity-40 group-hover:opacity-100" />
    </button>
  } />;
}

function MaterialGroup({ group, progress, language }: {
  group: typeof groups[number]; progress: CourseMaterialProgress; language: Language;
}) {
  const [expanded, setExpanded] = useState<boolean | null>(null);
  const keys: readonly string[] = group.keys;
  const steps = (progress.steps ?? []).filter(step => keys.includes(step.key));
  if (!steps.length) return null;
  const active = currentStep(steps);
  const state = progress.status === "cancelled" && !steps.every(step => step.status === "completed") ? "cancelled"
    : active?.status ?? (steps.every(step => step.status === "completed") ? "completed" : "pending");
  const open = expanded ?? !!active;
  const documents = (progress.documents ?? []).filter(doc => keys.includes(doc.phase));
  return <div>
    <button type="button" aria-expanded={open} onClick={() => setExpanded(!open)}
      className="group/act flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-sm hover:bg-muted focus-visible:outline-ring">
      <StatusDot state={tones[state]} /><span className="flex-1">{group.title[language]}</span>
      <span className="text-xs text-muted-foreground">{states[state][language]}</span><FoldCaret open={open} />
    </button>
    <ActivityFold open={open} className="ms-4 border-s border-border ps-3">
      {steps.map(step => <ActivityRow key={step.key} state={tones[step.status]} title={names[step.key][language]}
        detail={step.status === "running" && (step.unit !== "documents" || progress.current_documents)
          ? count(step, language) || states.running[language] : states[step.status][language]} />)}
      {!!documents.length && <ul className="space-y-1 py-1 text-xs text-muted-foreground">
        {documents.map((doc, index) => <li key={`${doc.title}:${index}`} className="break-words">
          {doc.title}{steps.length > 1 && ` · ${names[doc.phase as Step["key"]]?.[language] ?? doc.phase}`}
        </li>)}
      </ul>}
    </ActivityFold>
  </div>;
}

export function MaterialActivityPanel({ id, observe, focusRequest }: {
  id: string; observe: Observe; focusRequest: number;
}) {
  const language = useLanguage(), reading = useMaterialReading(id, observe), progress = reading?.progress;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    const element = heading.current;
    if (!element || !focusRequest) return;
    const panel = element.closest('[role="dialog"][data-open]');
    if (!panel || panel.getAttribute("data-open") === "true") { element.focus(); return; }
    const opening = new MutationObserver(() => {
      if (panel.getAttribute("data-open") === "true") { element.focus(); opening.disconnect(); }
    });
    opening.observe(panel, { attributes: true, attributeFilter: ["data-open"] });
    return () => opening.disconnect();
  }, [focusRequest]);
  return <section aria-label={language ? "Learning materials" : "学习资料"}>
    <h2 ref={heading} tabIndex={-1} className="px-1.5 pb-1.5 text-xs font-medium text-muted-foreground outline-none">
      {language ? "Learning materials" : "学习资料"}
    </h2>
    <div className="rounded-xl bg-[color-mix(in_srgb,var(--muted)_45%,transparent)] p-1.5">
      <p role="status" className={progress?.status === "processing" && !reading?.unavailable && currentStep(progress.steps ?? [])
        ? "sr-only" : "px-2 py-1 text-xs text-muted-foreground"}>{summary(reading, language)}</p>
      {progress && !reading?.unavailable && groups.map(group =>
        <MaterialGroup key={group.keys[0]} group={group} progress={progress} language={language} />)}
    </div>
  </section>;
}
