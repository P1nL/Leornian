"use client";

import { useId, useState } from "react";
import { ChevronDown, SlidersHorizontal } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { SettingRow, SettingSection, selectClass } from "@/components/settings/shared";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { Popup } from "./Expand";
import { useCourseRead } from "./useCourseRead";
import { setupRead } from "./first-run-client";
import { useTranslation } from "react-i18next";

type Defaults = components["schemas"]["CollaborationDefaults"];
type State = components["schemas"]["CollaborationState"];
type Field = "mode" | "approval" | "access";
type Surface = "chat" | "course" | "work" | "course_work" | "reading" | "notes";
type Props = { sessionId?: string | null; workId?: string; surface: Surface };

function useLabels() {
  const { i18n } = useTranslation();
  const zh = (i18n.resolvedLanguage || i18n.language || "zh").startsWith("zh");
  const choices: Record<Field, Record<string, string>> = {
    mode: zh
      ? { guide: "学习指导", co_create: "边做边学", direct: "直接协作" }
      : { guide: "Guide me", co_create: "Learn by doing", direct: "Direct assistance" },
    approval: zh ? { ask: "按需询问", existing: "仅使用已有权限" }
      : { ask: "Ask as needed", existing: "Existing permissions only" },
    access: zh ? { read: "只读", work: "作品读写", extended: "扩展访问" }
      : { read: "Read only", work: "Edit work", extended: "Extended access" },
  };
  const labels = zh
    ? { title: "协作设置", mode: "协作方式", approval: "批准策略", access: "操作权限",
        defaults: "默认协作权限", end: "结束本次协作", retry: "重试" }
    : { title: "Collaboration", mode: "Assistance", approval: "Approval", access: "Access",
        defaults: "Default permissions", end: "End collaboration", retry: "Retry" };
  return { labels, choices };
}

function isSession(data: Defaults): data is State {
  return "mode" in data && "defaults_revision" in data;
}

function usePreferences<T extends Defaults>(path: string) {
  const read = useCourseRead<T>(path);
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState("");
  async function save(field?: Field, value?: string) {
    const data = read.data;
    if (!data || saving || read.refreshing) return;
    setSaving(true);
    setFailure("");
    try {
      if (isSession(data)) {
        const { revision, defaults_revision, generation } = data;
        if (!field) {
          const r = await fetch(`/leornian${path}&generation=${generation}`, { method: "DELETE" });
          if (!r.ok) throw Error((await r.json()).message || `HTTP ${r.status}`);
          read.reload();
          return;
        }
        const result = await setupRead<T>(path.slice(1), {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_revision: revision, defaults_revision, generation, [field]: value }),
        });
        read.update({ data: result });
      } else if (field) {
        const result = await setupRead<T>(path.slice(1), {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...data, [field]: value }),
        });
        read.update({ data: result });
      }
    } catch (error) {
      setFailure(error instanceof Error ? error.message : String(error));
      read.reload();
    } finally {
      setSaving(false);
    }
  }
  return { ...read, saving, save, error: failure || read.error };
}

export function CollaborationDefaultsSection() {
  const { labels, choices } = useLabels();
  const { data, error, save, saving } = usePreferences<Defaults>("/v1/collaboration/defaults");
  return <SettingSection title={labels.defaults}>
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    {data && (["approval", "access"] as const).map(key =>
      <SettingRow key={key} title={labels[key]} control={
        <select aria-label={labels[key]} className={selectClass} value={data[key]} disabled={saving}
          onChange={e => void save(key, e.currentTarget.value)}>
          {Object.entries(choices[key]).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      } />)}
  </SettingSection>;
}

export function CollaborationControl({ sessionId, surface, workId }: Props) {
  if (!sessionId) return null;
  return <SessionControl key={`${sessionId}:${surface}:${workId || ""}`}
    sessionId={sessionId} surface={surface} workId={workId} />;
}

function WorkPermissions({ workId, sessionId }: { workId: string; sessionId: string }) {
  const { i18n } = useTranslation();
  const zh = (i18n.resolvedLanguage || i18n.language || "zh").startsWith("zh");
  const path = `/v1/host/works/${encodeURIComponent(workId)}/permissions`;
  const grants = useCourseRead<components["schemas"]["WorkGrant"][]>(`${path}?session_id=${encodeURIComponent(sessionId)}`);
  const [error, setError] = useState("");
  async function revoke(id: string) {
    setError("");
    try {
      const response = await fetch(`/leornian${path}/${id}`, { method: "DELETE" });
      if (!response.ok) throw Error((await response.json()).message || `HTTP ${response.status}`);
      grants.reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    }
  }
  if (error || grants.error) return <InlineAlert tone="danger">{error || grants.error}</InlineAlert>;
  if (!grants.data?.length) return null;
  return <div className="grid max-h-36 gap-2 overflow-auto text-xs">
    {grants.data.map(grant => <div key={grant.id} className="flex items-center gap-2">
      <span className="min-w-0 flex-1 truncate" title={grant.target}>
        {grant.lifetime === "work" ? (zh ? "作品" : "Work") : (zh ? "本次会话" : "Session")}
        {" · "}{grant.capability} {grant.target}
      </span>
      <button type="button" onClick={() => void revoke(grant.id)}>{zh ? "撤销" : "Revoke"}</button>
    </div>)}
  </div>;
}

function SessionControl({ sessionId, surface, workId }: Props & { sessionId: string }) {
  const path = `/v1/collaboration/sessions/${encodeURIComponent(sessionId)}?surface=${surface}`;
  const read = usePreferences<State>(path);
  const { labels, choices } = useLabels();
  const [open, setOpen] = useState(false);
  const menu = useMenuPopover<HTMLDivElement>(open, setOpen);
  const id = useId();
  const data = read.data;
  const active = data && choices.mode[data.mode];
  const companion = surface === "notes" || surface === "reading";
  const fields: Field[] = companion ? ["mode"] : ["mode", "approval", "access"];
  const caption = data ? fields.map(key => choices[key][data[key]]).join(" · ") : "";
  return <div ref={menu} className="relative min-w-0">
    <button type="button" aria-label={`${labels.title} ${caption}`} title={caption} aria-haspopup="dialog"
      aria-expanded={open} aria-controls={open ? id : undefined}
      className="inline-flex h-8 max-w-full items-center gap-1.5 rounded-lg px-2 text-[13px] text-muted-foreground hover:bg-muted focus-visible:bg-muted"
      onClick={() => { if (!open && !read.saving) read.reload(); setOpen(!open); }}>
      <SlidersHorizontal size={15} aria-hidden className="shrink-0" />
      {!companion && surface !== "chat" && <span className="hidden truncate sm:inline">{active}</span>}
      <ChevronDown size={12} aria-hidden />
    </button>
    <Popup id={id} role="dialog" open={open} aria-label={labels.title}
      className="absolute bottom-full left-0 z-50 mb-1 w-64 max-w-[75vw] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-3 text-sm shadow-md">
      {read.error && <InlineAlert tone="danger">{read.error}</InlineAlert>}
      {data && <fieldset disabled={read.saving || read.refreshing} aria-busy={read.refreshing}
        className="grid min-w-0 gap-3">
        {fields.map(key => <label className="grid gap-1" key={key}>
          <span className="text-xs text-muted-foreground">{labels[key]}</span>
          <select value={data[key]} className={selectClass}
            onChange={e => void read.save(key, e.currentTarget.value)}>
            {Object.entries(choices[key]).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>
        </label>)}
        {open && workId && <WorkPermissions workId={workId} sessionId={sessionId} />}
        {data.generation && <button type="button" className="text-left text-xs text-muted-foreground hover:text-foreground"
          onClick={() => void read.save()}>{labels.end}</button>}
      </fieldset>}
      {!data && read.error && <button type="button" onClick={read.reload}>{labels.retry}</button>}
    </Popup>
  </div>;
}
