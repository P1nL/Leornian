"use client";

import { useEffect, useState } from "react";
import type { StreamEvent } from "@/features/chat/model/protocol";
import type { components } from "./shared/course-contracts";

type Passage = components["schemas"]["MaterialEvidence"];

function Excerpts({ sessionId, runId }: { sessionId: string; runId: string }) {
  const [content, setContent] = useState<Passage[] | null>();
  useEffect(() => {
    const controller = new AbortController();
    const path = `/leornian/v1/dialogues/${encodeURIComponent(sessionId)}/runs/${runId}/passages`;
    void fetch(path, { signal: controller.signal, cache: "no-store" }).then(async result => {
      if (!result.ok) return null;
      return await result.json() as Passage[];
    }).then(rows => {
      if (!controller.signal.aborted) setContent(rows);
    }).catch(() => {
      if (!controller.signal.aborted) setContent(null);
    });
    return () => controller.abort();
  }, [sessionId, runId]);
  if (content === undefined) return <span role="status">正在核对教材版本…</span>;
  if (!content?.length) return <span role="status">原文当前不可用，请检查版本和阅读权限。</span>;
  return <>{content.map(({ ref, title, source_page, section_path, text }) =>
    <section className="my-3" key={`${ref.block_id}:${ref.span.start}`}>
      <h4 className="font-medium">{[title, ...section_path, source_page ? `第 ${source_page} 页` : ""]
        .filter(Boolean).join(" · ")}</h4>
      <p className="text-xs text-muted-foreground">
        版本 {ref.document_revision} · 字符 {ref.span.start}–{ref.span.end}
      </p>
      <div className="mt-2 whitespace-pre-wrap break-words border-l-2 pl-3">{text}</div>
    </section>)}</>;
}

export function DialoguePassages({ sessionId, events }: { sessionId?: string | null; events: StreamEvent[] }) {
  const [open, setOpen] = useState(false);
  if (!sessionId) return null;
  const runId = events.flatMap(event =>
    event.type === "sources" && Array.isArray(event.metadata.sources) ? event.metadata.sources : []
  ).find(source => source?.presentation === "course_material")?.dialogue_run;
  if (typeof runId !== "string" || !/^[a-f0-9-]{36}$/i.test(runId)) return null;
  return <details className="my-2 text-sm" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer text-muted-foreground">核对教材原文</summary>
    {open && <Excerpts key={`${sessionId}:${runId}`} sessionId={sessionId} runId={runId} />}
  </details>;
}
