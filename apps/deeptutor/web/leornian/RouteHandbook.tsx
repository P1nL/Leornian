"use client";

import { useState } from "react";
import { inputClass, selectClass, SettingRow, SettingSection } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { Expand } from "./Expand";
import { LoadProgress } from "./LoadProgress";
import type { components } from "./shared/course-contracts";
import { useCourseRead } from "./useCourseRead";

type Copy = (zh: string, en: string) => string;
type Plan = components["schemas"]["CourseProgress"];
type Handbook = components["schemas"]["TutorHandbook"];
type Entry = Handbook["entries"][number];
type Change = { action: "correct"; entry_id: string; text: string }
  | { action: "remove"; entry_id: string }
  | { action: "enable" | "disable" };

function EntryText({ entry, plan, copy: c }: { entry: Entry; plan: Plan; copy: Copy }) {
  const title = (key: string) => plan.nodes.find(node => node.key === key)?.title ?? key;
  const kinds = {
    strategy: c("教学策略", "Teaching strategy"),
    misconception: c("易错点", "Misconception"),
    follow_up: c("后续跟进", "Follow-up"),
  };
  const sources = {
    teaching: c("教学", "Lesson"), feedback: c("反馈", "Feedback"), finish: c("节点小结", "Step summary"),
    portfolio: c("作品", "Course work"), assessment: c("考核", "Assessment"),
  };
  return <>
    <p className="text-xs text-muted-foreground">
      {kinds[entry.kind]} · {entry.node_key ? title(entry.node_key) : c("整条路线", "Entire route")} · {" "}
      {entry.origin === "learner" ? c("学员纠正", "Corrected by you") : c("导师整理", "Compiled by tutor")}
    </p>
    <p className="whitespace-pre-wrap text-sm leading-relaxed">{entry.text}</p>
    {entry.sources.length > 0 && <details className="text-xs text-muted-foreground">
      <summary className="cursor-pointer">{c("依据与来源", "Evidence and sources")}</summary>
      {entry.sources.map(source => <div key={`${source.kind}:${source.ref}`} className="mt-2 border-s border-border ps-3">
        <p className="whitespace-pre-wrap text-sm text-foreground">{source.detail}</p>
        <p>{sources[source.kind]} · {title(source.node_key)} · {source.ref}</p>
      </div>)}
    </details>}
  </>;
}

function HandbookContent({ plan, copy: c, lock, refreshPlans }: {
  plan: Plan; copy: Copy; lock: (locked: boolean) => void; refreshPlans: () => void;
}) {
  const path = `/v1/plans/${encodeURIComponent(plan.plan_id)}/handbook`;
  const { data, error, reload, update } = useCourseRead<Handbook>(path);
  type EntryChange = Extract<Change, { entry_id: string }>;
  const [edit, setEdit] = useState<EntryChange & { revision_id: string }>();
  const [busy, setBusy] = useState(false);
  const [blocked, setBlocked] = useState<{ original: Handbook; message?: string }>();
  const [notice, setNotice] = useState("");
  const mismatch = data && (data.plan_id !== plan.plan_id || data.revision_id !== plan.revision_id);
  const book = mismatch ? undefined : data;
  const refreshing = !!book && blocked?.original === book && !blocked.message;
  const revisionChanged = edit && edit.revision_id !== plan.revision_id;
  const problem = mismatch ? c("路线版本已更新，请重新读取。", "The route changed. Reload it.")
    : error ? c("暂时无法读取导师手册。", "Could not load the handbook.")
    : blocked?.original === book ? blocked?.message : undefined;
  const status = {
    idle: c("尚未整理", "Not yet compiled"), queued: c("等待整理", "Queued"),
    dispatching: c("整理中", "Compiling"), ready: c("已整理", "Up to date"),
    failed: c("整理失败", "Update failed"), unknown: c("整理结果待核对", "Update outcome unknown"),
    stale: c("需要更新", "Update needed"),
  };
  const current = edit && book?.entries.find(entry => entry.id === edit.entry_id);
  function begin(change?: EntryChange) {
    setEdit(change && { ...change, revision_id: plan.revision_id });
    setNotice("");
    lock(!!change);
  }
  async function submit(change: Change) {
    if (!book || busy || problem || refreshing || revisionChanged) return;
    setBusy(true);
    lock(true);
    setNotice("");
    try {
      const response = await fetch(`/leornian${path}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ revision_id: book.revision_id, expected_version: book.version, ...change }),
      });
      if (response.status === 409) {
        setBlocked({ original: book, message: c("手册已更新，请重新读取并核对后再修改。", "The handbook changed. Reload and check the latest text before editing.") });
        return;
      }
      if (!response.ok) throw Error();
      const saved: Handbook = await response.json();
      if (saved.plan_id !== book.plan_id || saved.revision_id !== book.revision_id) throw Error();
      update({ data: saved });
      setEdit(undefined);
      setNotice({
        correct: c("已保存纠正。", "Correction saved."), remove: c("已移除。", "Entry removed."),
        enable: c("已启用自动整理。", "Automatic updates enabled."), disable: c("已停用自动整理。", "Automatic updates disabled."),
      }[change.action]);
      lock(false);
    } catch {
      setBlocked({ original: book, message: c("暂时无法确认修改结果，请重新读取后核对。", "Could not confirm the change. Reload to check the result.") });
    } finally {
      setBusy(false);
      if (!edit) lock(false);
    }
  }

  const editor = edit && <div className="space-y-2">
    {edit.action === "correct" ? <label className="block text-sm">{c("纠正内容", "Correction")}
      <textarea rows={3} maxLength={400} disabled={busy} value={edit.text} className={`${inputClass} mt-1 resize-y`}
        onChange={event => setEdit({ ...edit, text: event.currentTarget.value })} />
    </label> : <p className="text-sm">{c("移除这条记录？", "Remove this entry?")}</p>}
    {revisionChanged ? <p role="alert">{c("路线已改版。请复制要保留的文字，再取消本次修改。", "The route changed. Copy any text you want to keep, then cancel this edit.")}</p>
      : book && !current && <p role="alert">{c("这条记录已移除。", "This entry has been removed.")}</p>}
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant={edit.action === "remove" ? "danger" : "primary"} loading={busy}
        disabled={!!problem || revisionChanged || !current || (edit.action === "correct" && (!edit.text.trim() || edit.text.trim() === current.text))}
        onClick={() => void submit(edit)}>
        {edit.action === "correct" ? c("保存纠正", "Save correction") : c("确认移除", "Confirm removal")}
      </Button>
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => begin()}>{c("取消", "Cancel")}</Button>
    </div>
  </div>;

  return <div className="mt-2 text-sm [overflow-wrap:anywhere]">
    {problem && <p role="alert" className="py-2">{problem} <button type="button" className="underline" onClick={() => {
      if (mismatch) refreshPlans();
      reload();
    }}>{c("重新读取", "Reload")}</button></p>}
    {((!book && !problem) || refreshing) && <LoadProgress label={c("正在读取导师手册", "Loading handbook")} />}
    {notice && <p role="status" className="py-2 text-muted-foreground">{notice}</p>}
    {book && <>
      <SettingRow title={c("本路线自动整理", "Automatic updates for this route")}
        description={c("辅助任务模型根据本路线的教学片段、反馈和成果整理建议，可能产生费用。", "The background model uses lesson excerpts, feedback and results from this route. Charges may apply.")}
        control={<Button size="sm" variant="secondary" disabled={busy || !!edit || !!problem || refreshing}
          onClick={() => void submit({ action: book.enabled ? "disable" : "enable" })}>
          {book.enabled ? c("停用自动整理", "Disable automatic updates") : c("启用自动整理", "Enable automatic updates")}
        </Button>} />
      <div className="flex flex-wrap items-baseline gap-2 pb-3 text-xs text-muted-foreground">
        <span>{status[book.status]}</span>
        {book.updated_at && <time dateTime={book.updated_at}>{new Date(book.updated_at).toLocaleString()}</time>}
        {book.error_code && <span>{book.error_code}</span>}
        {!problem && <button type="button" className="underline" disabled={busy || !!edit || refreshing}
          onClick={() => { setNotice(""); setBlocked({ original: book }); reload(); }}>{c("刷新", "Refresh")}</button>}
      </div>
      {!book.entries.length && <p className="text-muted-foreground">{c("这条路线还没有手册记录。", "No entries for this route yet.")}</p>}
      {book.entries.map(entry => <article key={entry.id} className="space-y-2 border-t border-border py-4">
        <EntryText entry={entry} plan={plan} copy={c} />
        {current?.id === entry.id ? editor : !edit && <div className="flex gap-2">
          <Button size="sm" variant="secondary" disabled={busy || !!problem || refreshing}
            onClick={() => begin({ action: "correct", entry_id: entry.id, text: entry.text })}>{c("纠正", "Correct")}</Button>
          <Button size="sm" variant="ghost" disabled={busy || !!problem || refreshing}
            onClick={() => begin({ action: "remove", entry_id: entry.id })}>{c("移除", "Remove")}</Button>
        </div>}
      </article>)}
    </>}
    {!current && editor}
  </div>;
}

export function RouteHandbook({ copy: c }: { copy: Copy }) {
  const { data, error, reload } = useCourseRead<Plan[]>("/v1/course-progress");
  const [selected, setSelected] = useState<Plan>();
  const [locked, setLocked] = useState(false);
  const plans = data?.filter(plan => plan.confirmed);
  const plan = plans?.find(item => item.plan_id === selected?.plan_id) ?? (locked ? selected : undefined);
  return <SettingSection title={c("路线导师手册", "Route tutor handbook")}>
    {error ? <p role="alert">{c("无法读取学习路线。", "Could not load routes.")} <button type="button"
      className="underline" onClick={reload}>{c("重新读取", "Reload")}</button></p>
      : !plans ? <LoadProgress label={c("正在读取路线", "Loading routes")} />
      : !plans.length ? <p className="py-3 text-sm text-muted-foreground">{c("还没有已确认的路线。", "No confirmed routes yet.")}</p>
      : <label className="block pt-3 text-sm">{c("选择学习路线", "Choose a route")}
        <select className={`${selectClass} mt-1`} value={plan?.plan_id ?? ""} disabled={locked}
          onChange={event => setSelected(plans.find(item => item.plan_id === event.currentTarget.value))}>
          <option value="">{c("请选择", "Select a route")}</option>
          {plans.map(item => <option key={item.plan_id} value={item.plan_id}>{item.title} · v{item.revision}</option>)}
        </select>
      </label>}
    <Expand open={!!plan}>
      {plan && <HandbookContent key={plan.plan_id} plan={plan} copy={c} lock={setLocked} refreshPlans={reload} />}
    </Expand>
  </SettingSection>;
}
