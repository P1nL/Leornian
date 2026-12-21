"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, File, FilePlus, Folder, History, MessageSquareQuote, RefreshCw, Undo2, X } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { setupRead, setupWrite } from "./first-run-client";
import { WorkContent } from "./WorkContent";
import WorkDiscussion, { type WorkReference } from "./WorkDiscussion";
import { CompareSuggestion, WorkHistory, WorkNotes, type WorkEditorProps, type WorkNotesValue } from "./WorkEditor";
import { fileSelection, mergeWorkText, replaceSelection } from "./work-text";
import styles from "./WorkSurface.module.css";

type Schema = components["schemas"];
type LocalText = Schema["LocalText"];
type Tree = Schema["LocalTree"];
const emptyNotes: WorkNotesValue = {
  scope: "local", assistance: "unknown", decisions: "", verification: "", assistance_details: "", sources: "",
};
const binary = /\.(?:pdf|png|webp|jpe?g)$/i;
const canPreview = /\.(?:csv|tsv|json|txt|md|markdown|tex)$/i;
const nameOf = (path: string) => path.split("/").pop();

function FolderTree({ tree, base, active, select, report, reload }: {
  tree: Tree; base: string; active: string; select: (path: string) => void;
  report: (message: string) => void; reload: number;
}) {
  const [expanded, update] = useState<Record<string, Tree>>({});
  useEffect(() => {
    let available = true;
    const paths = Object.keys(expanded);
    if (active.startsWith(tree.path ? tree.path + "/" : "")) {
      const parent = tree.entries.find(item => item.directory && active.startsWith(item.path + "/"));
      if (parent && !paths.includes(parent.path)) paths.push(parent.path);
    }
    for (const path of paths) {
      void setupRead<Tree>(`${base}/tree?path=${encodeURIComponent(path)}`).then(value => {
        if (available) update(current => ({ ...current, [path]: value }));
      }).catch(e => { if (available) report(String(e)); });
    }
    return () => { available = false; };
    // Expansion has its own click handler. Repeat reads only on disk refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reload, base]);
  async function toggle(path: string) {
    if (expanded[path]) {
      update(current => {
        const next = { ...current };
        delete next[path];
        return next;
      });
      return;
    }
    try {
      const child = await setupRead<Tree>(`${base}/tree?path=${encodeURIComponent(path)}`);
      update(current => ({ ...current, [path]: child }));
    } catch (e) { report(String(e)); }
  }
  return <ul>
    {tree.entries.map(item => <li key={item.path}>
      <button title={item.path} aria-expanded={item.directory ? !!expanded[item.path] : undefined}
        aria-current={item.path === active || undefined}
        onClick={() => item.directory ? void toggle(item.path) : select(item.path)}>
        {item.directory ? expanded[item.path] ? <ChevronDown size={14} /> : <ChevronRight size={14} />
          : <File size={13} />}
        <span className="truncate">{item.name}</span>
      </button>
      {expanded[item.path] && <FolderTree tree={expanded[item.path]} base={base} active={active}
        select={select} report={report} reload={reload} />}
    </li>)}
  </ul>;
}

function MediaPreview({ base, path }: { base: string; path: string }) {
  const url = `/leornian/${base}/preview?path=${encodeURIComponent(path)}`;
  if (/\.pdf$/i.test(path)) return <iframe title={path} src={url} className={styles.media} />;
  // This authenticated endpoint intentionally disallows image optimizer caching.
  // eslint-disable-next-line @next/next/no-img-element
  return <img className={styles.media} alt={path} src={url} />;
}

type Undo = { path: string; before: string; after: string };
type Draft = { saved: LocalText; text: string };
const errorText = (reason: unknown) => reason instanceof Error ? reason.message : String(reason);

export default function LocalWorkEditor({ work, link, outline, zh, setBar, flushRef, initialFile }: WorkEditorProps) {
  const base = `v1/host/works/${work.id}`;
  const storage = `work:tabs:${work.id}`;
  const [tree, setTree] = useState<Tree>();
  const [tabs, setTabs] = useState<string[]>([]);
  const [path, setPath] = useState("");
  const [draft, setDraft] = useState<Draft>();
  const [error, report] = useState("");
  const [preview, toggle] = useState(false);
  const [conflict, setConflict] = useState<LocalText>();
  const [undo, setUndo] = useState<Undo>();
  const [reference, refer] = useState<WorkReference>();
  const [highlight, select] = useState<Schema["WorkSelection"]>();
  const [suggestion, suggest] = useState<{ ref: WorkReference; replacement: string }>();
  const [git, showGit] = useState<string>();
  const [history, showHistory] = useState(false);
  const [versionId, setVersion] = useState("");
  const [notes, setNotes] = useState(emptyNotes);
  const [revision, reload] = useState(0);
  const [creating, create] = useState(false);
  const [newPath, name] = useState("");
  const [busy, pending] = useState(false);
  const [sidebar, setSidebar] = useState(true);
  const textArea = useRef<HTMLTextAreaElement>(null);
  const current = useRef<Draft | undefined>(undefined);
  const writing = useRef<Promise<void> | null>(null);
  const navigation = useRef(0);
  const failed = useRef<Schema["LocalEdit"] | undefined>(undefined);
  const publishKey = useRef("");
  const read = useCallback((file: string) =>
    setupRead<LocalText>(`${base}/file?path=${encodeURIComponent(file)}`), [base]);
  const show = useCallback((saved: LocalText, text = saved.content) => {
    current.current = { saved, text };
    setDraft(current.current);
  }, []);
  const write = useCallback(async () => {
    if (writing.current) return writing.current;
    if (conflict) throw Error(zh ? "请先处理修改冲突。" : "Resolve the conflicting edits first.");
    const persist = async () => {
      while (current.current && current.current.text !== current.current.saved.content) {
        const { saved, text } = current.current;
        const command = failed.current ?? {
          path: saved.path, content: text, expected_revision: saved.revision, command_id: crypto.randomUUID(),
        };
        failed.current = command;
        const response = await fetch(`/leornian/${base}/file`, {
          method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(command),
        });
        const result = await response.json();
        if (response.status === 409 && result.code === "stale_version") {
          failed.current = undefined;
          const disk = await read(saved.path);
          const combined = mergeWorkText(saved.content, current.current.text, disk.content);
          if (combined === undefined) {
            setConflict(disk);
            throw Error(result.message);
          }
          show(disk, combined);
          continue;
        }
        if (!response.ok) {
          if (response.status < 500) failed.current = undefined;
          throw Error(result.message || `HTTP ${response.status}`);
        }
        failed.current = undefined;
        show(result, current.current.text);
      }
      report("");
    };
    writing.current = persist().finally(() => { writing.current = null; });
    return writing.current;
  }, [base, read, show, conflict, zh]);
  useLayoutEffect(() => { flushRef.current = write; }, [flushRef, write]);
  const dirty = !!draft && draft.text !== draft.saved.content;
  useEffect(() => {
    if (!dirty || conflict || error) return;
    const timer = window.setTimeout(() => { void write().catch(e => report(errorText(e))); }, 900);
    return () => window.clearTimeout(timer);
  }, [dirty, conflict, error, draft, write]);
  function remember() {
    const area = textArea.current;
    if (!area || !path) return;
    sessionStorage.setItem(`${storage}:${path}`, JSON.stringify([area.scrollTop, area.selectionStart, area.selectionEnd]));
  }
  useLayoutEffect(() => {
    const area = textArea.current;
    if (!area || !path) return;
    const value = sessionStorage.getItem(`${storage}:${path}`);
    if (!value) return;
    const [top, start, end] = JSON.parse(value);
    area.setSelectionRange(start, end);
    area.scrollTop = top;
  }, [path, preview, storage, history, git]);
  async function open(file: string, remove?: string) {
    const next = ++navigation.current;
    remember();
    try {
      await write();
      if (next !== navigation.current) return;
      const beforeRead = current.current;
      const data = file && !binary.test(file) ? await read(file) : undefined;
      if (next !== navigation.current) return;
      if (current.current !== beforeRead) {
        // The editor stays live while a tab loads. A late reread must not replace new typing.
        if (current.current?.saved.path === file) return;
        await write();
        if (next !== navigation.current) return;
      }
      if (data) show(data);
      else { current.current = undefined; setDraft(undefined); }
      showHistory(false);
      showGit(undefined);
      setPath(file);
      select(undefined);
      setConflict(undefined);
      toggle(false);
      setTabs(items => [...new Set([...items.filter(item => item !== remove), file].filter(Boolean))]);
      if (window.innerWidth < 700 && file) setSidebar(false);
    } catch (e) { report(errorText(e)); }
  }
  useEffect(() => {
    if (!tree) return;
    sessionStorage.setItem(storage, JSON.stringify({ tabs, path }));
  }, [tree, tabs, path, storage]);
  useEffect(() => {
    let mounted = true;
    void setupRead<Tree>(`${base}/tree`).then(value => {
      if (!mounted) return;
      const stored = sessionStorage.getItem(storage);
      const previous = stored ? JSON.parse(stored) : null;
      const only = value.entries.length === 1 && !value.entries[0].directory ? value.entries[0].path : "";
      setTree(value);
      if (previous?.tabs) setTabs(previous.tabs);
      const file = initialFile || previous?.path || only;
      if (file) void open(file);
    }).catch(e => { if (mounted) report(errorText(e)); });
    void setupRead<Schema["WorkDocument"]>(`v1/works/${work.id}/document`).then(doc => {
      if (mounted) setVersion(doc.parent_version_id ?? "");
    }).catch(e => { if (mounted) report(errorText(e)); });
    return () => { mounted = false; };
    // Only the first read should restore tabs, never a later disk refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [work.id, initialFile]);
  const inspect = useCallback(async () => {
    const initial = current.current;
    if (!initial || writing.current || failed.current || conflict) return;
    const disk = await read(initial.saved.path);
    if (initial.saved.revision === disk.revision || current.current !== initial || writing.current) return;
    const combined = mergeWorkText(initial.saved.content, initial.text, disk.content);
    if (combined === undefined) { setConflict(disk); return; }
    show(disk, combined);
  }, [read, conflict, show]);
  const refresh = useCallback(() => {
    void inspect().catch(e => report(errorText(e)));
    void setupRead<Tree>(`${base}/tree`).then(value => {
      setTree(value);
      reload(value => value + 1);
    }).catch(e => report(errorText(e)));
  }, [base, inspect]);
  useEffect(() => {
    const changed = (event: Event) => {
      const detail = (event as CustomEvent).detail;
      if (detail.workId !== work.id) return;
      if (detail.removed) {
        setTabs(items => items.filter(file => file !== detail.path));
        if (current.current?.saved.path === detail.path && !dirty) {
          current.current = undefined;
          setDraft(undefined);
          setPath("");
        }
      }
      refresh();
    };
    window.addEventListener("focus", refresh);
    window.addEventListener("leornian:work-change", changed);
    return () => {
      window.removeEventListener("focus", refresh);
      window.removeEventListener("leornian:work-change", changed);
    };
  }, [refresh, work.id, dirty]);
  const clear = useCallback(() => refer(undefined), []);
  const prepare = useCallback(async (ref: WorkReference) => {
    await write();
    if (!ref.path) return ref;
    const saved = current.current?.saved;
    const expected = saved?.path === ref.path ? saved.revision : ref.revision;
    if (ref.selection && expected !== ref.revision) throw Error(zh ? "选区内容已变化，请重新选择。" : "Select the changed text again.");
    return { ...ref, revision: expected };
  }, [write, zh]);
  const context: WorkReference = {
    work_id: work.id, ...link, path: draft?.saved.path, revision: draft?.saved.revision,
  };
  const warn = zh ? "原文已变化，请核对后再修改。" : "Check the changed text before applying the edit.";
  function apply() {
    if (!suggestion?.ref.selection || !draft) return;
    const { selection, revision, path: target } = suggestion.ref;
    const next = replaceSelection(draft.text, selection.start_offset, selection.before_text, suggestion.replacement);
    if (target !== path || revision !== draft.saved.revision || next === undefined) { report(warn); return; }
    setUndo({ path, before: draft.text, after: next });
    show(draft.saved, next);
    suggest(undefined);
    clear();
  }
  async function restore() {
    if (!undo || path !== undo.path) return;
    try {
      await write();
      const disk = await read(path);
      const next = mergeWorkText(undo.after, undo.before, disk.content);
      if (next === undefined) { report(warn); return; }
      show(disk, next);
      await write();
      setUndo(undefined);
    } catch (e) { report(errorText(e)); }
  }
  async function addFile() {
    if (!newPath.trim()) return;
    pending(true);
    try {
      await write();
      const added = await setupWrite<LocalText>(`${base}/file`, "PUT", {
        path: newPath.trim(), content: "", expected_revision: null, command_id: crypto.randomUUID(),
      });
      name("");
      create(false);
      await open(added.path);
      refresh();
    } catch (e) { report(errorText(e)); }
    finally { pending(false); }
  }
  async function version() {
    pending(true);
    try {
      await write();
      const revisions: Record<string, string> = {};
      for (const file of tabs.filter(file => !binary.test(file))) {
        revisions[file] = file === path && current.current ? current.current.saved.revision : (await read(file)).revision;
      }
      publishKey.current ||= crypto.randomUUID();
      const value = await setupWrite<Schema["WorkVersion"]>(`v1/works/${work.id}/versions`, "POST", {
        title: work.title, content: Object.keys(revisions).join("\n"), expected_revision: 0,
        link, parent_version_id: versionId || null, ...notes, local_revisions: revisions,
      }, publishKey.current);
      setVersion(value.id);
      setNotes(emptyNotes);
      publishKey.current = "";
      showHistory(true);
      showGit(undefined);
    } catch (e) { report(errorText(e)); }
    finally { pending(false); }
  }
  async function gitView(view: string) {
    try {
      await write();
      const data = await setupRead<Schema["GitView"]>(`${base}/git?view=${view}`);
      showHistory(false);
      showGit(data.output || (zh ? "没有变更" : "No changes"));
    } catch (e) { report(errorText(e)); }
  }
  return <div className={styles.editor}>
    <div className={styles.tools}>
      <button title={zh ? "文件" : "Files"} aria-pressed={sidebar} onClick={() => setSidebar(!sidebar)}><Folder size={15} /></button>
      <button title={zh ? "刷新文件" : "Refresh files"} onClick={refresh}><RefreshCw size={15} /></button>
      {tree?.git && <details className={styles.menu}>
        <summary>Git <ChevronDown size={14} /></summary>
        <div>{(["status", "diff", "history"] as const).map((view, i) =>
          <button key={view} onClick={ev => {
            ev.currentTarget.closest("details")?.removeAttribute("open");
            void gitView(view);
          }}>{zh ? ["状态", "差异", "历史"][i] : view}</button>)}</div>
      </details>}
      <span className="mr-auto text-xs text-muted-foreground" role="status">
        {draft && !dirty && !conflict && (zh ? "已保存" : "Saved")}
      </span>
      {highlight && <button onClick={() => void write().then(() => refer({
        ...context, selection: highlight, revision: current.current?.saved.revision,
      })).catch(e => report(errorText(e)))}>
        <MessageSquareQuote size={15} />{zh ? "询问选区" : "Ask about selection"}
      </button>}
      {undo?.path === path && <button onClick={() => void restore()}><Undo2 size={15} />{zh ? "撤销修改" : "Undo edit"}</button>}
      {canPreview.test(path) && <button onClick={() => toggle(!preview)}>
        {preview ? zh ? "编辑" : "Edit" : zh ? "预览" : "Preview"}
      </button>}
      {versionId && <button onClick={() => { showHistory(!history); showGit(undefined); }}>
        <History size={14} />{zh ? "历史版本" : "Versions"}
      </button>}
      {tabs.some(file => !binary.test(file)) && <button disabled={busy || !!conflict} onClick={() => void version()}>
        {zh ? "保存已打开文件的快照" : "Snapshot open files"}
      </button>}
    </div>
    {error && <p role="alert" className={styles.error}>{error}</p>}
    <div className={styles.workspace}>
      {sidebar && tree && <nav className={styles.tree} aria-label={zh ? "作品文件" : "Work files"}>
        <button onClick={() => create(!creating)}><FilePlus size={15} />{zh ? "新建文件" : "New file"}</button>
        {creating && <form onSubmit={ev => { ev.preventDefault(); void addFile(); }}>
          <input value={newPath} onChange={ev => name(ev.target.value)} placeholder="src/main.py" />
          <button disabled={busy}>{zh ? "创建" : "Create"}</button>
        </form>}
        <FolderTree base={base} tree={tree} active={path} select={file => void open(file)} report={report} reload={revision} />
      </nav>}
      <div className={styles.area}>
        {tabs.length > 0 && <div className={styles.tabs}>{tabs.map(file => <span key={file} data-current={file === path}>
          <button title={file} onClick={() => void open(file)}>{nameOf(file)}</button>
          <button aria-label={`${zh ? "关闭" : "Close"} ${file}`} onClick={() => {
            if (file === path) void open(tabs.filter(item => item !== file).at(-1) ?? "", file);
            else setTabs(tabs.filter(item => item !== file));
          }}><X size={13} /></button>
        </span>)}</div>}
        {history && versionId ? <WorkHistory work={work} zh={zh} versionId={versionId} outline={outline} />
          : git !== undefined ? <div className={styles.preview}>
            <button onClick={() => showGit(undefined)}>{zh ? "返回文件" : "Return to file"}</button>
            <pre>{git}</pre>
          </div> : binary.test(path) ? <MediaPreview base={base} path={path} />
          : draft && (preview ? <WorkContent path={path} content={draft.text} zh={zh} />
          : <textarea key={path} aria-label={path} ref={textArea} className={styles.source} value={draft.text}
              spellCheck={false} onSelect={ev => select(fileSelection(ev.currentTarget, draft.text))}
              onBlur={remember} onScroll={remember} onChange={ev => {
                if (!conflict) report("");
                const text = ev.target.value;
                show(draft.saved, draft.saved.content.includes("\r\n") ? text.replaceAll("\n", "\r\n") : text);
              }} />)}
        {link && draft && !history && git === undefined && !binary.test(path) &&
          <WorkNotes value={notes} edit={fields => {
            publishKey.current = "";
            setNotes(previous => ({ ...previous, ...fields }));
          }} />}
        {conflict && draft && <div className={styles.suggestion}>
          <p>{zh ? "外部版本和当前内容修改了同一位置。" : "Overlapping changes in your editor and on disk."}</p>
          <pre><del>{conflict.content}</del>{"\n"}<ins>{draft.text}</ins></pre>
          <button onClick={() => { show(conflict); setConflict(undefined); report(""); }}>{zh ? "使用磁盘版本" : "Use disk"}</button>
          <button onClick={() => { show(conflict, draft.text); setConflict(undefined); report(""); }}>{zh ? "保留当前内容" : "Keep my edits"}</button>
        </div>}
        {suggestion && <CompareSuggestion value={suggestion} zh={zh} accept={apply} reject={() => suggest(undefined)} />}
      </div>
    </div>
    <WorkDiscussion work={work} current={reference ?? context} zh={zh} setBar={setBar}
      prepare={prepare} clear={clear} refresh={refresh}
      propose={(ref, replacement) => suggest({ ref, replacement })} />
  </div>;
}
