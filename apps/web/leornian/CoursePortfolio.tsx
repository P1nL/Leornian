"use client";

import { useCallback, useEffect, useState } from "react";
import {
  BookOpenText, ChevronDown, Code2, FileText, FlaskConical, Languages, PenLine, Plus, Sigma,
} from "lucide-react";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { inputClass, selectClass } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { LoadProgress } from "./LoadProgress";
import { PortfolioReview } from "./PortfolioReview";
import { ProjectChanges, ProjectFiles, ProjectRuns } from "./CoursePortfolioProject";
import type { components } from "@leornian/api-contracts";
import type { CourseOutline } from "./study-contract";
import type { programmingLabels } from "./programming-pages";
import { useCourseRead } from "./useCourseRead";
import styles from "./CoursePortfolio.module.css";

type Schema = components["schemas"];
type History = Schema["PortfolioHistory"];
type Version = Schema["PortfolioVersion"];
type Draft = Schema["PortfolioSubmission"];
type Labels = ReturnType<typeof programmingLabels>["routeOutline"]["portfolio"];
type SaveError = "conflict" | "saveError" | "invalid";
type SaveResult = Version | SaveError;
type Editor = {
  draft: Draft; command?: string; pending?: Promise<SaveResult>;
  revision?: number; draftId?: string; draftSaved?: boolean;
  dirty?: boolean;
  writing?: { source: Draft; result: Promise<Schema["PortfolioDraft"] | SaveError>; publish: boolean };
};

// The viewer unmounts inactive pages. Drop unsaved state with its owning course session.
export type PortfolioSession = object;
const sessionEditors = new WeakMap<PortfolioSession, Editor>();
type Props = { planId: string; outline: CourseOutline; labels: Labels; session: PortfolioSession };

const icons = {
  engineering: Code2, concept: FileText, mathematics: Sigma, language: Languages,
  science: FlaskConical, humanities: BookOpenText, creation: PenLine,
};

function subject(outline: CourseOutline, key: string) {
  const { curriculum, nodes } = outline.document;
  return nodes.find(node => node.key === key)?.framework ?? curriculum?.learning_design?.framework
    ?? (curriculum?.technologies?.length ? "engineering" : undefined);
}

function ReadError({ labels, reload }: { labels: Labels; reload: () => void }) {
  return <p role="alert">{labels.unavailable} <button className="underline" onClick={reload}>{labels.retry}</button></p>;
}

function WorkBody({ content, source }: { content: string; source: boolean }) {
  return source ? <pre className={styles.source}><code>{content}</code></pre>
    : <MarkdownRenderer className={styles.document} content={content} variant="prose"
        allowHtml={false} enableMermaid={false} enableImages={false} />;
}

function StartWork({ outline, labels, create }: Pick<Props, "outline" | "labels"> & { create: () => void }) {
  const { curriculum } = outline.document;
  const point = outline.points.find(p => p.id === outline.currentNode) ?? outline.points[0];
  const node = outline.document.nodes.find(n => n.key === point.id);
  const method = subject(outline, point.id);
  const Icon = method ? icons[method] : FileText;
  const aim = curriculum?.project?.outcome || curriculum?.learning_design?.outcome || outline.document.summary;
  const target = node?.competencies?.find(c => c.priority === "core")?.evidence || node?.objective;
  return <div className={styles.start}>
    <Icon size={30} strokeWidth={1.45} aria-hidden />
    <h2>{curriculum?.project?.title || outline.document.title}</h2>
    <p>{aim}</p>
    <div className={styles.step}>
      <span>{outline.currentNode ? labels.current : labels.start}</span>
      <h3>{point.name}</h3>
      {target && target !== aim && <p>{target}</p>}
    </div>
    <Button size="sm" icon={<Plus size={15} />} onClick={create}>{labels.create}</Button>
    <p className={styles.hint}>{labels.intro}</p>
  </div>;
}

async function saveVersion(planId: string, draft: Draft, key: string): Promise<SaveResult> {
  try {
    const response = await fetch(`/leornian/v1/plans/${encodeURIComponent(planId)}/portfolio/versions`, {
      method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify(draft),
    });
    if (response.status === 409) return "conflict";
    if (!response.ok) return response.status === 422 && draft.project ? "invalid" : "saveError";
    return await response.json();
  } catch {
    return "saveError";
  }
}

async function storeDraft(planId: string, editor: Editor): Promise<Schema["PortfolioDraft"] | SaveError> {
  try {
    const response = await fetch(`/leornian/v1/plans/${encodeURIComponent(planId)}/portfolio/draft`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...editor.draft, expected_revision: editor.revision ?? 0 }),
    });
    if (!response.ok) return response.status === 409 ? "conflict" : response.status === 422 ? "invalid" : "saveError";
    return await response.json();
  } catch {
    return "saveError";
  }
}

function WorkEditor({ outline, labels, planId, editor, change, cancel, saved }: Pick<Props, "outline" | "labels" | "planId"> & {
  editor: Editor; change: (value: Editor) => void; cancel: () => void; saved: (version: Version) => void;
}) {
  const { draft, pending } = editor;
  const [preview, setPreview] = useState(false);
  const [error, setError] = useState<SaveError>();
  const savingDraft = !!editor.writing;
  const method = subject(outline, draft.node_key);

  useEffect(() => {
    if (!pending) return;
    let active = true;
    void pending.then(result => {
      if (!active) return;
      if (typeof result === "string") {
        setError(result);
        change({ ...editor, pending: undefined });
      } else {
        saved(result);
      }
    });
    return () => { active = false; };
  }, [pending, editor, change, saved]);

  function edit(fields: Partial<Draft>) {
    change({ draft: { ...draft, ...fields }, revision: editor.revision, dirty: true, writing: editor.writing });
    if (error !== "conflict") setError(undefined);
  }

  const persistDraft = useCallback((publish = false) => {
    change({ ...editor, writing: { source: draft, result: storeDraft(planId, editor), publish } });
  }, [editor, draft, planId, change]);

  const publishVersion = useCallback((value: Editor) => {
    const command = value.command ?? crypto.randomUUID();
    change({ ...value, command, pending: saveVersion(planId, value.draft, command) });
  }, [change, planId]);

  useEffect(() => {
    const writing = editor.writing;
    if (!writing) return;
    let active = true;
    void writing.result.then(value => {
      if (!active) return;
      if (typeof value === "string") {
        setError(value);
        change({ ...editor, writing: undefined });
        return;
      }
      // A later keystroke owns the editor. Only advance its server revision.
      const dirty = writing.source !== draft;
      const next = { draft, revision: value.revision, draftId: value.id, draftSaved: !dirty, dirty };
      setError(undefined);
      if (writing.publish && !dirty) publishVersion(next);
      else change(next);
    });
    return () => { active = false; };
  }, [editor, change, draft, publishVersion]);

  useEffect(() => {
    if (!editor.dirty || pending || savingDraft || error
      || !draft.title.trim() || !draft.content.trim()) return;
    const timer = window.setTimeout(() => persistDraft(), 900);
    return () => window.clearTimeout(timer);
  }, [draft, editor.dirty, pending, savingDraft, error, persistDraft]);

  function save() {
    if (pending || savingDraft || !draft.title.trim() || !draft.content.trim()) return;
    if (editor.revision && !editor.draftSaved) void persistDraft(true);
    else publishVersion(editor);
  }

  return <fieldset disabled={!!pending || editor.writing?.publish} className={styles.editor}>
    <input className={styles.titleField} aria-label={labels.name} placeholder={labels.name}
      value={draft.title} maxLength={240} required onChange={event => edit({ title: event.target.value })} />
    <label className={styles.node}>{labels.node}
      <select className={selectClass} value={draft.node_key} onChange={event => edit({ node_key: event.target.value })}>
        {outline.points.map(point => <option key={point.id} value={point.id}>{point.name}</option>)}
      </select>
    </label>
    {(method === "engineering" || draft.project) && <ProjectFiles project={draft.project}
      labels={labels.project} change={project => edit({ project })}
      savedDraft={editor.draftId && editor.revision && editor.draftSaved ? {
        id: editor.draftId, revision: editor.revision, planId, update: value => {
          const { id, revision, plan_id: plan, work_id: owner, ...next } = value;
          if (owner && owner !== planId) return;
          if (plan === planId) change({ draft: next, revision, draftId: id, draftSaved: true });
        },
      } : undefined} />}
    {draft.project && editor.draftSaved && editor.draftId && <ProjectRuns key={editor.draftId}
      draft id={editor.draftId} planId={planId} labels={labels.project} />}
    <div className={styles.editorBar}>
      <span>{labels.content}</span>
      <Button variant="ghost" size="sm" onClick={() => setPreview(!preview)} disabled={!draft.content && !preview}
        icon={preview ? <PenLine size={14} /> : <BookOpenText size={14} />}>
        {preview ? labels.write : labels.preview}
      </Button>
    </div>
    {preview ? <div className={styles.preview}>
      <WorkBody content={draft.content} source={method === "engineering" && !draft.content.includes("```")} />
    </div> : <textarea className={styles.bodyField} data-code={method === "engineering"} data-project={!!draft.project}
      aria-label={labels.content} placeholder={method ? labels.placeholders[method] : labels.generic}
      value={draft.content} required maxLength={100000} spellCheck={method !== "engineering"}
      onChange={event => edit({ content: event.target.value })} />}
    <details className={styles.notes}>
      <summary>{labels.details}<ChevronDown size={14} /></summary>
      <label>{labels.assistance}
        <select className={selectClass} value={draft.assistance}
          onChange={event => edit({ assistance: event.target.value as Draft["assistance"] })}>
          {Object.entries(labels.help).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <label>{labels.scope}
        <select className={selectClass} value={draft.scope}
          onChange={event => edit({ scope: event.target.value as Draft["scope"] })}>
          {Object.entries(labels.scopes).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      {(["decisions", "verification", "assistance_details", "sources"] as const).map(field => <label key={field}>{labels[field]}
        <textarea className={`${inputClass} mt-1 resize-y`} rows={2} maxLength={4000} value={draft[field] ?? ""}
          onChange={event => edit({ [field]: event.target.value })} />
      </label>)}
    </details>
    {error && <p role="alert">{error === "invalid" ? labels.project.invalid : labels[error]}</p>}
    <div className={styles.actions}>
      <Button size="sm" variant="ghost" disabled={savingDraft} onClick={cancel}>{labels.reset}</Button>
      <Button size="sm" variant="ghost" loading={savingDraft} onClick={() => void persistDraft()}
        disabled={savingDraft || editor.draftSaved || !draft.title.trim() || !draft.content.trim() || error === "conflict"}>
        {editor.draftSaved ? labels.project.saved : labels.project.saveDraft}
      </Button>
      <Button size="sm" loading={!!pending} disabled={savingDraft || !draft.title.trim() || !draft.content.trim() || error === "conflict"}
        onClick={save}>{pending ? labels.saving : labels.save}</Button>
    </div>
  </fieldset>;
}

function VersionView({ id, labels, outline, latest, edit }: Pick<Props, "outline" | "labels"> & {
  id: string; latest: boolean; edit?: (version: Version) => void;
}) {
  const { data, error, reload } = useCourseRead<Version>(`/v1/portfolio/versions/${encodeURIComponent(id)}`);
  const [showOriginal, setShowOriginal] = useState<boolean>();
  const [execution, setExecution] = useState<string>();
  if (error) return <ReadError labels={labels} reload={reload} />;
  if (!data) return <LoadProgress label={labels.loading} />;
  const node = data.plan_revision === outline.revision && outline.points.find(point => point.id === data.node_key);
  const source = showOriginal ?? (subject(outline, data.node_key) === "engineering" && !data.content.includes("```"));
  const notes = [
    [labels.decisions, data.decisions], [labels.verification, data.verification],
    [labels.assistance, data.assistance && data.assistance !== "unknown" && labels.help[data.assistance]],
    [labels.assistance_details, data.assistance_details],
    [labels.scope, data.scope && data.scope !== "unknown" && labels.scopes[data.scope]],
    [labels.sources, data.sources],
  ].filter(([, value]) => value);
  return <article className={styles.version}>
    <header>
      <p className={styles.hint}>v{data.version} · {node ? node.name : data.node_key}</p>
      <h2>{data.title}</h2>
      <div className={styles.row}>
        <time className={styles.hint} dateTime={data.created_at}>{new Date(data.created_at).toLocaleString()}</time>
        <Button size="sm" variant="ghost" onClick={() => setShowOriginal(!source)}
          icon={source ? <BookOpenText size={14} /> : <Code2 size={14} />}>
          {source ? labels.formatted : labels.source}
        </Button>
      </div>
    </header>
    <WorkBody content={data.content} source={source} />
    {data.project && <ProjectFiles project={data.project} labels={labels.project} />}
    {data.project && edit && <ProjectRuns id={id} planId={data.plan_id} labels={labels.project}
      onRun={setExecution} />}
    {!!notes.length && <details className={styles.notes}>
      <summary>{labels.details}<ChevronDown size={14} /></summary>
      <dl>{notes.map(([label, text]) => <div key={String(label)}><dt>{label}</dt><dd>{text}</dd></div>)}</dl>
    </details>}
    {edit && <>
      <Button variant="secondary" size="sm" icon={<PenLine size={14} />} onClick={() => edit(data)}>
        {latest ? labels.edit : labels.reuse}
      </Button>
      <PortfolioReview versionId={id} latest={latest && data.plan_revision === outline.revision}
        outline={outline} labels={labels} execution={execution} project={!!data.project} />
    </>}
  </article>;
}

function ResumeDraft({ planId, labels, outline, latest, change }: Pick<Props, "planId" | "labels" | "outline"> & {
  latest?: string; change: (editor: Editor) => void;
}) {
  const { data, error, reload } = useCourseRead<Schema["PortfolioDraft"] | null>(
    `/v1/plans/${encodeURIComponent(planId)}/portfolio/draft`,
  );
  if (error) return <ReadError labels={labels} reload={reload} />;
  if (!data) return null;
  const { revision, id, plan_id: plan, work_id: owner, ...draft } = data;
  if (plan !== planId || (owner && owner !== planId)) return null;
  const stale = draft.plan_revision !== outline.revision || draft.parent_version_id !== (latest ?? null);
  return <div className="mb-3">
    {stale && <p className={styles.hint}>{labels.project.changed}</p>}
    <Button size="sm" variant="secondary" onClick={() => change({ revision, draftId: id, draftSaved: !stale, draft: {
      ...draft, plan_revision: outline.revision, parent_version_id: latest ?? null,
      reused_version_id: stale && draft.parent_version_id ? draft.parent_version_id : draft.reused_version_id,
      node_key: outline.points.some(point => point.id === draft.node_key)
        ? draft.node_key : outline.currentNode ?? outline.points[0].id,
    } })}>{stale ? labels.project.rebase : labels.project.resume} · {draft.title}</Button>
  </div>;
}

function PortfolioContent({ planId, outline, labels, session }: Props) {
  const { data, error, reload, update } = useCourseRead<History>(`/v1/plans/${encodeURIComponent(planId)}/portfolio`);
  const [selected, setSelected] = useState("");
  const [comparison, setComparison] = useState("");
  const [editor, setEditor] = useState(() => sessionEditors.get(session));
  const latest = data?.versions[0]?.id;
  const change = useCallback((value?: Editor) => {
    if (value) sessionEditors.set(session, value);
    else sessionEditors.delete(session);
    setEditor(value);
  }, [session]);
  function edit(base?: Version) {
    setComparison("");
    change({ draft: {
      plan_revision: outline.revision, node_key: outline.currentNode ?? outline.points[0].id,
      parent_version_id: latest ?? null, reused_version_id: base && base.id !== latest ? base.id : null,
      title: base?.title ?? outline.document.curriculum?.project?.title ?? "",
      content: base?.content ?? "", sources: base?.sources ?? "", decisions: "",
      project: base?.project ?? null,
      verification: "", scope: "unknown", assistance: "unknown", assistance_details: "",
    } });
  }
  if (editor) return <WorkEditor planId={planId} outline={outline} labels={labels} editor={editor} change={change}
    cancel={() => { change(); setSelected(""); reload(); }}
    saved={version => {
      if (data && !data.has_draft && !editor.revision) update({ data: { ...data, versions: [
        version, ...data.versions.filter(item => item.id !== version.id),
      ] } });
      else reload();
      setSelected("");
      change();
    }} />;
  if (error || (data && data.plan_revision !== outline.revision)) return <ReadError labels={labels} reload={reload} />;
  if (!data) return <LoadProgress label={labels.loading} />;
  const resume = data.has_draft && <ResumeDraft planId={planId} outline={outline} labels={labels}
    latest={latest} change={change} />;
  if (!latest) return <>{resume}<StartWork outline={outline} labels={labels} create={() => edit()} /></>;
  const id = selected || latest;
  const options = data.versions.map(version => <option key={version.id} value={version.id}>
    v{version.version} · {version.title}
  </option>);
  return <>
    {resume}
    {data.versions.length > 1 && <div className={styles.versions}>
      <label>{labels.version}
        <select className={selectClass} value={id} onChange={event => {
          setSelected(event.target.value);
          setComparison("");
        }}>{options}</select>
      </label>
      <label>{labels.compare}
        <select className={selectClass} value={comparison} onChange={event => setComparison(event.target.value)}>
          <option value="">{labels.none}</option>
          {options.filter(option => option.key !== id)}
        </select>
      </label>
    </div>}
    {comparison && <ProjectChanges id={id} base={comparison} labels={labels.project} />}
    <div className={styles.sheets} data-compare={!!comparison}>
      {comparison && <div className={styles.comparison}>
        <h3>{labels.previous}</h3>
        <VersionView key={comparison} id={comparison} labels={labels} outline={outline} latest={false} />
      </div>}
      <VersionView key={id} id={id} labels={labels} outline={outline} latest={id === latest} edit={edit} />
    </div>
  </>;
}

export function CoursePortfolio(props: Props) {
  return <section aria-label={props.labels.title} className={styles.page}>
    <PortfolioContent {...props} />
  </section>;
}
