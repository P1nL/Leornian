"use client";

import { useEffect, useRef, useState } from "react";
import { ModelTestPanel } from "@/components/settings/ModelTestPanel";
import { RegistryField, registryButton } from "@/components/settings/RegistryControls";
import { useSettings } from "@/features/settings/store/SettingsStore";
import type { CatalogModel, CatalogProfile } from "@/lib/model-catalog-types";
import { providerRegistry, type ProviderSource } from "@/lib/provider-registry";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import { ModelTest } from "./MaterialModels";
import { writeMaterialSetting, type MaterialConfig } from "./material-setup";
import type { ModelService } from "./model-services";
import { modelConfigurationChanged } from "./useCourseRead";

type Props = {
  source: ProviderSource;
  service: Exclude<ModelService, "llm" | "task">;
  model?: CatalogModel;
  profile?: CatalogProfile;
  materialModel?: string;
};

export function ServiceTest({ source, service, profile, model, materialModel }: Props) {
  const { catalogDirty, saving, applying } = useSettings();
  const disabled = catalogDirty || saving || applying || source.source.models_enabled === false ||
    source.source.service_overrides?.[service]?.enabled === false;
  if (service === "ocr" || service === "rerank") {
    return materialModel ? <MaterialTest key={JSON.stringify([source.id, service, materialModel])}
      source={source} operation={service} model={materialModel} disabled={disabled} /> : null;
  }
  if (!profile) return null;
  return <fieldset className="min-w-0" disabled={disabled}>
    <ModelTestPanel service={service} profile={profile} model={model} />
  </fieldset>;
}

function MaterialTest({ source, operation, model, disabled }: {
  source: ProviderSource; operation: "ocr" | "rerank"; model: string; disabled: boolean;
}) {
  const c = useCopy();
  const { catalog, saveModelCatalog } = useSettings();
  const read = useCourseRead<MaterialConfig>("/v1/model-configuration");
  const [timeoutInput, setTimeoutInput] = useState<string>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  function findTarget(data: MaterialConfig) {
    const connection = data.connections.find(row => !row.deleted && row.workspace_provider_id === source.id &&
      row.workspace_operation === operation);
    const profile = data.profiles.find(row => row.connection_id === connection?.id && row.operation === operation && row.model === model);
    if (connection && profile) return { connection, profile };
  }
  async function prepare(timeout?: number) {
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    if (!source.source.service_overrides?.[operation]) {
      const next = structuredClone(catalog);
      const channel = providerRegistry(next).find(row => row.id === source.id);
      if (!channel) throw Error(c("提供方不可用。", "Provider unavailable."));
      (channel.source.service_overrides ??= {})[operation] = { enabled: true };
      if (!await saveModelCatalog(next)) throw Error(c("请核对提供方设置后重试。", "Check the provider settings and retry."));
    }
    await writeMaterialSetting("workspace-models", "POST", {
      provider_id: source.id, operation, allow_private_material: false,
      profile: { operation, model, label: model.slice(0, 100), timeout_seconds: timeout },
    }, signal);
    const response = await fetch("/leornian/v1/model-configuration", { cache: "no-store", signal });
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    const data: MaterialConfig = await response.json();
    const target = findTarget(data);
    if (!target || signal.aborted) throw Error(c("无法读取测试模型。", "Test model unavailable."));
    read.update({ data });
    window.dispatchEvent(new Event(modelConfigurationChanged));
    return target;
  }
  if (!read.data) return <ReadState {...read} />;
  const target = findTarget(read.data);
  const seconds = target?.profile.timeout_seconds ?? 300;
  const invalid = timeoutInput !== undefined && !validTimeout(timeoutInput);
  async function updateTimeout(value: string) {
    setTimeoutInput(value);
    setError("");
    if (!validTimeout(value) || saving) return;
    const timeout = Number(value);
    setSaving(true);
    try {
      const { profile } = target ?? await prepare(timeout);
      if (profile.timeout_seconds !== timeout) {
        const { id, revision, created_at: _created, ...fields } = profile;
        await writeMaterialSetting(`model-profiles/${id}?assign_roles=false`, "PATCH", {
          ...fields, timeout_seconds: timeout, expected_revision: revision,
        });
        window.dispatchEvent(new Event(modelConfigurationChanged));
      }
    } catch (problem) {
      setError((problem as Error).message);
      read.reload();
    } finally {
      setSaving(false);
    }
  }
  return <>
    <div className="flex flex-wrap items-end gap-2">
      <RegistryField label={c("总超时（秒）", "Timeout (seconds)")} type="number" commitOnBlur
        value={timeoutInput ?? String(seconds)} disabled={disabled || saving} onChange={value => void updateTimeout(value)} />
      {saving && <span role="status" className="text-xs">{c("正在保存…", "Saving…")}</span>}
      {invalid && <p role="alert" className="text-xs text-destructive">{c("请输入 10 到 1800 之间的整数。", "Enter an integer from 10 to 1800.")}</p>}
      {error && timeoutInput !== undefined && <><p role="alert" className="text-xs text-destructive">{error}</p>
        <button type="button" className={registryButton} disabled={disabled || saving}
          onClick={() => void updateTimeout(timeoutInput)}>{c("重试", "Retry")}</button></>}
    </div>
    <ModelTest {...target} candidate={{ model, prepare }} disabled={disabled || saving || invalid || !!error} />
  </>;
}

function validTimeout(value: string) {
  return /^\d+$/.test(value) && Number(value) >= 10 && Number(value) <= 1800;
}
