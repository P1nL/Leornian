"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Check, Plus, SlidersHorizontal } from "lucide-react";
import { useTranslation } from "react-i18next";
import { formatConfiguredProviderName } from "@/lib/provider-branding";
import { scrollToSettingsElement } from "@/features/settings/navigation/settings-scroll";
import {
  RegistryField, RegistryModelIdField, RegistryProbe, registryButton, registryPrimary,
} from "@/components/settings/RegistryControls";
import {
  AddModelSurface, ModelCard, ModelEditorSurface, ModelFields, ModelTestSurface,
} from "@/components/settings/ModelWorkspaceViews";
import { WorkspaceDetailEmpty, WorkspaceRail, WorkspaceSplit } from "@/components/settings/WorkspaceShell";
import { inputClass, selectClass } from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { providerProbeInput, providerRegistry, type ProviderSource } from "@/lib/provider-registry";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import type { CourseService } from "./ProviderCourseService";
import type { components } from "./shared/course-contracts";
import { writeMaterialSetting as write } from "./material-setup";
import { modelIsChecked } from "./model-services";
import { modelConfigurationChanged } from "./useCourseRead";

type S = components["schemas"];
type Profile = S["ModelProfile"];
type Connection = S["ModelConnection"];
type Test = S["ModelConnectionTest"];
type Props = { operation: CourseService; title: string; initialProvider: string | null; initialConnection: string | null };
type Source = { key: string; name: string; provider?: ProviderSource; connection?: Connection };

export function MaterialModels(props: Props) {
  const { catalogEditable } = useSettings();
  const c = useCopy();
  if (!catalogEditable) return <p className="text-sm text-muted-foreground">
    {c("当前工作区不允许编辑模型。", "Model editing is unavailable in this workspace.")}</p>;
  return <MaterialConfiguration {...props} />;
}

function MaterialConfiguration(props: Props) {
  const read = useCourseRead<S["ModelConfiguration"]>("/v1/model-configuration");
  if (!read.data) return <ReadState {...read} />;
  return <ModelList {...props} config={read.data} reload={read.reload} />;
}

function ModelList({ operation, title, initialProvider, initialConnection, config, reload }: Props & {
  config: S["ModelConfiguration"]; reload: () => void;
}) {
  const c = useCopy(), { t, i18n } = useTranslation();
  const { catalog } = useSettings();
  const editor = useRef<HTMLDivElement>(null);
  const profiles = config.profiles.filter(profile => profile.operation === operation);
  const mapping = config.mappings.find(item => item.role === operation);
  const sources: Source[] = providerRegistry(catalog).map(provider => ({
    key: provider.id, provider,
    name: formatConfiguredProviderName(provider.provider, provider.name, i18n.resolvedLanguage ?? i18n.language),
    connection: config.connections.find(row => !row.deleted && row.workspace_provider_id === provider.id
      && row.workspace_operation === operation),
  }));
  for (const connection of config.connections) {
    if (!connection.deleted && !connection.workspace_provider_id &&
        config.protocols?.some(protocol => protocol.id === connection.protocol && protocol.operations.includes(operation))) {
      sources.push({ key: connection.id, name: `${connection.label} · ${connection.base_url}`, connection });
    }
  }
  const sourceOf = (profile: Profile) => sources.find(item => item.connection?.id === profile.connection_id);
  const requested = initialConnection || initialProvider;
  const requestedProfile = requested && profiles.find(profile => sourceOf(profile)?.key === requested);
  const [selected, setSelected] = useState(() => requested
    ? requestedProfile ? requestedProfile.id : ""
    : profiles.find(profile => profile.id === mapping?.profile_id)?.id ?? profiles[0]?.id ?? "");
  const [adding, setAdding] = useState(Boolean(requested && !requestedProfile));
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false), [notice, setNotice] = useState(""), [error, setError] = useState("");
  const profile = adding ? undefined : profiles.find(item => item.id === selected);
  const filtered = profiles.filter(item =>
    `${item.label} ${item.model} ${sourceOf(item)?.name ?? ""}`.toLowerCase().includes(query.trim().toLowerCase()));
  const supported = config.capabilities?.includes("explicit-role-assignment.v1");
  function choose(id?: string) {
    if (id !== undefined) setSelected(id);
    setAdding(id === undefined); setNotice(""); setError("");
    if (window.matchMedia?.("(max-width: 1279px)").matches) {
      requestAnimationFrame(() => scrollToSettingsElement(editor.current));
    }
  }
  async function change(action: () => Promise<Profile | void>, message: string) {
    if (busy) return;
    setBusy(true); setNotice(""); setError("");
    try {
      const result = await action();
      if (result) {
        setSelected(result.id); setAdding(false); setQuery("");
      }
      setNotice(message);
    } catch (problem) {
      setError(problem instanceof TypeError || problem instanceof SyntaxError
        ? c("未收到保存结果，已重新读取配置，请先核对。", "No receipt. Check the refreshed configuration before trying again.")
        : (problem as Error).message);
    } finally {
      window.dispatchEvent(new Event(modelConfigurationChanged));
      setBusy(false);
    }
  }
  return <div className="space-y-5">
    {!sources.length && <div className="rounded-xl border border-[var(--border)] p-5 text-sm">
      <p>{t("Add a provider before adding models.")}</p>
      <Link href="/settings/connections" className="mt-3 inline-block underline underline-offset-4">{t("Go to providers")}</Link>
    </div>}
    <WorkspaceSplit rail={<WorkspaceRail
    action={<button type="button" className={`${registryButton} w-full py-2`} disabled={busy}
      onClick={() => choose()}><Plus size={14} />{t("Add model")}</button>}
    search={{ label: t("Find model"), placeholder: t("Search by model or provider"), value: query, onChange: setQuery }}
    empty={!filtered.length ? t(profiles.length ? "No models match your search." : "No models configured yet.") : undefined}>
    {filtered.map(item => {
      const source = sourceOf(item);
      return <ModelCard key={item.id} disabled={busy} selected={!adding && item.id === selected}
        onSelect={() => choose(item.id)} label={item.label} modelId={item.model}
        provider={source?.provider?.provider} providerName={source?.name ?? t("Provider unavailable")}
        defaultLabel={item.id === mapping?.profile_id ? t("Default model") : undefined} />;
    })}
  </WorkspaceRail>} detail={<div ref={editor} className="min-w-0 scroll-mt-4 space-y-3">
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    {notice && <p role="status" className="text-sm text-muted-foreground">{notice}</p>}
    {!adding && !profile && selected ? <ReadState reload={reload} /> :
      !supported ? <InlineAlert tone="danger">{c("请更新服务后再配置模型。", "Update the service to configure models.")}</InlineAlert> :
      !adding && !profile ? <WorkspaceDetailEmpty icon={<SlidersHorizontal size={17} />} title={t("Nothing selected")}
        hint={t("Select a model to view its settings and connection test.")} /> :
      <ModelEditor key={`${profile?.id}:${profile?.revision}`} profile={profile} sources={sources}
        operation={operation} title={title} busy={busy} mapping={mapping} cancel={() => choose(selected)}
        initialSource={profile ? sourceOf(profile)?.key : requested ?? sources.find(item =>
          item.provider?.source.service_overrides?.[operation]?.enabled || item.connection)?.key}
        save={(source, fields) => change(async () => {
          const connection = source.connection ?? await write<Connection>("workspace-models", "POST",
            { provider_id: source.key, operation });
          const path = profile ? `model-profiles/${profile.id}` : "model-profiles";
          return write<Profile>(`${path}?assign_roles=false`, profile ? "PATCH" : "POST", {
            ...fields, connection_id: connection.id, operation, roles: [operation],
            enabled: true, allow_private_material: true,
            context_tokens: profile?.context_tokens ?? 0, max_output_tokens: profile?.max_output_tokens ?? 0,
            embedding_dimensions: profile?.embedding_dimensions ?? 1024, thinking: profile?.thinking ?? "",
            ...(profile ? { expected_revision: profile.revision } : {}),
          });
        }, c("模型已保存。", "Model saved."))}
        assign={() => change(async () => {
          if (!profile) return;
          await write(`model-role-mappings/${operation}`, "PUT", {
            profile_id: profile.id, expected_profile_revision: profile.revision,
            expected_mapping_revision: mapping?.revision ?? 0,
          });
        }, c("已设为默认模型。", "Default model updated."))} />}
  </div>} /></div>;
}

type Fields = Pick<Profile, "label" | "model" | "timeout_seconds">;

function ModelEditor({ profile, sources, initialSource, mapping, operation, title, busy, save, assign, cancel }: {
  profile?: Profile; sources: Source[]; initialSource?: string; mapping?: S["ModelRoleMapping"];
  operation: CourseService; title: string; busy: boolean;
  save: (source: Source, fields: Fields) => void; assign: () => void; cancel: () => void;
}) {
  const c = useCopy(), { t } = useTranslation();
  const { providers, mutateCatalog, applying, autoSavePending, hasUnsavedChanges, settingsSaveError } = useSettings();
  const [key, setKey] = useState(initialSource ?? "");
  const [label, setLabel] = useState(profile?.label ?? ""), [model, setModel] = useState(profile?.model ?? "");
  const [timeout, setTimeoutValue] = useState(String(profile?.timeout_seconds ?? 300));
  const [listed, setListed] = useState<string[]>();
  const source = sources.find(item => item.key === key);
  const provider = source?.provider, connection = source?.connection;
  const available = provider ? provider.source.service_overrides?.[operation]?.enabled : !!connection;
  const providerPending = !!provider && (applying || autoSavePending || hasUnsavedChanges);
  const locked = busy || providerPending;
  const ready = !!(available && connection?.enabled && connection.credential_present);
  const dirty = !profile?.enabled || !profile.allow_private_material || connection?.id !== profile.connection_id ||
    label !== profile.label || model !== profile.model || Number(timeout) !== profile.timeout_seconds;
  const link = provider ? `/settings/connections?${new URLSearchParams({ provider: provider.id, courseService: operation })}`
    : "/settings/connections";
  const isDefault = !!profile && profile.id === mapping?.profile_id;
  const invalid = !available || locked || !dirty || !model.trim() || model.trim().length > 200 ||
    label.trim().length > 100 || !Number.isInteger(Number(timeout)) || Number(timeout) < 10 || Number(timeout) > 1800;
  function submit() {
    if (invalid || !source) return;
    save(source, { label: label.trim() || model.trim().slice(0, 100), model: model.trim(), timeout_seconds: Number(timeout) });
  }
  const providerField = <label className="block space-y-1.5 text-[13px] font-medium">
    <span className="block">{t("Configured provider")}</span>
    <select aria-label={t("Configured provider")} className={selectClass} value={key} disabled={busy}
      onChange={event => { setKey(event.target.value); setListed(undefined); }}>
      <option value="" disabled>{t("Choose a provider")}</option>
      {sources.filter(item => item.key === key || item.provider?.source.models_enabled !== false)
        .map(item => <option key={item.key} value={item.key}>{item.name}</option>)}
    </select>
  </label>;
  const modelField = <RegistryModelIdField label={t("Model ID")} value={model} onChange={setModel} disabled={busy}
    options={(listed ?? provider?.source.discovery?.models.map(item => item.id) ?? [])
      .filter(id => modelIsChecked(provider?.source.discovery, id))}
    placeholder={t("Choose a listed model or enter a model ID")} required invalid={!!profile && !model.trim()} />;
  const serviceState = providerPending ? <p role="status" className="text-[13px] text-muted-foreground">
    {settingsSaveError || c("等待提供方设置保存…", "Waiting for provider settings…")}
  </p> : provider && !available && <div className="flex flex-wrap items-center gap-3 text-[13px]">
    <span>{c("此提供方尚未启用该服务。", "This service is not enabled for the provider.")}</span>
    <button type="button" className={registryButton} disabled={locked} onClick={() => mutateCatalog(next => {
      const row = providerRegistry(next).find(item => item.id === provider.id);
      if (row) {
        const overrides = row.source.service_overrides ?? {};
        row.source.service_overrides = { ...overrides, [operation]: { ...overrides[operation], enabled: true } };
      }
    })}>{c("启用此服务", "Enable service")}</button>
  </div>;
  const discovery = provider && available && !providerPending && <RegistryProbe listing
    input={providerProbeInput(provider, providers[provider.service || "llm"]?.find(item => item.value === provider.provider)?.base_url)}
    discovery={provider.source.discovery} onResult={result => setListed(result.models.map(item => item.id))} />;
  const timeoutField = <label className="block space-y-1.5 text-[13px] font-medium">
    <span className="block">{c("总超时（秒）", "Timeout (seconds)")}</span>
    <input type="number" min={10} max={1800} className={inputClass} value={timeout} disabled={busy}
      onChange={event => setTimeoutValue(event.target.value)} />
  </label>;
  const saveLabel = c("保存模型", "Save model");
  const permission = <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
    {c("保存后即启用此模型，并允许向它发送学习材料。", "Saving enables this model and allows it to receive learning materials.")}
  </p>;
  if (!profile) return <AddModelSurface title={t("Add model")} action={saveLabel} disabled={invalid}
    busy={busy} onCreate={submit} onCancel={cancel}>
    <div className="grid gap-4 sm:grid-cols-2">{providerField}</div>
    {serviceState && <div className="mt-3">{serviceState}</div>}
    {discovery && <div className="mt-4">{discovery}</div>}
    <div className="mt-4 grid gap-4 sm:grid-cols-2">
      <div>{modelField}
        {!model.trim() && <p className="mt-1.5 text-[13px] text-muted-foreground">{t("Model ID is required.")}</p>}
      </div>
      <RegistryField label={c("配置名称", "Display name")} value={label} onChange={setLabel}
        disabled={busy} placeholder={c("留空使用模型 ID", "Defaults to the model ID")} />
    </div>
    <details className="my-4 text-[13px]">
      <summary className="mb-3 cursor-pointer text-muted-foreground">{c("高级设置", "Advanced settings")}</summary>
      <div className="grid gap-4 sm:grid-cols-2">{timeoutField}</div>
    </details>
    {permission}
  </AddModelSurface>;
  return <ModelEditorSurface title={title} name={label || model} modelId={model} saved={!dirty}
    provider={provider?.provider} providerName={source?.name ?? t("Provider unavailable")}
    renameLabel={t("Rename model")} onRename={setLabel}>
    <ModelFields>
      <div className="space-y-2">
        {providerField}
        <Link className="inline-block text-[13px] text-[var(--muted-foreground)] underline underline-offset-4 transition-colors hover:text-[var(--foreground)]" href={link}>
          {t("Manage provider connection")}</Link>
      </div>
      <div className="space-y-2">
        {modelField}
        <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
          {c("双击上方名称或点击编辑图标可重命名。", "Double-click the name above or use the edit button to rename it.")}
        </p>
      </div>
    </ModelFields>
    {serviceState}
    {discovery && <details open>
      <summary className="mb-3 cursor-pointer text-[13px] text-[var(--muted-foreground)]">{t("settings.serviceConfig.discovery")}</summary>
      {discovery}
    </details>}
    <ModelFields>
      {timeoutField}
      {connection && <div className="space-y-1.5 text-[13px]">
        <p className="font-medium">{c("服务接口", "Service endpoint")}</p>
        <p className="break-all text-muted-foreground">{connection.protocol} · {connection.base_url}</p>
        {provider && <Link href={link} className="inline-block text-muted-foreground underline underline-offset-4">
          {c("调整服务协议和接口地址", "Edit service protocol and endpoint")}</Link>}
      </div>}
    </ModelFields>
    {connection && <ModelTest profile={profile} connection={connection} disabled={dirty || !ready || locked} />}
    {!ready && <p className="text-[13px] text-muted-foreground">{c("请检查提供方连接。", "Check the provider connection.")}</p>}
    {dirty && permission}
    <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4">
      <button type="button" className={registryButton} disabled={isDefault || locked || dirty || !ready} onClick={assign}>
        {isDefault && <Check size={13} />}{t(isDefault ? "Default model" : "Set as default")}
      </button>
      {dirty && <button className={`${registryPrimary} ml-auto`} type="button" disabled={invalid} onClick={submit}>{saveLabel}</button>}
    </div>
  </ModelEditorSurface>;
}

type TestTarget = { profile: Profile; connection: Connection };

export function ModelTest({ profile, connection, disabled, candidate }: {
  profile?: Profile;
  connection?: Connection;
  disabled: boolean;
  candidate?: { model: string; prepare: () => Promise<TestTarget> };
}) {
  const c = useCopy(), { t } = useTranslation();
  const read = useCourseRead<Test[]>("/v1/model-connection-tests");
  const [submittedFor, setSubmittedFor] = useState<Test[]>();
  const [error, setError] = useState("");
  const submitted = useRef(false);
  const tests = read.data?.filter(item => item.profile_id === profile?.id && item.connection_id === connection?.id);
  const pending = tests?.some(item => item.status === "queued" || item.status === "dispatching");
  const testing = pending || (read.data && submittedFor === read.data);
  useEffect(() => {
    if (!pending) return;
    const timer = window.setTimeout(read.reload, 2000);
    return () => window.clearTimeout(timer);
  }, [pending, read.data, read.reload]);
  const labels = {
    queued: c("等待测试", "Queued"), dispatching: c("测试中", "Testing"),
    succeeded: c("固定协议样例通过", "Protocol sample passed"), failed: c("测试未通过", "Test failed"),
    cancelled: c("测试已取消", "Cancelled"), unknown: c("结果未知，新测试将另行计费", "Unknown result. A new test is billed separately."),
  };
  async function test() {
    if (submitted.current || !tests || testing || disabled) return;
    submitted.current = true;
    setSubmittedFor(read.data); setError("");
    try {
      const target = connection && profile ? { connection, profile } : await candidate?.prepare();
      if (!target) throw Error(c("请先选择模型。", "Choose a model first."));
      await write(`model-connections/${target.connection.id}/tests`, "POST", {
        expected_connection_revision: target.connection.revision, profile_id: target.profile.id, allow_billable: true,
      });
    } catch (problem) {
      setError(problem instanceof TypeError || problem instanceof SyntaxError
        ? c("未收到测试回执，请先核对测试记录。", "No receipt. Check previous tests before submitting again.")
        : (problem as Error).message);
    } finally {
      read.reload(); submitted.current = false;
    }
  }
  return <ModelTestSurface title={t("Test this model")} modelId={profile?.model ?? candidate?.model ?? ""} running={!!testing}
    disabled={disabled || !tests || !!testing} onTest={() => void test()}
    action={tests?.length ? c("重新测试（可能计费）", "Retest (charges may apply)") : c("开始测试（可能计费）", "Start test (charges may apply)")}>
    <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
      {c("使用已保存的配置发送测试样例，不会更改默认模型。", "Sends a sample using the saved settings without changing the default model.")}
    </p>
    {error && <InlineAlert tone="danger">{error}</InlineAlert>}
    {!tests ? <ReadState {...read} /> : tests.length > 0 && <details className="text-[13px]" open={!!pending || tests[0].status === "unknown"}>
      <summary className="cursor-pointer">{c("测试记录", "Test history")} · {labels[tests[0].status]}</summary>
      {tests.map(item => <p key={item.id} className="mt-2 break-words text-muted-foreground">
        {new Date(item.created_at).toLocaleString()} · {labels[item.status]} {item.error_code}
      </p>)}
    </details>}
  </ModelTestSurface>;
}
