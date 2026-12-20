"use client";

import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useReducedMotion } from "framer-motion";
import { useTranslation } from "react-i18next";
import { RecordHeader, useRecordView, type RecordView } from "@/components/sidebar/RecordList";
import { browserStorage } from "@/shared/storage";
import type { SessionSummary } from "@/lib/session-api";
import { SlidingPane } from "./SlidingPane";
import { slideEase } from "./slide";
import styles from "./ProductSidebar.module.css";

const filters = ["all", "study", "chat"] as const;
type Filter = typeof filters[number];
const filterKey = "leornian.history.filter";
const pageSize = 30;

export function HomeHistory({ study, chats, enabled, status, children }: {
  study: SessionSummary[];
  chats: SessionSummary[];
  enabled: boolean;
  status?: ReactNode;
  children: (rows: SessionSummary[], view: RecordView, filter: Filter) => ReactNode;
}) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const title = zh ? "历史记录" : "History";
  const labels = zh ? ["全部", "学习", "对话"] : ["All", "Study", "Chat"];
  const id = useId();
  const view = useRecordView("deeptutor.navigation.chats.sort");
  const [selection, setFilter] = useState<Filter | null>(null);
  const [backward, setBackward] = useState<boolean | null>(null);
  const filter = selection ?? "all";
  const positions = useRef({ all: 0, study: 0, chat: 0 });
  const rows = filter === "study" ? study : filter === "chat" ? chats : [...study, ...chats];
  const index = filters.indexOf(filter);
  const choose = (value: Filter) => {
    if (value === filter) return;
    setBackward(filters.indexOf(value) < index);
    setFilter(value);
    browserStorage.writeRaw("local", filterKey, value);
  };
  useLayoutEffect(() => {
    const saved = browserStorage.readRaw("local", filterKey);
    setFilter(saved === "study" || saved === "chat" ? saved : "all");
  }, []);
  useLayoutEffect(() => {
    positions.current = { all: 0, study: 0, chat: 0 };
  }, [view.sort, view.query]);
  return <section aria-label={title} className={`${styles.history} dt-session-section`}>
    <RecordHeader inlineSearch title={title} view={view} searchLabel={zh ? "搜索历史记录" : "Search history"} />
    <div className={styles.filters} role="tablist" aria-label={zh ? "筛选历史记录" : "Filter history"}
      data-filter={filter} data-backward={backward} data-moving={enabled && backward !== null}>
      {filters.map((value, position) => <button key={value} type="button" role="tab"
        id={`${id}-${value}`} aria-selected={filter === value} tabIndex={filter === value ? 0 : -1}
        aria-controls={filter === value ? `${id}-list-${value}` : undefined}
        onClick={() => choose(value)} onKeyDown={event => {
          const next = event.key === "ArrowRight" ? (index + 1) % filters.length
            : event.key === "ArrowLeft" ? (index + filters.length - 1) % filters.length
            : event.key === "Home" ? 0 : event.key === "End" ? filters.length - 1 : index;
          if (next === index) return;
          event.preventDefault();
          choose(filters[next]);
          document.getElementById(`${id}-${filters[next]}`)?.focus();
        }}>{labels[position]}</button>)}
    </div>
    {status}
    <div className="relative -mx-[10px] min-h-0 flex-1 overflow-clip">
      {selection && <SlidingPane paneKey={filter} order={index} enabled={enabled}
        id={`${id}-list-${filter}`} labelledBy={`${id}-${filter}`}>
        <HistoryResults view={view} position={positions.current[filter]} remember={value => { positions.current[filter] = value; }}>
          {current => children(rows, current, filter)}
        </HistoryResults>
      </SlidingPane>}
    </div>
  </section>;
}

function HistoryResults({ view, position, remember, children }: {
  view: RecordView; position: number; remember: (value: number) => void;
  children: (current: RecordView) => ReactNode;
}) {
  const reduced = useReducedMotion();
  const scroller = useRef<HTMLDivElement>(null);
  const results = useRef<HTMLDivElement>(null);
  const [limit, setLimit] = useState(() => Math.max(pageSize, Math.ceil(position / 36) + pageSize));
  const [query, setQuery] = useState(view.query);
  const previous = useRef({ query, sort: view.sort });
  const animation = useRef<Animation | null>(null);
  useLayoutEffect(() => {
    const node = scroller.current!;
    if (!position) return;
    const restore = () => { node.scrollTop = position; };
    restore();
    if (node.scrollHeight > node.clientHeight) return;
    const observer = new MutationObserver(() => {
      if (node.scrollHeight <= node.clientHeight) return;
      restore();
      observer.disconnect();
    });
    observer.observe(node, { childList: true, subtree: true });
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    const node = results.current!;
    const changed = previous.current.query !== query;
    if (changed || previous.current.sort !== view.sort) {
      scroller.current!.scrollTop = 0;
      setLimit(pageSize);
    }
    previous.current = { query, sort: view.sort };
    const running = animation.current;
    if (!running && !changed && query === view.query) return;
    const opacity = Number(getComputedStyle(node).opacity);
    running?.cancel();
    animation.current = null;
    if (reduced || !node.animate) {
      setQuery(view.query);
      return;
    }
    const outgoing = query !== view.query;
    const motion = node.animate([{ opacity: changed ? 0 : opacity }, { opacity: outgoing ? 0 : 1 }],
      { duration: outgoing ? Math.max(1, opacity * 90) : 140, easing: slideEase, fill: "both" });
    animation.current = motion;
    void motion.finished.then(() => {
      if (animation.current !== motion) return;
      if (outgoing) setQuery(view.query);
      else {
        motion.cancel();
        animation.current = null;
      }
    }, () => {});
  }, [view.query, query, view.sort, reduced]);
  useLayoutEffect(() => () => animation.current?.cancel(), []);
  return <div ref={scroller} data-history-scroll="" className={styles.historyScroll} onScroll={event => {
    if (!event.currentTarget.closest("[inert]")) remember(event.currentTarget.scrollTop);
  }}>
    <div ref={results} data-sidebar-load="" inert={query !== view.query}>
      {children({ ...view, query, limit, more: () => setLimit(value => value + pageSize) })}
    </div>
  </div>;
}
