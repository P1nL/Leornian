"use client";

import { BookOpen, CircleCheck, MessageCircle, Route } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { SessionSummary } from "@/lib/session-api";
import type { RecordView } from "@/components/sidebar/RecordList";

export type HistoryKind = "planning" | "planned" | "completed" | "chat";
export type HistoryDisplay = { kinds: ReadonlyMap<string, HistoryKind>; all: boolean };

export function HistoryIcon({ kind, all }: { kind: HistoryKind; all: boolean }) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  if (!all && (kind === "chat" || kind === "planned")) return null;
  const Icon = { planning: Route, planned: BookOpen, completed: CircleCheck, chat: MessageCircle }[kind];
  const label = zh ? { planning: "规划中", planned: "已有路线", completed: "已完成", chat: "对话" }
    : { planning: "Planning", planned: "Study", completed: "Completed", chat: "Chat" };
  return <Icon size={16} strokeWidth={1.6} className="shrink-0 text-muted-foreground" role="img" aria-label={label[kind]} />;
}

export function historyPeriod(seconds: number, today = new Date()) {
  const date = new Date(seconds * 1000);
  const day = (value: Date) => Date.UTC(value.getFullYear(), value.getMonth(), value.getDate());
  const age = (day(today) - day(date)) / 86400000;
  return age <= 0 ? 0 : age === 1 ? 1 : age <= 7 ? 2 : age <= 30 ? 3 : 4;
}

export function HistoryGroups({ rows, view, time, renderRow, lead, empty }: {
  rows: readonly SessionSummary[];
  view: RecordView;
  time: (row: SessionSummary) => number;
  renderRow: (row: SessionSummary) => ReactNode;
  lead: { label: string; rows: readonly SessionSummary[] };
  empty: ReactNode;
  animateRows?: boolean;
}) {
  const { i18n } = useTranslation();
  const labels = i18n.language.startsWith("zh") ? ["今天", "昨天", "过去 7 天", "过去 30 天", "更早"]
    : ["Today", "Yesterday", "Previous 7 days", "Previous 30 days", "Earlier"];
  const sentinel = useRef<HTMLDivElement>(null);
  const more = useRef(view.more);
  more.current = view.more;
  const hasMore = rows.length > view.limit;
  useEffect(() => {
    const node = sentinel.current;
    if (!node) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting) && !node.closest("[inert]")) {
        observer.disconnect();
        more.current();
      }
    }, { root: node.closest("[data-history-scroll]"), rootMargin: "0px 0px 180px" });
    observer.observe(node);
    return () => observer.disconnect();
  }, [view.limit, hasMore, view.query, view.sort]);
  const today = new Date();
  const groups = Map.groupBy(rows.slice(0, view.limit), row => historyPeriod(time(row), today));
  return <>
    {lead.rows.length > 0 && <section className="dt-record-group">
      <h2>{lead.label}</h2>{lead.rows.map(renderRow)}
    </section>}
    {Array.from(groups, ([period, group]) => <section key={period} className="dt-record-group">
      <h2>{labels[period]}</h2>{group.map(renderRow)}
    </section>)}
    {!rows.length && !lead.rows.length && empty}
    {hasMore && <div ref={sentinel} className="h-px" aria-hidden />}
  </>;
}
