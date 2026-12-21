"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowLeft, ChevronDown, File, FilePlus2, FileText, Folder, FolderOpen, Search, X,
} from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { useTranslation } from "react-i18next";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { connectLearner, courseHost } from "./course-host";
import { setupRead, setupWrite } from "./first-run-client";
import { chooseLocalWork } from "./local-works";
import { SlidingPane } from "./SlidingPane";
import { LoadProgress } from "./LoadProgress";
import type { CourseStudy } from "./study-contract";
import type { WorkBar, WorkTarget } from "./WorkSurface";
import WorkEditor from "./WorkEditor";
import styles from "./WorkSurface.module.css";

type Work = components["schemas"]["WorkSummary"];
type Link = components["schemas"]["WorkLink"];

function sameLink(a: Link, b: Link) {
  return a.plan_id === b.plan_id && a.plan_revision === b.plan_revision && a.node_key === b.node_key;
}

export default function WorkDrawer({ target, course, setBar, close }: {
  target: WorkTarget;
  course?: CourseStudy;
  setBar: (value?: WorkBar) => void;
  close: () => void;
}) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const scope = useActiveWorkspaceId();
  const [items, setItems] = useState<Work[]>([]);
  const [work, setWork] = useState<Work>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const [courseOnly, setCourseOnly] = useState(!!target.course);
  const [node, setNode] = useState("");
  const action = useRef(0);
  const flushRef = useRef<() => Promise<void>>(async () => {});
  const heading = useRef<HTMLHeadingElement>(null);
  const outline = course?.outline?.confirmed ? course.outline : undefined;
  const nodeId = node || outline?.currentNode || outline?.points[0]?.id;
  const link: Link | undefined = outline?.planId && nodeId
    ? { plan_id: outline.planId, plan_revision: outline.revision, node_key: nodeId }
    : undefined;
  const selected = work?.links.find(item => link && sameLink(item, link));

  const run = useCallback(async (request: () => Promise<Work | Work[] | void>) => {
    const index = ++action.current;
    setBusy(true);
    setError("");
    try {
      const value = await request();
      if (index !== action.current) return;
      if (Array.isArray(value)) {
        setItems(value);
        setWork(undefined);
        setBar(undefined);
      } else if (value) {
        setWork(value);
        setItems(prev => [value, ...prev.filter(item => item.id !== value.id)]);
      }
    } catch (e) {
      if (index === action.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (index === action.current) setBusy(false);
    }
  }, [setBar]);

  const open = useCallback((selection: WorkTarget) => run(async () => {
    await connectLearner(courseHost(scope));
    if (selection.path) return setupWrite<Work>("v1/host/open", "POST", { path: selection.path });
    if (selection.id) return setupWrite<Work>(`v1/works/${selection.id}/open`, "POST", {});
    return setupRead<Work[]>("v1/works");
  }), [scope, run]);
  useEffect(() => {
    let stale = false;
    void Promise.resolve().then(async () => {
      if (stale) return;
      try {
        await flushRef.current();
        if (!stale) await open(target);
      } catch (e) { if (!stale) setError(String(e)); }
    });
    return () => { stale = true; };
  }, [target, open]);
  useLayoutEffect(() => { heading.current?.focus({ preventScroll: true }); }, [work?.id]);

  async function leave(home: boolean) {
    if (busy && work) return;
    try {
      await flushRef.current();
      if (home) {
        setQuery("");
        await open({});
      } else close();
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }

  function bind() {
    if (!work || !link) return;
    void run(async () => {
      await flushRef.current();
      return setupRead<Work>(`v1/works/${work.id}/links`, {
        method: selected ? "DELETE" : "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(link),
      });
    });
  }
  function create() {
    const title = zh ? "未命名作品" : "Untitled";
    void run(() => setupWrite<Work>("v1/works", "POST", { title, link }, crypto.randomUUID()));
  }
  async function choose(folder: boolean) {
    try {
      const path = await chooseLocalWork(folder);
      if (path) await open({ path });
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }
  async function detach() {
    if (!work) return;
    await run(async () => {
      await flushRef.current();
      const response = await fetch(`/leornian/v1/host/works/${work.id}`, { method: "DELETE" });
      if (!response.ok) throw Error((await response.json()).message || String(response.status));
      return setupRead<Work[]>("v1/works");
    });
  }
  const filtered = items.filter(item => (!courseOnly || !outline?.planId
    || item.links.some(l => l.plan_id === outline.planId))
    && item.title.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const showAll = all || !!query || courseOnly;
  const back = zh ? "返回作品首页" : "Back to works";
  const library = zh ? "作品" : "Works";
  const dismiss = zh ? "关闭作品" : "Close works";

  return <div className={styles.drawer} onKeyDown={event => {
    if (event.key === "Escape" && !event.defaultPrevented && !event.nativeEvent.isComposing) {
      const menu = (event.target as HTMLElement).closest("details[open]");
      event.preventDefault();
      if (menu) menu.removeAttribute("open");
      else void leave(false);
    }
  }}>
    <header className={styles.header}>
      {work && <button aria-label={back} title={back} onClick={() => void leave(true)}>
        <ArrowLeft size={18} />
      </button>}
      <h2 ref={heading} tabIndex={-1} className="min-w-0 flex-1 truncate text-sm font-medium outline-none">
        {work?.title ?? library}
      </h2>
      {work && link && outline && <details className={styles.menu}>
        <summary>{selected ? outline.points.find(p => p.id === nodeId)?.name : zh ? "关联课程" : "Link course"}
          <ChevronDown size={14} /></summary>
        <div>
          <select value={nodeId} aria-label={zh ? "学习节点" : "Lesson"} onChange={ev => {
            const next = ev.target.value;
            void run(async () => { await flushRef.current(); setNode(next); });
          }}>
            {outline.points.map(point => <option key={point.id} value={point.id}>{point.name}</option>)}
          </select>
          <button disabled={busy} onClick={bind}>
            {selected ? (zh ? "解除节点关联" : "Unlink lesson") : (zh ? "关联此节点" : "Link lesson")}
          </button>
        </div>
      </details>}
      {work?.kind === "local" && <details className={styles.menu}>
        <summary aria-label={zh ? "作品管理" : "Manage work"}>···</summary>
        <div>
          <p className="px-2 py-1 text-xs text-muted-foreground">
            {zh ? "解除后撤销访问权限，保留磁盘文件。" : "Revoke access and keep the files on disk."}
          </p>
          <button disabled={busy} onClick={() => void detach()}>{zh ? "解除本地关联" : "Disconnect local work"}</button>
        </div>
      </details>}
      <button aria-label={dismiss} title={dismiss} data-close-work onClick={() => void leave(false)}><X size={18} /></button>
    </header>
    {error && <p className={styles.error} role="alert">{error}</p>}
    <div className="relative min-h-0 flex-1 overflow-hidden">
      {busy && <LoadProgress overlay label={zh ? "正在打开作品" : "Opening works"} />}
      <SlidingPane paneKey={work?.id ?? "home"} order={work ? 1 : 0}>
        {work ? <WorkEditor key={`${work.id}:${JSON.stringify([selected, work.links])}`} work={work}
          initialFile={target.id === work.id ? target.file : undefined}
          outline={outline} link={selected} flushRef={flushRef}
          zh={zh} setBar={setBar} setWork={setWork} /> : <section className={styles.library}>
          <div className={styles.catalog}>
            <div className={styles.actions}>
              <button disabled={busy} onClick={create}><FilePlus2 size={17} />{zh ? "创建作品" : "Create work"}</button>
              <button disabled={busy} onClick={() => void choose(true)}>
                <FolderOpen size={17} />{zh ? "打开本地作品" : "Open local work"}
              </button>
              <button disabled={busy} onClick={() => void choose(false)}>
                <File size={16} />{zh ? "打开文件" : "Open file"}
              </button>
            </div>
            <label className={styles.search}>
              <Search size={16} />
              <input type="search" placeholder={zh ? "查找作品" : "Search works"}
                value={query} onChange={ev => setQuery(ev.target.value)} />
            </label>
            <div className="flex flex-wrap items-center gap-3 py-3 text-xs text-muted-foreground">
              <h3 className="flex-1">{courseOnly && link ? (zh ? "课程作品" : "Course works")
                : showAll ? (zh ? "全部作品" : "All works") : (zh ? "最近打开" : "Recent")}</h3>
              {link && <button onClick={() => setCourseOnly(!courseOnly)}>
                {courseOnly ? (zh ? "查看全部" : "Show all") : (zh ? "仅本课" : "This course")}
              </button>}
              {!query && !courseOnly && <button onClick={() => setAll(!all)}>
                {all ? (zh ? "最近打开" : "Recent") : (zh ? "查看全部" : "Show all")}
              </button>}
            </div>
            {!busy && !filtered.length && <p className="py-6 text-sm text-muted-foreground">
              {query ? (zh ? "没有匹配的作品" : "No matching works") : (zh ? "暂无作品" : "No works yet")}
            </p>}
            {(showAll ? filtered : filtered.slice(0, 8)).map(item => <button key={item.id} className={styles.item}
              disabled={busy} onClick={() => void open({ id: item.id })}>
              {item.kind === "local" ? <Folder size={16} /> : <FileText size={16} />}
              <span className="min-w-0 flex-1 truncate text-left">{item.title}</span>
              <time className="text-xs text-muted-foreground" dateTime={item.opened_at}>
                {new Date(item.opened_at).toLocaleDateString()}
              </time>
            </button>)}
          </div>
        </section>}
      </SlidingPane>
    </div>
  </div>;
}
