"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useState, type SetStateAction } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, MoreHorizontal, Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import Modal from "@/components/common/Modal";
import { SettingSection, SettingRow, inputClass } from "@/components/settings/shared";
import { WorkspaceInstructionsField } from "@/components/workspaces/WorkspaceInstructionsField";
import { WorkspaceResourcePicker } from "@/components/workspaces/WorkspaceResourcePicker";
import { SystemWorkspaceSnapshot } from "@/components/workspaces/SystemWorkspaceSnapshot";
import { useStagedSettings } from "@/features/settings/store/useStagedSettings";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { selectWorkspace } from "@/lib/workspace-scope";
import {
  getWorkspaceCatalog, inheritedWorkspaceResources, migrateWorkspace, saveWorkspace, workspaceLabel,
  type ChatWorkspaceRegistration, type WorkspaceCatalog,
} from "@/lib/workspaces-api";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { Expand } from "./Expand";
import { useCopy, ReadState } from "./CourseSettings";
import { LocationSettings } from "./Programming";
import { EnvironmentSettings } from "./SettingsEnvironment";
import { CollaborationDefaultsSection } from "./CollaborationControl";
import { discoverWorkspaceData, labels } from "@/features/settings/sections/DataMigrationSettingsSection";
import { formatFileSize } from "@/lib/knowledge-helpers";

const FolderPicker = dynamic(() => import("@/components/workspaces/ServerFolderPicker").then(module => module.ServerFolderPicker));
type Workspace = ChatWorkspaceRegistration;
type Move = (path: string, id?: string) => Promise<void>;
type WorkspaceEdits = Pick<Parameters<typeof saveWorkspace>[0], "name" | "instructions" | "resources">;
const noEdits: WorkspaceEdits = {};

function StorageUsage() {
  const c = useCopy();
  const scope = useActiveWorkspaceId();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<Awaited<ReturnType<typeof discoverWorkspaceData>>>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!open) return;
    let active = true;
    discoverWorkspaceData(scope).then(value => {
      if (active) { setData(value); setError(""); }
    })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [scope, open, revision]);
  const features = data?.features.filter(row => !row.feature.startsWith("historical_")) ?? [];
  const total = features.reduce((sum, row) => sum + (row.error ? 0 : row.bytes), 0);
  const title = c("存储空间占用", "Storage usage");
  const reload = () => { setError(""); setRevision(value => value + 1); };
  return <>
    <button type="button" className="dt-settings-destination" data-setting-title={title} aria-expanded={open} onClick={() => setOpen(value => !value)}>
      {title}<span className="inline-flex items-center gap-2 text-sm text-muted-foreground">
        {data && !error ? formatFileSize(total) : c("查看", "View")}<ChevronDown size={15} />
      </span>
    </button>
    <Expand open={open} className="px-3 pb-3">
      {error || !data ? <ReadState error={error} reload={reload} /> : <>
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">{c("统计当前工作区可迁移的文件，未计入独立课程环境与读取失败的目录。",
            "Counts transferable files in this workspace. Separate course environments and unreadable folders are excluded.")}</p>
          <Button size="sm" variant="ghost" onClick={reload}>{c("刷新", "Refresh")}</Button>
        </div>
        {features.filter(row => row.bytes || row.files || row.error).sort((a, b) => b.bytes - a.bytes).map(row =>
          <div key={row.feature} className="my-3 text-sm">
            <div className="flex justify-between gap-3"><span>{labels[row.feature] ? c(labels[row.feature][1], labels[row.feature][0]) : row.label}</span>
              <span className="tabular-nums">{row.error ? c("读取失败", "Unavailable") : formatFileSize(row.bytes)}</span></div>
            {row.error ? <p className="break-all text-xs text-muted-foreground">{row.error}</p> :
              <div className="mt-1.5 h-1 overflow-hidden rounded bg-muted">
                <div className="h-full rounded bg-primary" style={{ width: `${total ? row.bytes / total * 100 : 0}%` }} />
              </div>}
          </div>)}
      </>}
    </Expand>
  </>;
}

function CreateWorkspace({ close, created }: { close: () => void; created: (row: Workspace) => void }) {
  const c = useCopy();
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [resources, setResources] = useState(inheritedWorkspaceResources);
  const [instructions, setInstructions] = useState("");
  const [browse, setBrowse] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <>
    <Modal isOpen={!browse} onClose={() => { if (!busy) close(); }} title={c("新建工作区", "New workspace")}>
      <form className="space-y-4 text-sm" onSubmit={async event => {
        event.preventDefault();
        if (!name.trim() || busy) return;
        setBusy(true);
        setError("");
        try {
          created(await saveWorkspace({ name: name.trim(), resources, instructions, path: path.trim() || undefined }));
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : String(reason));
          setBusy(false);
        }
      }}>
        <fieldset className="min-w-0 space-y-4" disabled={busy}>
          <label className="block">{c("工作区名称", "Workspace name")}
            <input className={`${inputClass} mt-2`} required maxLength={100} value={name} onChange={event => setName(event.target.value)} />
          </label>
          <label className="block">{c("存储位置", "Storage location")}
            <input className={`${inputClass} mt-2`} value={path} onChange={event => setPath(event.target.value)}
              placeholder={c("使用默认工作区目录", "Use default workspace folder")} />
          </label>
          <Button type="button" size="sm" variant="secondary" onClick={() => setBrowse(true)}>{c("选择已有目录", "Choose existing folder")}</Button>
          <details><summary className="mb-2 cursor-pointer">{c("工作区指令", "Workspace instructions")}</summary>
            <WorkspaceInstructionsField value={instructions} onChange={setInstructions} />
          </details>
          <details><summary className="mb-2 cursor-pointer">{c("可用资源", "Available resources")}</summary>
            <WorkspaceResourcePicker value={resources} onChange={setResources} />
          </details>
          {error && <InlineAlert tone="danger">{error}</InlineAlert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={close}>{c("取消", "Cancel")}</Button>
            <Button type="submit" disabled={!name.trim()} loading={busy}>{c("创建工作区", "Create workspace")}</Button>
          </div>
        </fieldset>
      </form>
    </Modal>
    {browse && <FolderPicker onClose={() => setBrowse(false)} onSelect={folder => {
      setPath(folder.path);
      if (!name.trim()) setName(folder.name.slice(0, 100));
      setBrowse(false);
    }} />}
  </>;
}

function FolderLocation({ row, path, move }: { row?: Workspace; path: string; move: Move }) {
  const c = useCopy();
  const [editing, setEditing] = useState(false);
  const [target, setTarget] = useState("");
  const title = row ? c("工作区目录", "Workspace folder") : c("工作区根目录", "Workspace root folder");
  return <>
    <SettingRow title={title} description={path} control={
      <Button size="sm" variant="secondary" aria-expanded={editing} onClick={() => {
        setTarget(path);
        setEditing(value => !value);
      }}>{editing ? c("取消", "Cancel") : c("更改", "Change")}</Button>} />
    <Expand open={editing}>
      <form className="space-y-3 px-3 pb-4 text-sm" onSubmit={event => {
        event.preventDefault();
        if (target.trim() && target.trim() !== path) void move(target.trim(), row?.workspace_id);
      }}>
        <p className="text-muted-foreground">{row ? c("迁移到新的目录，原目录保留为备份。", "Move to a new folder and keep the original as a backup.") :
          c("跟随根目录的工作区将一起迁移。迁移前请结束正在运行的对话。", "Workspaces following this root will move together. Finish running chats first.")}</p>
        <input aria-label={title} className={inputClass} value={target} required onChange={event => setTarget(event.target.value)} />
        <Button type="submit" disabled={!target.trim() || target.trim() === path}>{c("开始迁移", "Start migration")}</Button>
      </form>
    </Expand>
  </>;
}

function WorkspaceEntry({ row, active, blocked, archive, move }: {
  row: Workspace; active: boolean; blocked: boolean; archive: () => void; move: Move;
}) {
  const { t, i18n } = useTranslation();
  const c = useCopy();
  const custom = row.kind === "workspace";
  const [editing, setEditing] = useState(false);
  const [field, setField] = useState<"name" | "instructions" | "resources">();
  const [saved, setSaved] = useState<WorkspaceEdits>(noEdits);
  const committed = useCallback((edit: SetStateAction<WorkspaceEdits>) => {
    setSaved(value => ({ ...value, ...(typeof edit === "function" ? edit(value) : edit) }));
  }, []);
  const [pending, change] = useStagedSettings(`workspace-fields:${row.workspace_id}`, noEdits, committed);
  const draft = { ...saved, ...pending };
  const name = draft.name ?? workspaceLabel(row, i18n.language.startsWith("zh"), t);
  const instructions = draft.instructions ?? row.instructions ?? "";
  const [input, setInput] = useState("");
  const toggle = (key: typeof field) => {
    setInput(key === "name" ? name : instructions);
    setField(value => value === key ? undefined : key);
  };
  const editable = row.kind !== "system" && !row.archived;
  const more = <Button size="sm" variant="ghost" aria-label={`${c("管理", "Manage")} ${name}`} aria-expanded={editing}
    onClick={() => setEditing(value => !value)}><MoreHorizontal size={17} aria-hidden /></Button>;
  const fields = <>
    <SettingRow title={c("工作区名称", "Workspace name")} control={custom && editable ?
      <button className="inline-flex items-center gap-2 break-all text-sm" type="button" aria-expanded={field === "name"}
        onClick={() => toggle("name")}>{name}<ChevronDown size={15} /></button> : <span className="text-sm">{name}</span>} />
    <Expand open={field === "name"}>
      <div className="px-3 pb-4"><input className={inputClass} aria-label={c("重命名工作区", "Rename workspace")}
        maxLength={100} value={input} onChange={event => setInput(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && !event.nativeEvent.isComposing) event.currentTarget.blur(); }}
        onBlur={() => {
          if (input.trim() && input.trim() !== name) change(value => ({ ...value, name: input.trim() }));
          setField(value => value === "name" ? undefined : value);
        }} /></div>
    </Expand>
    <FolderLocation key={row.path} row={row} path={row.path} move={move} />
    {editable && <>
      <button type="button" className="dt-settings-destination" data-setting-title={c("工作区指令", "Workspace instructions")}
        aria-expanded={field === "instructions"} onClick={() => toggle("instructions")}>
        {c("工作区指令", "Workspace instructions")}<ChevronDown size={16} /></button>
      <Expand open={field === "instructions"}><div className="px-3 pb-4" onBlur={event => {
        if (event.currentTarget.contains(event.relatedTarget)) return;
        if (input !== instructions) change(value => ({ ...value, instructions: input }));
      }}>
        <WorkspaceInstructionsField value={input} onChange={setInput} />
      </div></Expand>
      <button type="button" className="dt-settings-destination" data-setting-title={c("可用资源", "Available resources")}
        aria-expanded={field === "resources"} onClick={() => toggle("resources")}>
        {c("可用资源", "Available resources")}<ChevronDown size={16} /></button>
      <Expand open={field === "resources"}><div className="px-3 pb-4">
        <WorkspaceResourcePicker workspaceId={row.workspace_id} value={draft.resources ?? row.resources ?? inheritedWorkspaceResources()}
          onChange={resources => change(value => ({ ...value, resources }))} />
      </div></Expand>
    </>}
    {row.kind === "system" && <SystemWorkspaceSnapshot />}
    {row.error && <InlineAlert tone="danger">{row.error}</InlineAlert>}
  </>;
  if (active) return <SettingSection title={c("当前工作区", "Current workspace")}>{fields}</SettingSection>;
  return <div className="border-b border-border/60 last:border-b-0">
    <SettingRow title={name} description={row.archived ? c("已归档", "Archived") : row.error || undefined}
      control={<span className="inline-flex items-center gap-2">
        {editable && row.status === "ready" && <Button size="sm" variant="secondary" disabled={blocked}
          onClick={() => void selectWorkspace(custom ? row.workspace_id : "", "/settings/data")}>{c("切换", "Switch")}</Button>}
        {more}
      </span>} />
    <Expand open={editing} className="px-3 pb-4">
      {fields}
      {custom && <Button size="sm" variant="secondary" disabled={blocked} onClick={archive}>
        {row.archived ? c("恢复工作区", "Restore workspace") : c("归档工作区", "Archive workspace")}
      </Button>}
    </Expand>
  </div>;
}

export default function SettingsWorkspace({ actions }: { actions: HTMLDivElement | null }) {
  const c = useCopy();
  const scope = useActiveWorkspaceId();
  const { saving, applying, hasUnsavedChanges, autoSavePending } = useSettings();
  const [catalog, setCatalog] = useState<WorkspaceCatalog>();
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const blocked = saving || applying || autoSavePending || hasUnsavedChanges || busy;
  useEffect(() => {
    let active = true;
    getWorkspaceCatalog().then(data => { if (active) setCatalog(data); })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  if (!catalog) return <ReadState error={error} reload={() => {
    setError("");
    setRevision(value => value + 1);
  }} />;
  const current = catalog.workspaces.find(row => scope ? row.workspace_id === scope : row.kind === "general");
  async function run(action: () => Promise<WorkspaceCatalog>) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      setCatalog(await action());
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }
  const move: Move = (path, id) => run(() => migrateWorkspace(path, id));
  const entry = (row: Workspace) => <WorkspaceEntry key={`${row.workspace_id}:${row.archived}`} row={row} active={row === current}
    blocked={blocked} move={move} archive={() => void run(async () => {
      const saved = await saveWorkspace({ archived: !row.archived }, row.workspace_id);
      return { ...catalog, workspaces: catalog.workspaces.map(entry => entry === row ? saved : entry) };
    })} />;
  return <>
    {actions && createPortal(<Button size="sm" variant="secondary" disabled={busy}
      icon={<Plus size={15} />} onClick={() => setCreating(true)}>{c("新建工作区", "New workspace")}</Button>, actions)}
    {creating && <CreateWorkspace close={() => setCreating(false)} created={row => {
      setCatalog({ ...catalog, workspaces: [...catalog.workspaces, row] });
      setCreating(false);
    }} />}
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    {busy && <p role="status" className="text-sm text-muted-foreground">{c("正在更新工作区…", "Updating workspaces…")}</p>}
    <fieldset disabled={busy} className="min-w-0">
      {current ? entry(current) : <ReadState error={c("当前工作区不可用。", "Current workspace is unavailable.")} reload={() => setRevision(value => value + 1)} />}
      <SettingSection title={c("工作区管理", "Manage workspaces")}>
        {catalog.workspaces.filter(row => row !== current).map(entry)}
      </SettingSection>
      <SettingSection title={c("存储管理", "Storage")}>
        <FolderLocation key={catalog.root} path={catalog.root} move={move} />
        <LocationSettings key={scope} scope={scope} />
        <StorageUsage />
      </SettingSection>
    </fieldset>
    <CollaborationDefaultsSection />
    <EnvironmentSettings />
  </>;
}
