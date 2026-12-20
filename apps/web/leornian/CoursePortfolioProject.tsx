"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { inputClass, selectClass } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import type { components } from "@leornian/api-contracts";
import type { programmingLabels } from "./programming-pages";
import { useCourseRead } from "./useCourseRead";
import styles from "./CoursePortfolio.module.css";

type Schema = components["schemas"];
type Project = Schema["ProjectSource"];
type Run = Schema["PortfolioRun"];
type Labels = ReturnType<typeof programmingLabels>["routeOutline"]["portfolio"]["project"];
type SavedDraft = {
  id: string; revision: number; planId: string; update: (draft: Schema["PortfolioDraft"]) => void;
};
const filenames = {
  python: "main.py", javascript: "main.js", typescript: "main.ts",
  java: "Main.java", go: "main.go", csharp: "Program.cs",
  c: "main.c", cpp: "main.cpp", rust: "main.rs", bash: "main.sh",
};

export function ProjectFiles({ project, labels, change, savedDraft, onFile }: {
  project?: Project | null; labels: Labels; change?: (value: Project | null) => void;
  savedDraft?: SavedDraft;
  onFile?: (path?: string) => void;
}) {
  const code = useRef<HTMLTextAreaElement>(null);
  const [index, select] = useState(0);
  const [action, setAction] = useState<"rename" | "newFile" | "remove">();
  const [path, setPath] = useState("");
  const [invalid, setInvalid] = useState(false);
  if (!project) return <label className={styles.node}>{labels.add}
    <select className={selectClass} value="" aria-label={labels.language} onChange={event => {
      const language = event.target.value as Project["language"];
      const entrypoint = filenames[language];
      select(0);
      change?.({ language, entrypoint, files: [{ path: entrypoint, content: "", read_only: false }] });
    }}>
      <option value="" disabled>{labels.language}</option>
      {Object.keys(filenames).map(language => <option key={language}>{language}</option>)}
    </select>
  </label>;
  const { files, entrypoint, language } = project;
  const file = files[index] ?? files[0];
  const fixedEntry = language === "java" || language === "csharp";

  function apply() {
    if (!project || !change) return;
    const name = path.trim();
    if (action === "remove") {
      const remaining = files.filter(item => item !== file);
      change(remaining.length ? { ...project, files: remaining } : null);
      select(0);
    } else {
      if (!/^[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_.-]+)*\.[A-Za-z0-9_-]+$/.test(name)
        || name.split("/").some(part => part === "." || part === "..")
        || files.some(item => item.path === name && (action === "newFile" || item !== file))) {
        setInvalid(true);
        return;
      }
      if (action === "newFile") {
        change({ ...project, files: [...files, { path: name, content: "", read_only: false }] });
        select(files.length);
      } else {
        change({ ...project, entrypoint: entrypoint === file.path ? name : entrypoint,
          files: files.map(item => item === file ? { ...item, path: name } : item) });
      }
    }
    setAction(undefined);
  }

  return <div className={styles.files}>
    <div className={styles.row}>
      <select className={selectClass} aria-label={labels.file} value={index}
        onChange={event => {
          const selected = Number(event.target.value);
          select(selected);
          onFile?.(files[selected].path);
          setAction(undefined);
        }}>
        {files.map((item, i) => <option key={item.path} value={i}>
          {item.path}{item.path === entrypoint ? ` · ${labels.entry}` : ""}
        </option>)}
      </select>
      {change && <details className={styles.notes}>
        <summary>{labels.file}<ChevronDown size={14} /></summary>
        <div className={styles.fileActions}>
          {(["newFile", "rename", "remove"] as const).map(key => <button type="button" key={key}
            disabled={(key === "newFile" && files.length >= 32)
              || (key === "rename" && file.path === entrypoint && fixedEntry)
              || (key === "remove" && files.length > 1 && file.path === entrypoint)}
            onClick={event => {
              setAction(key);
              setPath(key === "rename" ? file.path : "");
              setInvalid(false);
              event.currentTarget.closest("details")?.removeAttribute("open");
            }}>{labels[key]}</button>)}
          {!fixedEntry && file.path !== entrypoint && <button type="button"
            onClick={() => change({ ...project, entrypoint: file.path })}>{labels.entry}</button>}
        </div>
      </details>}
    </div>
    {action && <div className={styles.row}>
      {action !== "remove" && <input className={inputClass} aria-label={labels.name} placeholder={labels.name}
        value={path} maxLength={160} onChange={event => { setPath(event.target.value); setInvalid(false); }} />}
      <Button size="sm" variant="ghost" onClick={() => setAction(undefined)}>{labels.keep}</Button>
      <Button size="sm" onClick={apply}>{action === "remove" ? labels.confirm : labels[action]}</Button>
    </div>}
    {invalid && action && <p role="alert">{labels.invalid}</p>}
    {change ? <textarea key={file.path} ref={code} className={styles.bodyField} data-code="true" spellCheck={false}
      data-work-path={file.path} onFocus={() => onFile?.(file.path)}
      aria-label={labels.source} maxLength={100000} value={file.content} onChange={event => change({
        ...project, files: files.map(item => item === file ? { ...item, content: event.target.value } : item),
      })} /> : <pre className={styles.source}><code>{file.content}</code></pre>}
    {change && (!onFile || savedDraft) && (savedDraft ? <ProjectEdits key={savedDraft.id} draft={savedDraft}
      path={file.path} code={code} labels={labels} /> : <p className={styles.hint}>{labels.draftHint}</p>)}
  </div>;
}

function ProjectEdits({ draft, path, code, labels }: {
  draft: SavedDraft; path: string; code: React.RefObject<HTMLTextAreaElement | null>; labels: Labels;
}) {
  const base = `/v1/plans/${encodeURIComponent(draft.planId)}/portfolio/draft`;
  const { data, error, reload } = useCourseRead<Schema["PortfolioEdit"][]>(`${base}/${draft.id}/edits`);
  const [selection, select] = useState<{ path: string; start_offset: number; before_text: string }>();
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    if (!data?.some(item => item.state === "queued" || item.state === "dispatching")) return;
    const timer = window.setTimeout(reload, 2000);
    return () => window.clearTimeout(timer);
  }, [data, reload]);

  function choose() {
    const area = code.current;
    if (!area) return;
    const before_text = area.value.slice(area.selectionStart, area.selectionEnd);
    if (!before_text.trim() || Array.from(before_text).length > 6000) {
      select(undefined);
      setProblem(labels.limit);
      return;
    }
    setProblem("");
    setInstruction("");
    select({ path, before_text, start_offset: Array.from(area.value.slice(0, area.selectionStart)).length });
  }

  async function request(decision?: { id: string; accept: boolean }) {
    setBusy(true);
    setProblem("");
    try {
      const url = `/leornian${base}/edits`;
      const response = decision
        ? await fetch(`${url}/${decision.id}?accept=${decision.accept}`, { method: "PUT" })
        : await fetch(url, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...selection, id: crypto.randomUUID(), draft_id: draft.id,
              base_revision: draft.revision, instruction, allow_external: true }),
          });
      const result = await response.json();
      if (!response.ok) {
        setProblem(result.message || labels.editFailed);
        return;
      }
      if (decision?.accept && result && mounted.current) draft.update(result);
      select(undefined);
      reload();
    } catch {
      select(undefined);
      setProblem(labels.unknown);
      reload();
    } finally {
      setBusy(false);
    }
  }

  return <div className={styles.edits}>
    <Button size="sm" variant="ghost" onClick={choose} disabled={busy || !data}>{labels.ask}</Button>
    {selection && <>
      <pre className={styles.source}>{selection.path}{"\n"}{selection.before_text}</pre>
      <input className={inputClass} value={instruction} maxLength={800} aria-label={labels.direction}
        placeholder={labels.direction} onChange={event => setInstruction(event.target.value)} />
      <p className={styles.hint}>{labels.share}</p>
      <Button size="sm" disabled={busy} onClick={() => void request()}>{labels.send}</Button>
    </>}
    {(problem || error) && <p role="alert">{problem || error} <button className="underline"
      onClick={reload}>{labels.readAgain}</button></p>}
    {data?.filter(item => item.accepted == null).map(item => <div key={item.id}>
      <p className={styles.hint}>{item.path} · {item.state === "queued" ? labels.awaiting
        : item.state === "failed" ? labels.editFailed : labels[item.state]}</p>
      {item.state === "ready" && <>
        <pre className={styles.source}><del>{item.before_text}</del>{"\n"}<ins>{item.replacement}</ins></pre>
        {([true, false] as const).map(accept => <Button key={String(accept)} size="sm"
          variant={accept ? "secondary" : "ghost"} disabled={busy}
          onClick={() => void request({ id: item.id, accept })}>{accept ? labels.accept : labels.reject}</Button>)}
      </>}
      {item.state === "unknown" && <button onClick={reload} className="underline">{labels.readAgain}</button>}
    </div>)}
  </div>;
}

function ChangesBody({ url, labels }: { url: string; labels: Labels }) {
  const { data, error, reload } = useCourseRead<string>(url);
  if (error) return <button onClick={reload}>{labels.readAgain}</button>;
  if (data === undefined) return null;
  return <pre className={styles.source}>{data || labels.same}</pre>;
}

export function ProjectChanges({ id, base, labels }: { id: string; base: string; labels: Labels }) {
  const [open, setOpen] = useState(false);
  return <details className={styles.notes} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{labels.changes}<ChevronDown size={14} /></summary>
    {open && <ChangesBody labels={labels} url={`/v1/portfolio/versions/${encodeURIComponent(id)}/changes?base_id=${encodeURIComponent(base)}`} />}
  </details>;
}

type RunProps = {
  id: string; planId: string; labels: Labels; draft?: boolean; onRun?: (id: string) => void;
  workId?: string;
};

export function ProjectRuns(props: RunProps) {
  const [opened, setOpened] = useState(false);
  return <details className={styles.notes} onToggle={event => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{props.labels.run}<ChevronDown size={14} /></summary>
    {opened && <RunBody {...props} />}
  </details>;
}

function RunBody({ id, planId, labels, draft, onRun, workId }: RunProps) {
  const path = draft ? `/v1/plans/${encodeURIComponent(planId)}/portfolio/draft/${encodeURIComponent(id)}/runs`
    : `/v1/portfolio/versions/${encodeURIComponent(id)}/runs`;
  const history = useCourseRead<Run[]>(path);
  const snapshots = useCourseRead<Schema["PortfolioSnapshot"][]>(
    `/v1/plans/${encodeURIComponent(planId)}/portfolio/snapshots${workId ? `?work_id=${encodeURIComponent(workId)}` : ""}`,
  );
  const [selected, select] = useState("");
  const [stdin, setInput] = useState("");
  const [expected, setExpected] = useState<string | null>(null);
  const [restore, setRestore] = useState("");
  const [initial, setInitial] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const newest = history.data?.[0];
  const run = history.data?.find(item => item.command_id === selected) ?? newest;
  const pending = newest?.status === "running" || newest?.status === "queued";
  const reload = history.reload;
  const refreshSnapshots = snapshots.reload;
  useEffect(() => {
    if (!newest) return;
    if (!pending) {
      onRun?.(newest.command_id);
      refreshSnapshots();
      return;
    }
    const timer = window.setTimeout(reload, 1500);
    return () => window.clearTimeout(timer);
  }, [newest, pending, reload, refreshSnapshots, onRun]);

  async function execute() {
    setError("");
    setSending(true);
    try {
      const response = await fetch(`/leornian${path}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ command_id: crypto.randomUUID(), stdin, expected_stdout: expected,
          restore_from: restore || null, initial_data: restore ? null : initial }),
      });
      if (!response.ok) {
        setError((await response.json()).message || labels.error);
        return;
      }
      select("");
      history.update({ data: [await response.json(), ...(history.data ?? [])] });
    } catch {
      setError(labels.error);
      reload();
    } finally {
      setSending(false);
    }
  }

  async function download(commandId: string) {
    try {
      const response = await fetch(`/leornian${path}/${commandId}/delivery`);
      if (!response.ok) throw Error();
      const href = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = href;
      anchor.download = `portfolio-${id}.zip`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(href), 1000);
    } catch {
      setError(labels.downloadError);
    }
  }

  return <>
    {(history.error || snapshots.error) && <button type="button" className="underline"
      onClick={() => { reload(); refreshSnapshots(); }}>{labels.error}</button>}
    <label>{labels.stdin}<textarea className={inputClass} rows={2} maxLength={8192} value={stdin}
      onChange={event => setInput(event.target.value)} /></label>
    <label><input type="checkbox" checked={expected !== null}
      onChange={event => setExpected(event.target.checked ? "" : null)} /> {labels.expected}</label>
    {expected !== null && <textarea className={inputClass} rows={2} value={expected} maxLength={4096}
      placeholder={labels.exact} aria-label={labels.exact} onChange={event => setExpected(event.target.value)} />}
    <label>{labels.restore}
      <select className={selectClass} value={restore} onChange={event => setRestore(event.target.value)}>
        <option value="">{labels.fresh}</option>
        {restore && !snapshots.data?.some(item => item.command_id === restore)
          && <option value={restore}>{restore}</option>}
        {snapshots.data?.map(item => <option key={item.command_id} value={item.command_id}>
          v{item.version} · {new Date(item.created_at).toLocaleString()}{item.verified ? ` · ${labels.passed}` : ""}
        </option>)}
      </select>
    </label>
    {!restore && <textarea className={inputClass} aria-label={labels.initial} placeholder={labels.initial}
      maxLength={65536} value={initial} rows={2} onChange={event => setInitial(event.target.value)} />}
    <p className="my-2">{labels.storage}</p>
    <Button size="sm" disabled={pending || sending || !history.data} onClick={() => void execute()}>{labels.execute}</Button>
    {error && <p role="alert">{error}</p>}
    {run && <>
      <label>{labels.version}
        <select className={selectClass} value={run.command_id} onChange={event => select(event.target.value)}>
          {history.data?.map(item => <option key={item.command_id} value={item.command_id}>
            {new Date(item.created_at).toLocaleString()} · {labels[item.status]}
          </option>)}
        </select>
      </label>
      <p role="status">{run.environment.language} {run.environment.runtime_version} · {labels[run.status]}
        {run.status === "completed" && run.verified != null && ` · ${run.verified ? labels.passed : labels.mismatch}`}</p>
      {run.error_code && <p>{run.error_code}</p>}
      {run.compilation && (run.compilation.stderr || run.compilation.stdout) && <>
        <p>{labels.compile}</p><pre className={styles.source}>{run.compilation.stdout}{run.compilation.stderr}</pre>
      </>}
      {run.output && <>
        <p>{labels.output} · {run.output.outcome} · {run.output.exit_code}</p>
        <pre className={styles.source}>{run.output.stdout}{run.output.stderr}</pre>
      </>}
      {run.status === "completed" && run.verified !== false && <>
        <details><summary>{labels.snapshot}</summary><pre className={styles.source}>{run.output?.portfolio_data}</pre></details>
        {!draft && <Button variant="ghost" size="sm" onClick={() => void download(run.command_id)}>{labels.download}</Button>}
      </>}
      <Button variant="ghost" size="sm" onClick={() => {
        setInput(run.stdin);
        setExpected(run.expected_stdout ?? null);
        setInitial(run.initial_data ?? "");
        setRestore(run.restore_from ?? "");
      }}>{labels.again}</Button>
    </>}
  </>;
}
