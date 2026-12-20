"use client";

import { useId, useState } from "react";
import { BookOpen } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useCourseRead } from "./useCourseRead";
import { LoadProgress } from "./LoadProgress";
import type { components } from "./shared/course-contracts";

type Schema = components["schemas"];
type Reference = { document?: string; revision?: number; block: string; start: number; end: number };
const uuid = "[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}";
const locator = new RegExp(
  "(```[\\s\\S]*?```|~~~[\\s\\S]*?~~~|`[^`\\n]+`)|" +
  `(?:document\\s+(${uuid})\\s*第\\s*(\\d+)\\s*版[，,]\\s*)?` +
  `\\bblock\\s+(${uuid})[，,]\\s*字符\\s*(\\d+)\\s*[-–—~至]\\s*(\\d+)`, "gi",
);

export function courseCitations(text: string) {
  const refs: Reference[] = [];
  const content = text.replace(locator, (raw, code, document, revision, block, start, end) => {
    if (code || Number(start) >= Number(end)) return raw;
    const ref = { document: document?.toLowerCase(), revision: revision ? Number(revision) : undefined,
      block: block.toLowerCase(), start: Number(start), end: Number(end) };
    const index = refs.findIndex(item => item.block === ref.block && item.document === ref.document &&
      item.revision === ref.revision && item.start === ref.start && item.end === ref.end);
    return `〔${index < 0 ? refs.push(ref) : index + 1}〕`;
  });
  return { content, refs };
}

function Passage({ selectionId, demandId, reference, zh }: {
  selectionId: string; demandId: string; reference: Reference; zh: boolean;
}) {
  const { data, error } = useCourseRead<Schema["MaterialSelection"]>(`/v1/material-selections/${selectionId}`);
  if (!data && !error) return <LoadProgress label={zh ? "正在读取原文…" : "Loading passage…"} />;
  const matches = data?.demand_id === demandId && data.id === selectionId
    ? data.evidence.filter(({ ref }) => ref.block_id === reference.block &&
      (!reference.document || (ref.document_id === reference.document && ref.document_revision === reference.revision)) &&
      ref.span.start === reference.start && ref.span.end === reference.end) : [];
  if (matches.length !== 1) return <>{zh ? "当前无法核对这条原文。" : "This passage could not be verified."}</>;
  const item = matches[0];
  return <div className="dt-load-result">
    <p className="font-medium">{[item.title, ...item.section_path.filter(section => section !== item.title),
      item.source_page != null && (zh ? `第 ${item.source_page} 页` : `p. ${item.source_page}`)].filter(Boolean).join(" · ")}</p>
    <blockquote className="mt-2 whitespace-pre-wrap break-words">{item.text}</blockquote>
  </div>;
}

function Source({ demandId, reference, zh }: { demandId: string; reference: Reference; zh: boolean }) {
  const { data, error } = useCourseRead<Schema["MaterialDiscovery"]>(`/v1/material-demands/${demandId}/discovery`);
  if (!data && !error) return <LoadProgress label={zh ? "正在读取出处…" : "Loading source…"} />;
  if (data?.demand_id !== demandId || data.status !== "ready" || !data.selection_id)
    return <>{zh ? "这次回复的资料暂不可用。" : "Sources for this reply are unavailable."}</>;
  return <Passage demandId={demandId} selectionId={data.selection_id} reference={reference} zh={zh} />;
}

export function CourseCitations({ demandId, refs }: { demandId: string; refs: Reference[] }) {
  const [active, setActive] = useState<number | null>(null);
  const id = useId();
  const { i18n } = useTranslation();
  const zh = (i18n.resolvedLanguage || i18n.language).startsWith("zh");
  return <div className="mt-3 text-sm">
    <div className="flex flex-wrap gap-2">
      {refs.map((ref, index) => <button key={`${ref.block}:${index}`} type="button"
        aria-expanded={active === index} aria-controls={id}
        onClick={() => setActive(active === index ? null : index)}
        className="inline-flex items-center gap-1.5 rounded-md border border-border px-2 py-1 text-xs hover:bg-muted aria-expanded:bg-muted focus-visible:outline-ring">
        <BookOpen size={14} aria-hidden />{zh ? "出处" : "Source"} {index + 1}
      </button>)}
    </div>
    <div id={id} aria-live="polite">
      {active !== null && refs[active] && <div className="mt-3 border-s-2 border-border ps-3 leading-6">
        <Source demandId={demandId} reference={refs[active]} zh={zh} />
      </div>}
    </div>
  </div>;
}
