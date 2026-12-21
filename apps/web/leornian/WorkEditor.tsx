"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, History, MessageSquareQuote, Undo2 } from "lucide-react";
import { inputClass, selectClass } from "@/components/settings/shared";
import type { components } from "@leornian/api-contracts";
import { setupRead, setupWrite } from "./first-run-client";
import { programmingLabels } from "./programming-pages";
import { ProjectChanges, ProjectFiles, ProjectRuns } from "./CoursePortfolioProject";
import { PortfolioReview } from "./PortfolioReview";
import { LoadProgress } from "./LoadProgress";
import type { WorkBar } from "./WorkSurface";
import type { CourseOutline } from "./study-contract";
import WorkDiscussion, { type WorkReference } from "./WorkDiscussion";
import { WorkContent } from "./WorkContent";
import { fileSelection, mergeWorkText, replaceSelection } from "./work-text";
import LocalWorkEditor from "./LocalWorkEditor";
import styles from "./WorkSurface.module.css";
import portfolio from "./CoursePortfolio.module.css";

type Schema = components["schemas"];
type Work = Schema["WorkSummary"];
type Document = Schema["WorkDocument"];
type Version = Schema["WorkVersion"];
type WorkLink = Schema["WorkLink"];
export type WorkEditorProps = {
  work: Work;
  initialFile?: string;
  zh: boolean;
  outline?: CourseOutline;
  link?: WorkLink;
  setBar: (bar?: WorkBar) => void;
  setWork: (work: Work) => void;
  flushRef: RefObject<() => Promise<void>>;
};

function submission(document: Document): Schema["WorkSave"] {
  const { id, work_id, revision, ...text } = document;
  return { ...text, expected_revision: revision };
}

export type WorkNotesValue = Pick<Document,
  "assistance" | "scope" | "decisions" | "verification" | "assistance_details" | "sources">;

export function WorkNotes({ value, edit }: {
  value: WorkNotesValue;
  edit?: (fields: Partial<WorkNotesValue>) => void;
}) {
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.language).routeOutline.portfolio;
  const detailKeys = ["decisions", "verification", "assistance_details", "sources"] as const;
  if (!edit && value.assistance === "unknown" && value.scope === "unknown"
      && !detailKeys.some(field => value[field])) return null;
  return <details className={portfolio.notes}>
    <summary>{labels.details}<ChevronDown size={14} /></summary>
    {edit ? <>
      <label>{labels.assistance}
        <select className={selectClass} value={value.assistance}
          onChange={event => edit({ assistance: event.target.value as Document["assistance"] })}>
          {Object.entries(labels.help).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <label>{labels.scope}
        <select className={selectClass} value={value.scope}
          onChange={event => edit({ scope: event.target.value as Document["scope"] })}>
          {Object.entries(labels.scopes).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      {detailKeys.map(field => <label key={field}>{labels[field]}
        <textarea className={`${inputClass} mt-1 resize-y`} rows={2} maxLength={4000} value={value[field] ?? ""}
          onChange={event => edit({ [field]: event.target.value })} />
      </label>)}
    </> : <dl>
      {value.assistance && value.assistance !== "unknown" && <div><dt>{labels.assistance}</dt><dd>{labels.help[value.assistance]}</dd></div>}
      {value.scope && value.scope !== "unknown" && <div><dt>{labels.scope}</dt><dd>{labels.scopes[value.scope]}</dd></div>}
      {detailKeys.map(field => value[field] && <div key={field}><dt>{labels[field]}</dt><dd>{value[field]}</dd></div>)}
    </dl>}
  </details>;
}

function Snapshot({ value, zh }: { value: Version; zh: boolean }) {
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.language).routeOutline.portfolio;
  const [original, setOriginal] = useState(false);
  return <article className={portfolio.version}>
    <header>
      <h2>{value.title}</h2>
      <div className={portfolio.row}>
        <time className={portfolio.hint} dateTime={value.created_at}>{new Date(value.created_at).toLocaleString()}</time>
        <button onClick={() => setOriginal(!original)}>{original ? labels.formatted : labels.source}</button>
      </div>
    </header>
    {original ? <pre>{value.content}</pre> : <WorkContent path={value.title} content={value.content} zh={zh} />}
    {value.project && <ProjectFiles project={value.project} labels={labels.project} />}
    {value.git_commit && <p className={portfolio.hint}>
      {zh ? "基于提交 " : "Based on commit "}
      <code title={value.git_commit}>{value.git_commit.slice(0, 10)}</code>
      {!!value.git_changes?.length && (zh
        ? `，快照含 ${value.git_changes.length} 个未提交文件`
        : ` · ${value.git_changes.length} uncommitted files in snapshot`)}
    </p>}
    {Object.entries(value.local_files ?? {}).map(([path, text]) => <details key={path}>
      <summary>{path}</summary>
      <pre>{text}</pre>
    </details>)}
    <WorkNotes value={value} />
  </article>;
}

export function WorkHistory({ work, zh, outline, versionId, restore }: Pick<WorkEditorProps, "work" | "zh" | "outline">
  & { versionId: string; restore?: (version: Version) => void }) {
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.language).routeOutline.portfolio;
  const [selected, select] = useState(versionId);
  const [versions, setVersions] = useState<Schema["WorkVersionSummary"][]>([]);
  const [view, show] = useState<Version>();
  const [comparison, compare] = useState("");
  const [previous, setPrevious] = useState<Version>();
  const [execution, setExecution] = useState<string>();
  const [error, setError] = useState("");
  const url = `v1/works/${work.id}/versions`;
  useEffect(() => {
    const abort = new AbortController();
    void setupRead<Schema["WorkVersionSummary"][]>(url, { signal: abort.signal })
      .then(setVersions).catch(e => { if (!abort.signal.aborted) setError(String(e)); });
    return () => abort.abort();
  }, [url, versionId]);
  useEffect(() => {
    const abort = new AbortController();
    void setupRead<Version>(`${url}/${selected}`, { signal: abort.signal })
      .then(show).catch(e => { if (!abort.signal.aborted) setError(String(e)); });
    return () => abort.abort();
  }, [url, selected]);
  const latest = selected === versionId;
  useEffect(() => {
    if (!comparison) return;
    const abort = new AbortController();
    void setupRead<Version>(`${url}/${comparison}`, { signal: abort.signal })
      .then(setPrevious).catch(e => { if (!abort.signal.aborted) setError(String(e)); });
    return () => abort.abort();
  }, [url, comparison]);
  return <div className={styles.history}>
    <label>{labels.version}
      <select value={selected} onChange={event => { select(event.target.value); compare(""); setExecution(undefined); }}>
        {versions.map(item => <option key={item.id} value={item.id}>v{item.version} · {item.title}</option>)}
      </select>
    </label>
    {versions.length > 1 && <label>{labels.compare}
      <select value={comparison} onChange={event => compare(event.target.value)}>
        <option value="">{labels.none}</option>
        {versions.filter(item => item.id !== selected).map(item =>
          <option key={item.id} value={item.id}>v{item.version} · {item.title}</option>)}
      </select>
    </label>}
    {error && <p role="alert" className={styles.error}>{error}</p>}
    {view?.id === selected && <>
      <div className={portfolio.sheets} data-compare={!!comparison}>
        {previous?.id === comparison && <div className={portfolio.comparison}>
          <h3>{labels.previous}</h3><Snapshot key={previous.id} value={previous} zh={zh} />
        </div>}
        <Snapshot key={view.id} value={view} zh={zh} />
      </div>
      {restore && <button onClick={() => restore(view)}>{latest ? labels.edit : labels.reuse}</button>}
      {previous?.id === comparison && previous.link?.plan_id === view.link?.plan_id && view.link &&
        <ProjectChanges id={view.id} base={previous.id} labels={labels.project} />}
      {view.link && (view.project || view.runner_language) && <ProjectRuns key={`runs:${view.id}`} id={view.id} workId={work.id}
        planId={view.link.plan_id} labels={labels.project} onRun={setExecution} />}
      {view.link && outline?.planId === view.link.plan_id && <PortfolioReview key={`review:${view.id}`}
        latest={latest && view.link.plan_revision === outline.revision} versionId={view.id}
        outline={outline} labels={labels} project={!!view.project || !!view.runner_language}
        localSnapshot={!!view.local_files} execution={execution} />}
    </>}
  </div>;
}

type Suggestion = { ref: WorkReference; replacement: string };
export function CompareSuggestion({ value, zh, accept, reject }: {
  value: Suggestion; zh: boolean; accept: () => void; reject: () => void;
}) {
  return <div className={styles.suggestion}>
    <pre><del>{value.ref.selection?.before_text}</del>{"\n"}<ins>{value.replacement}</ins></pre>
    <button onClick={accept}>{zh ? "接受修改" : "Accept edit"}</button>
    <button onClick={reject}>{zh ? "忽略" : "Dismiss"}</button>
  </div>;
}

function Manuscript({ work, zh, flushRef, setBar, setWork, link, outline }: WorkEditorProps) {
  const root = `v1/works/${work.id}`;
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.language).routeOutline.portfolio;
  const [doc, setDoc] = useState<Document>();
  const current = useRef<Document | undefined>(undefined);
  const baseline = useRef<Document | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [publishing, setPublishing] = useState(false);
  const [preview, toggle] = useState(false);
  const [history, showHistory] = useState(false);
  const [file, setFile] = useState<string>();
  const [highlight, select] = useState<WorkReference>();
  const [reference, refer] = useState<WorkReference>();
  const [suggestion, suggest] = useState<Suggestion>();
  const [undo, setUndo] = useState<{ path?: string | null; before: string; after: string }>();
  const writing = useRef<Promise<void> | null>(null);
  const publishKey = useRef("");
  const ready = useRef(true);
  const binding = useRef(link);
  useLayoutEffect(() => { binding.current = link; }, [link]);
  const load = useCallback(async () => {
    const saved = await setupRead<Document>(`${root}/document`);
    if (!ready.current || current.current !== baseline.current) return;
    current.current = baseline.current = saved;
    setDirty(false);
    setDoc(saved);
    setError("");
  }, [root]);
  const refresh = useCallback(() => { void load().catch(e => setError(String(e))); }, [load]);
  useEffect(() => {
    ready.current = true;
    refresh();
    return () => { ready.current = false; };
  }, [refresh]);
  const save = useCallback(async () => {
    if (writing.current) return writing.current;
    const persist = async () => {
      while (current.current && current.current !== baseline.current) {
        const source = current.current;
        const target = { ...source, link: binding.current ?? work.links.find(item =>
          item.plan_id === source.link?.plan_id && item.node_key === source.link.node_key
          && item.plan_revision === source.link.plan_revision) ?? null };
        const result = await setupWrite<Document>(`${root}/document`, "PUT", submission(target));
        baseline.current = result;
        current.current = source === current.current ? result
          : { ...current.current, id: result.id, revision: result.revision };
        if (ready.current) {
          setDoc(current.current);
          setDirty(current.current !== result);
          if (work.title !== result.title) setWork({ ...work, title: result.title });
        }
      }
    };
    writing.current = persist().finally(() => { writing.current = null; });
    return writing.current;
  }, [root, setWork, work]);
  useLayoutEffect(() => { flushRef.current = save; }, [flushRef, save]);
  useEffect(() => {
    if (!doc || doc === baseline.current || error || !doc.title.trim()) return;
    const timer = window.setTimeout(() => { void save().catch(e => setError(String(e))); }, 900);
    return () => window.clearTimeout(timer);
  }, [save, doc, error]);
  const clear = useCallback(() => refer(undefined), []);
  const prepare = useCallback(async (target: WorkReference) => {
    await save();
    const saved = current.current;
    if (!saved) throw Error(labels.unavailable);
    if (target.selection && target.revision !== saved.id) throw Error(labels.conflict);
    return { ...target, revision: saved.id };
  }, [save, labels]);
  if (!doc) return error ? <p role="alert" className={styles.error}>{error}</p>
    : <LoadProgress label={labels.loading} />;
  const draft = doc;
  const activePath = draft.project?.files.some(item => item.path === file) ? file : undefined;
  const context: WorkReference = {
    work_id: work.id, path: activePath, revision: draft.id, ...link,
  };
  function edit(fields: Partial<Document>) {
    publishKey.current = "";
    current.current = { ...current.current!, ...fields };
    setDirty(true);
    setDoc(current.current);
    setError("");
  }
  function editFile(path: string | null | undefined, content: string) {
    if (!path) edit({ content, assistance: "ai_assisted" });
    else if (draft.project) edit({ assistance: "ai_assisted", project: {
      ...draft.project, files: draft.project.files.map(item => item.path === path ? { ...item, content } : item),
    } });
  }
  function textAt(path?: string | null) {
    return path ? draft.project?.files.find(item => item.path === path)?.content : draft.content;
  }
  async function publish() {
    setPublishing(true);
    try {
      await save();
      const saved = current.current!;
      publishKey.current ||= crypto.randomUUID();
      await setupWrite<Version>(`${root}/versions`, "POST", {
        ...submission(saved), link: link ?? work.links.find(item =>
          item.plan_id === saved.link?.plan_id && item.node_key === saved.link.node_key
          && item.plan_revision === saved.link.plan_revision) ?? null,
      }, publishKey.current);
      publishKey.current = "";
      await load();
      showHistory(true);
    } catch (e) { setError(String(e)); }
    finally { setPublishing(false); }
  }
  function accept() {
    if (!suggestion?.ref.selection) return;
    const { path, selection } = suggestion.ref;
    const before = textAt(path);
    const after = before !== undefined
      ? replaceSelection(before, selection.start_offset, selection.before_text, suggestion.replacement) : undefined;
    if (before === undefined || after === undefined || suggestion.ref.revision !== draft.id) {
      setError(labels.conflict);
      return;
    }
    setUndo({ path, before, after });
    editFile(path, after);
    suggest(undefined);
    clear();
  }
  function restore() {
    if (!undo) return;
    const actual = textAt(undo.path);
    const text = actual !== undefined ? mergeWorkText(undo.after, undo.before, actual) : undefined;
    if (text === undefined) { setError(labels.conflict); return; }
    editFile(undo.path, text);
    setUndo(undefined);
  }
  return <section className={styles.editor} aria-label={labels.title}>
    <div className={styles.tools}>
      <span className="mr-auto text-xs text-muted-foreground" role="status">
        {dirty ? (publishing ? labels.saving : "") : draft.revision ? labels.project.saved : ""}
      </span>
      {highlight?.selection && <button onClick={() => {
        void save().then(() => refer({ ...highlight, revision: current.current?.id })).catch(e => setError(String(e)));
      }}><MessageSquareQuote size={15} />{zh ? "询问选区" : "Ask about selection"}</button>}
      {undo && <button onClick={restore}><Undo2 size={15} />{zh ? "撤销修改" : "Undo edit"}</button>}
      <button onClick={() => toggle(!preview)}>{preview ? labels.write : labels.preview}</button>
      {draft.parent_version_id && <button aria-expanded={history} onClick={() => showHistory(!history)}>
        <History size={15} />{zh ? "历史版本" : "Versions"}
      </button>}
      <button disabled={publishing || !draft.title.trim() || !draft.content.trim()}
        onClick={() => void publish()}>{labels.save}</button>
    </div>
    {error && <p className={styles.error} role="alert">{error}</p>}
    <div className={styles.editScroll}>
      {history && draft.parent_version_id
        ? <WorkHistory key={draft.parent_version_id} work={work} zh={zh} versionId={draft.parent_version_id}
            outline={outline} restore={version => {
              if (version.id !== draft.parent_version_id) edit({
                title: version.title, content: version.content, project: version.project,
                reused_version_id: version.id, assistance: version.assistance, sources: version.sources,
              });
              showHistory(false);
            }} />
        : <fieldset disabled={publishing} className={styles.manuscript}
            onSelect={ev => {
              const area = ev.target;
              if (!(area instanceof HTMLTextAreaElement) || area.dataset.workPath === undefined) return;
              const selection = fileSelection(area, textAt(area.dataset.workPath));
              select(selection && { ...context, path: area.dataset.workPath || undefined, selection });
            }}>
            <input className={portfolio.titleField} value={draft.title} aria-label={labels.name}
              maxLength={240} onChange={ev => edit({ title: ev.target.value })} />
            {preview ? <WorkContent path={draft.title} content={draft.content} zh={zh} /> : <>
              {draft.project || outline?.document.curriculum?.technologies?.length
                ? <ProjectFiles project={draft.project} labels={labels.project} onFile={setFile}
                    savedDraft={draft.link && draft.id && draft.revision > 0 && !dirty && draft.content.trim() ? {
                      id: draft.id, revision: draft.revision, planId: draft.link.plan_id,
                      update: accepted => {
                        if (accepted.work_id !== work.id || current.current !== draft) return;
                        const { plan_id, plan_revision, node_key, ...fields } = accepted;
                        current.current = baseline.current = { ...fields, link: { plan_id, plan_revision, node_key } };
                        setDoc(current.current);
                        setUndo({ path: activePath, before: textAt(activePath) ?? "",
                          after: fields.project?.files.find(item => item.path === activePath)?.content ?? "" });
                      },
                    } : undefined}
                    change={project => edit({ project })} />
                : <details className={styles.optional}><summary><ChevronDown size={14} />
                    {zh ? "添加代码" : "Add code"}</summary>
                    <ProjectFiles project={draft.project} labels={labels.project}
                      onFile={setFile} change={project => edit({ project })} /></details>}
              <textarea className={styles.text} aria-label={labels.content} data-work-path=""
                placeholder={labels.generic} value={draft.content} onFocus={() => setFile(undefined)}
                maxLength={100000} onChange={ev => edit({ content: ev.target.value })} />
              <WorkNotes value={draft} edit={edit} />
            </>}
            {draft.project && draft.link && draft.id && draft.revision > 0 && !dirty &&
              <ProjectRuns key={draft.id} draft id={draft.id} planId={draft.link.plan_id}
                workId={work.id} labels={labels.project} />}
          </fieldset>}
      {suggestion && <CompareSuggestion value={suggestion} zh={zh} accept={accept} reject={() => suggest(undefined)} />}
    </div>
    <WorkDiscussion work={work} current={reference ?? context} zh={zh} setBar={setBar}
      prepare={prepare} clear={clear} refresh={refresh}
      propose={(ref, replacement) => suggest({ ref, replacement })} />
  </section>;
}

export default function WorkEditor(props: WorkEditorProps) {
  return props.work.kind === "local" ? <LocalWorkEditor {...props} /> : <Manuscript {...props} />;
}
