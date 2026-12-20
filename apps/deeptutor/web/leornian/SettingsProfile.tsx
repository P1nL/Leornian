"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { inputClass, selectClass, SettingSection, SettingsPageHeader } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { apiFetch, apiUrl, asJsonOrThrow } from "@/lib/api";
import { parseDoc, type ParsedEntry } from "@/lib/memory-graph";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import { LearningProfile } from "./LearningProfile";
import { Frame } from "./Programming";
import { LoadProgress } from "./LoadProgress";
import { programmingLabels } from "./programming-pages";
import { useSettingsSectionAddress } from "./settings-location";
import type { components } from "./shared/course-contracts";

type Schema = components["schemas"];
const memoryPath = "/api/memory/doc/L3/preferences";

async function readMemories(signal?: AbortSignal) {
  const response = await apiFetch(apiUrl(memoryPath), { cache: "no-store", signal });
  const doc = await asJsonOrThrow(response) as { content: string };
  return doc.content;
}

export function correctMemory(content: string, original: ParsedEntry, replacement: string) {
  const lines = content.split("\n");
  const index = lines.findIndex(line => {
    if (!line.includes(original.id)) return false;
    const entry = parseDoc(line).entries[0];
    return entry?.id === original.id && entry.text === original.text;
  });
  if (index < 0 || !original.text || !replacement.trim() || /[\r\n]/.test(replacement)) return null;
  const prefix = lines[index].match(/^\s*-\s+/)?.[0];
  if (!prefix) return null;
  lines[index] = prefix + lines[index].slice(prefix.length).replace(original.text, () => replacement.trim());
  const result = lines.join("\n");
  const updated = parseDoc(result).entries.find(entry => entry.id === original.id);
  return updated?.text === replacement.trim() && updated.refs.join("\n") === original.refs.join("\n") ? result : null;
}

function RememberedItems({ query }: { query: string }) {
  const c = useCopy();
  const [entries, setEntries] = useState<ParsedEntry[]>();
  const [draft, setDraft] = useState<{ item: ParsedEntry; text: string }>();
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    readMemories(controller.signal).then(content => {
      if (!controller.signal.aborted) setEntries(parseDoc(content).entries);
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message);
    });
    return () => controller.abort();
  }, [revision]);

  async function apply(item: ParsedEntry, replacement?: string) {
    if (busy) return;
    if (replacement === undefined && !window.confirm(c("删除这条已记住的信息？", "Delete this memory?"))) return;
    setBusy(true);
    setError("");
    try {
      if (replacement === undefined) {
        await asJsonOrThrow(await apiFetch(apiUrl(`${memoryPath}/entry/${encodeURIComponent(item.id)}`), { method: "DELETE" }));
      } else {
        const content = correctMemory(await readMemories(), item, replacement);
        if (!content) throw Error(c("无法应用这项修改，请重新读取后核对原文。", "Reload the memory and check the original text before editing."));
        await asJsonOrThrow(await apiFetch(apiUrl(memoryPath), {
          method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content }),
        }));
      }
      setDraft(undefined);
      setEntries(undefined);
      setRevision(value => value + 1);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }
  const visible = entries?.filter(item => item.text.toLowerCase().includes(query) || item.id === draft?.item.id);
  return <SettingSection title={c("已记住的信息", "Remembered information")}
    description={c("你在对话中明确要求 Leo 记住的内容。", "Information you explicitly asked Leo to remember in chat.")}>
    {error && <ReadState error={error} reload={() => { setDraft(undefined); setRevision(value => value + 1); }} />}
    {!entries && !error && <LoadProgress label={c("读取记忆", "Loading memories")} />}
    {visible?.length === 0 && <p className="dt-profile-empty">{query ? c("没有匹配的记忆。", "No matching memories.") : c("还没有记住的信息。", "No memories yet.")}</p>}
    {visible?.map(item => <div key={item.id} className="dt-profile-entry">
      {draft?.item.id === item.id ? <form className="flex flex-wrap items-center gap-2" onSubmit={event => {
        event.preventDefault();
        void apply(item, draft.text);
      }}>
        <input className={`${inputClass} min-w-0 flex-1`} aria-label={c("纠正记忆", "Correct memory")}
          value={draft.text} disabled={busy} onChange={event => setDraft({ item, text: event.target.value })} />
        <Button size="sm" disabled={busy || !draft.text.trim()} type="submit">{c("确认修改", "Confirm edit")}</Button>
        <Button size="sm" variant="ghost" type="button" disabled={busy} onClick={() => setDraft(undefined)}>{c("取消", "Cancel")}</Button>
      </form> : <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{item.text}</span>
        <Button size="sm" variant="ghost" disabled={busy || !!draft} onClick={() => setDraft({ item, text: item.text })}>{c("修改", "Edit")}</Button>
        <Button size="sm" variant="ghost" disabled={busy || !!draft} onClick={() => void apply(item)}>{c("删除", "Delete")}</Button>
      </div>}
      {item.refs.length > 0 && <details className="text-xs text-muted-foreground">
        <summary>{c("信息来源", "Sources")}</summary>
        {item.refs.map(ref => <p key={ref} className="break-all">{ref}</p>)}
      </details>}
    </div>)}
  </SettingSection>;
}

function Preferences({ query }: { query: string }) {
  const c = useCopy();
  const read = useCourseRead<Schema["StyleEdit"][]>("/v1/teaching-style");
  const [open, setOpen] = useState(false);
  const labels = {
    order: c("讲解顺序", "Explanation order"), detail: c("回答详略", "Level of detail"),
    questions: c("提问频率", "Questions"), practice: c("练习安排", "Practice"),
  };
  const matches = read.data?.filter(item => item.choice && `${labels[item.dimension]} ${item.choice}`.toLowerCase().includes(query));
  return <SettingSection title={c("学习偏好", "Learning preferences")}>
    {!read.data ? <ReadState {...read} /> : matches?.length ? matches.map(item =>
      <details key={item.dimension} className="dt-profile-entry">
        <summary className="flex justify-between gap-4">{labels[item.dimension]}<span className="text-muted-foreground">{item.choice}</span></summary>
        <p className="mt-2 text-xs text-muted-foreground">{c("你设置的全局偏好", "Your global preference")} · {new Date(item.edited_at).toLocaleString()}</p>
      </details>) : <p className="dt-profile-empty">{query ? c("没有匹配的偏好。", "No matching preferences.") :
        c("可以直接开始学习，随时在对话中说明你的需要。", "Start learning and tell Leo what you need as you go.")}</p>}
    <details className="dt-preferences-advanced" onToggle={event => {
      setOpen(event.currentTarget.open);
      if (!event.currentTarget.open) read.reload();
    }}>
      <summary>{c("调整教学偏好与查看依据", "Edit teaching preferences and review sources")}</summary>
      {open && <Frame view="memory" />}
    </details>
  </SettingSection>;
}

function Skills({ query, course, plans }: {
  query: string; course: string; plans: ReturnType<typeof useCourseRead<Schema["CourseProgress"][]>>;
}) {
  const c = useCopy();
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.resolvedLanguage || i18n.language).routeOutline.profile;
  const matches = plans.data?.filter(plan => plan.confirmed && plan.nodes.length && (!course || course === plan.revision_id))
    .map(plan => plan.title.toLowerCase().includes(query) ? plan :
      { ...plan, nodes: plan.nodes.filter(node => node.title.toLowerCase().includes(query)) })
    .filter(plan => plan.nodes.length);
  return <SettingSection title={c("能力与证据", "Skills & evidence")}
    description={c("按课程查看独立表现、AI 协作和成果质量的评价依据。", "Review independent work, AI collaboration and product quality by course.")}>
    {!plans.data ? <ReadState {...plans} /> : matches?.length ? matches.map(plan =>
      <div key={plan.revision_id} className="dt-profile-entry">
        <p className="font-medium">{plan.title} · v{plan.revision}</p>
        <LearningProfile key={plan.nodes[0].key} plan={plan} labels={labels} />
      </div>) : <p className="dt-profile-empty">{c("暂无匹配的课程记录。", "No matching course records.")}</p>}
  </SettingSection>;
}

export default function SettingsProfile() {
  const c = useCopy();
  const address = useSettingsSectionAddress();
  const tabs = { all: c("全部", "All"), preferences: c("学习偏好", "Learning preferences"),
    memories: c("已记住的信息", "Remembered information"), evidence: c("能力与证据", "Skills & evidence") };
  const tab = new URLSearchParams(address?.search).get("tab") || "all";
  const [filter, setFilter] = useState("");
  const [scope, setScope] = useState("");
  const plans = useCourseRead<Schema["CourseProgress"][]>("/v1/course-progress");
  const query = filter.trim().toLowerCase();
  const all = !Object.hasOwn(tabs, tab) || tab === "all";
  const global = tab === "preferences" || tab === "memories";
  const course = scope !== "global" ? scope : "";
  return <>
    <SettingsPageHeader title={c("学习画像", "Learning profile")} />
    <div className="mb-5 flex flex-wrap gap-x-5 border-b border-border">
      {Object.entries(tabs).map(([key, title]) =>
        <button key={key} type="button" aria-pressed={all ? key === "all" : tab === key}
          className="border-b-2 border-transparent py-3 text-sm text-muted-foreground hover:text-foreground aria-pressed:border-foreground aria-pressed:text-foreground"
          onClick={() => { setScope(""); address?.replaceSearch(`tab=${key}`); }}>{title}</button>)}
    </div>
    <div className="mb-6 flex flex-wrap items-center gap-2">
      <input type="search" aria-label={c("搜索画像内容", "Search profile")} className={`${inputClass} min-w-36 flex-1`}
        placeholder={c("搜索偏好、记忆、课程或节点…", "Search preferences, memories, courses or steps…")}
        value={filter} onChange={event => setFilter(event.target.value)} />
      {!global && <select className={`${selectClass} max-w-full sm:max-w-60`} aria-label={c("适用范围", "Scope")}
        value={scope} onChange={event => setScope(event.target.value)}>
        <option value="">{all ? c("全部范围", "All scopes") : c("全部课程", "All courses")}</option>
        {all && <option value="global">{c("全局", "Global")}</option>}
        {plans.data?.filter(plan => plan.confirmed).map(plan => <option key={plan.revision_id} value={plan.revision_id}>
          {plan.title} · v{plan.revision}
        </option>)}
      </select>}
    </div>
    {((all && !course) || tab === "preferences") && <Preferences query={query} />}
    {((all && !course) || tab === "memories") && <RememberedItems query={query} />}
    {((all && scope !== "global") || tab === "evidence") && <Skills query={query} course={course} plans={plans} />}
  </>;
}
