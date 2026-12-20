"use client";

import { translate } from "@/i18n/label";
import { useContext, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, ChevronDown, ExternalLink, Eye, EyeOff, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import type { ApiFormat, CatalogConnection, CatalogModel, ProviderServiceOverrides, ServiceName } from "@/lib/model-catalog-types";
import { formatProviderLabel } from "@/lib/provider-branding";
import {
  modelProvider, PROVIDER_SERVICES, providerProbeInput, providerServiceSupport, providerUsage, stageRegistryAction,
  updateProvider, type ProviderSource,
} from "@/lib/provider-registry";
import { randomUuid } from "@/lib/random-uuid";
import { ProviderActionHost, SettingsSaveStatus } from "@/leornian/SettingsSaveStatus";
import { useSettingsLocation, useSettingsSectionAddress } from "@/leornian/settings-location";
import { servicesForModel } from "@/leornian/model-services";
import type { MaterialConfig } from "@/leornian/material-setup";
import Tooltip from "@/shared/ui/Tooltip";
import { ProviderProtocol } from "./AddProviderPanel";
import { ChannelModels, ChannelRouting, languageModels, type ModelDraft } from "./ChannelSettings";
import { ChannelServiceModels, type DraftProfile } from "./ChannelServiceModels";
import type { TypeChange } from "./ModelServiceTypes";
import { validContext } from "./ChannelModelRow";
import { CodeBuddyAuthCard } from "./CodeBuddyAuthCard";
import { CodexOAuthCard } from "./CodexOAuthCard";
import { ProviderServices } from "./ProviderServices";
import { RegistryField, RegistryProbe, registryButton, registryPrimary } from "./RegistryControls";
import { SettingsPageHeader, stringifyExtraHeaders } from "./shared";
import { providerConsole, ProviderMark, type Preset } from "./ProviderPresets";
import styles from "./ProviderManager.module.css";

export type ChannelInput = { entry: CatalogConnection; models: CatalogModel[]; defaultId: string; profiles: DraftProfile[] };

function validAddress(value: string) {
  try {
    const url = new URL(value);
    if (url.username || url.password || url.search || url.hash) return false;
    const loopback = ["127.0.0.1", "localhost", "[::1]"].includes(url.hostname);
    return loopback ? ["http:", "https:"].includes(url.protocol) : url.protocol === "https:" && !url.port;
  } catch {
    return false;
  }
}

function parseHeaders(text: string): Record<string, string> | undefined {
  try {
    const value = JSON.parse(text.trim() || "{}");
    if (value && typeof value === "object" && !Array.isArray(value) &&
        Object.values(value).every(item => typeof item === "string")) return value;
  } catch {
    return undefined;
  }
}

function newConnection(preset: Preset): CatalogConnection {
  const custom = preset.value === "custom";
  return {
    id: `conn-${randomUuid()}`, name: custom ? "" : preset.label, provider: preset.value,
    source_service: custom ? "llm" : preset.service, api_key: "", base_url: "", api_version: "",
    api_format: (preset.default_api_format as ApiFormat) || "auto",
    ...(custom ? { service_overrides: { llm: { enabled: true, binding: "custom" } } } : {}),
  };
}

export function ProviderSetup({ preset, existing, onBack, onCancel, onCreate, busy, savedMaterials = [] }: {
  preset: Preset; existing?: ProviderSource; onBack: () => void; onCancel: () => void;
  onCreate: (input: ChannelInput) => void; busy: boolean;
  savedMaterials?: MaterialConfig["profiles"];
}) {
  const { t, i18n } = useTranslation();
  const { draft, mutateCatalog, providers, connectionTargets } = useSettings();
  const actionHost = useContext(ProviderActionHost);
  const location = useSettingsLocation();
  const params = new URLSearchParams(useSettingsSectionAddress()?.search);
  const requested = params.get("service") || params.get("courseService") || "";
  const language = i18n?.resolvedLanguage || i18n?.language || "en";
  const zh = language.startsWith("zh");
  const [entry, setEntry] = useState(() => newConnection(preset));
  const [modelDraft, setModelDraft] = useState<ModelDraft>({ rows: [], defaultId: "" });
  const [profiles, setProfiles] = useState<DraftProfile[]>([]);
  const [dirty, setDirty] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [error, setError] = useState("");
  const [invalidAddress, setInvalidAddress] = useState<string>();
  const [invalidHeaders, setInvalidHeaders] = useState<string>();
  const addressError = zh ? "请输入 HTTPS 地址或本机回环地址，密钥请填在 API Key 中。" : translate("Enter an HTTPS or loopback URL without credentials or query parameters.");
  const headersError = zh ? "附加请求头需为键和值均为文本的 JSON 对象。" : translate("Enter a JSON object with text header values.");
  const channel: ProviderSource = existing ?? {
    id: `connection:${entry.id}`, ref: { connection_id: entry.id },
    name: entry.name, provider: entry.provider, source: entry,
  };
  const listing = channel.source.discovery;
  function configuredIds() {
    const ids = new Set([...modelDraft.rows, ...profiles.flatMap(item => item.profile.models),
      ...(channel.source.material_models || []), ...savedMaterials].map(row => row.model));
    for (const service of [...PROVIDER_SERVICES, "task" as const]) {
      for (const profile of draft.services[service].profiles) {
        for (const model of profile.models) {
          if (modelProvider(draft, service, profile, model)?.id === channel.id) ids.add(model.model);
        }
      }
    }
    return ids;
  }
  const source: ProviderSource = listing?.status === "connected" && !listing.selected_model_ids
    ? { ...channel, source: { ...channel.source, discovery: {
      ...listing, selected_model_ids: Array.from(configuredIds()).filter(id => listing.models.some(item => item.id === id)),
    } } } : channel;
  const connection = source.source;
  const custom = preset.value === "custom";
  const managed = source.provider === "openai_codex";
  const title = custom ? (zh ? "自定义配置" : translate("Custom")) : formatProviderLabel(preset.value, preset.label, language);
  const consoleUrl = providerConsole[preset.value];
  const supported = (service: ServiceName) => providerServiceSupport(source, service, connectionTargets, providers).enabled;
  const languageModel = supported("llm") || (connection.service_overrides?.llm?.enabled !== false &&
    Object.values(connection.model_services ?? {}).some(kinds => kinds.includes("llm")));
  const newModels = languageModel ? modelDraft.rows.filter(row => row.model.trim()) : [];
  const legacy = connection.wire_api === "responses" ? "openai_responses"
    : connection.wire_api === "chat_completions" ? "openai_chat" : undefined;
  const format = (connection.api_format !== "auto" && connection.api_format) || legacy ||
    (preset.default_api_format as ApiFormat) || "auto";
  const defaultAddress = preset.base_urls?.[format] || preset.base_url || "";
  const full = connection.endpoint_mode === "full";
  const used = !!existing && (savedMaterials.length > 0 || providerUsage(draft, source) > 0);
  const input = { ...providerProbeInput(source, defaultAddress), api_format: format };
  const languageOverride = connection.service_overrides?.llm;
  if (languageModel && languageOverride?.enabled && languageOverride.base_url) input.base_url = languageOverride.base_url;

  function change(field: string, value: unknown) {
    setError("");
    if (existing) {
      mutateCatalog(next => {
        updateProvider(next, existing.ref, field, value);
        if (managed && field === "name") updateProvider(next, existing.ref, "user_name", value);
      });
      return;
    }
    setDirty(true);
    setEntry(previous => {
      const updated = { ...previous, [field]: value };
      if (field === "auth_mode" && value !== "custom") delete updated.auth_header;
      if (!["name", "discovery", "service_overrides", "model_services", "material_models"].includes(field)) delete updated.discovery;
      return updated;
    });
  }

  function changePreset() {
    if (!dirty || window.confirm(zh ? "更换预设会清空本次填写的内容，继续吗？" : translate("Discard these edits and choose another preset?"))) onBack();
  }

  function changeAddress(value: string) {
    const address = value.trim();
    if (existing && (custom || full || address || preset.requires_base_url) && !validAddress(address)) {
      setInvalidAddress(value);
      return;
    }
    setInvalidAddress(undefined);
    change("base_url", address);
  }

  function changeHeaders(value: string) {
    if (!existing) return change("extra_headers", value);
    const headers = parseHeaders(value);
    if (!headers) return setInvalidHeaders(value);
    setInvalidHeaders(undefined);
    change("extra_headers", headers);
  }

  function changeOverrides(overrides: ProviderServiceOverrides) {
    for (const [key, item] of Object.entries(overrides)) {
      const previous = connection.service_overrides?.[key as keyof ProviderServiceOverrides];
      if (item?.base_url && item.base_url !== previous?.base_url && !validAddress(item.base_url)) {
        setError(addressError);
        return;
      }
    }
    change("service_overrides", overrides);
  }

  function selectModels(ids: string[]) {
    const discovery = connection.discovery;
    if (!discovery) return;
    change("discovery", { ...discovery, selected_model_ids: ids, service_model_ids: undefined });
    enableMaterials(ids.flatMap(id => servicesForModel(source, id)));
  }

  function enableMaterials(services: string[]) {
    const overrides = { ...connection.service_overrides };
    let changed = false;
    for (const service of ["ocr", "rerank"] as const) {
      if (overrides[service] || !services.includes(service)) continue;
      overrides[service] = { enabled: true };
      changed = true;
    }
    if (changed) change("service_overrides", overrides);
  }

  const changeTypes: TypeChange = (id, services, previous) => {
    const next = { ...connection.model_services };
    if (previous && previous.id !== id && next[previous.id]) {
      const others = next[previous.id].filter(service => service !== previous.service);
      if (others.length) next[previous.id] = others;
      else delete next[previous.id];
    }
    if (services?.length) next[id] = services;
    else delete next[id];
    change("model_services", next);
    if (services?.length) enableMaterials(services);
  };

  function validModels() {
    const saved = languageModels(draft, true).filter(item => item.channelId === source.id);
    const models = [...saved.map(item => item.model), ...newModels];
    if (models.some(row => !row.model.trim())) {
      setError(zh ? "请填写模型 ID。" : translate("Enter a model ID."));
      return false;
    }
    if (new Set(models.map(row => row.model.trim())).size !== models.length) {
      setError(zh ? "请移除重复的模型 ID。" : translate("Remove duplicate model IDs."));
      return false;
    }
    if (models.some(row => !validContext(row.context_window))) {
      setError(zh ? "上下文长度须为正整数。" : translate("Enter a positive context length."));
      return false;
    }
    return true;
  }

  function add() {
    const url = entry.base_url.trim();
    if (!entry.name.trim()) return setError(zh ? "请填写提供方名称。" : translate("Enter a provider name."));
    if ((custom || full || url || preset.requires_base_url) && !validAddress(url)) return setError(addressError);
    if (entry.auth_mode === "custom" && !entry.auth_header?.trim()) {
      return setError(zh ? "请填写认证请求头名称。" : translate("Enter the authentication header name."));
    }
    const next = { ...entry, name: entry.name.trim(), base_url: url, api_key: entry.api_key.trim() };
    if (typeof next.extra_headers === "string") {
      const value = parseHeaders(next.extra_headers);
      if (!value) return setError(headersError);
      next.extra_headers = value;
    }
    if (!validModels()) return;
    onCreate({ entry: next, models: newModels, defaultId: modelDraft.defaultId, profiles });
  }

  function remove() {
    if (!existing || managed || used || !window.confirm(t("Remove this provider?"))) return;
    mutateCatalog(next => {
      for (const service of PROVIDER_SERVICES) {
        const bucket = next.services[service];
        bucket.profiles = bucket.profiles.filter(profile => !profile.provider_only || !profile.provider_ref ||
          modelProvider(next, service, profile)?.id !== existing.id);
      }
      stageRegistryAction(next, { kind: "provider", ref: existing.ref, delete: true });
    });
    onCancel();
  }

  const activeProvider = !location || (location.target.key === "connections" &&
    new URLSearchParams(location.sections.connections?.search).get("provider") === source.id);
  const footer = existing && activeProvider && <footer className={styles.links} aria-label={zh ? "提供方操作" : translate("Provider actions")}>
    <SettingsSaveStatus provider
      beforeSave={<Tooltip label={used ? t("Change or remove the models using this provider first.") : t("Remove provider")} side="top">
        <button className={styles.removeProvider} type="button" disabled={busy || used || managed} onClick={remove}>
          <Trash2 size={14} />{t("Remove provider")}
        </button>
      </Tooltip>} />
  </footer>;

  return <section className={styles.setup} aria-label={existing ? t("Provider settings") : t("Add provider")}>
    <button type="button" className="dt-preferences-back" onClick={existing ? onCancel : changePreset}>
      <ArrowLeft size={16} />{existing ? (zh ? "返回提供方列表" : translate("Back to providers")) : (zh ? "返回选择预设" : translate("Back to presets"))}
    </button>
    <SettingsPageHeader title={existing ? t("Provider settings") : t("Add provider")} />
    <div className={styles.form}>
      <div className={styles.selected}>
        <ProviderMark vendor={preset.value} />
        <span className={styles.identity}>
          <small>{zh ? "提供方类型" : translate("Provider type")}</small>
          <span className={styles.providerTitle}>
            <strong>{title}</strong>
            {consoleUrl && <a href={consoleUrl} target="_blank" rel="noopener noreferrer" className={styles.consoleLink}
              aria-label={zh ? `${title} 官方 API 配置` : translate("{{title}} API settings", { title })}>
              <span>{consoleUrl}</span><ExternalLink size={13} aria-hidden />
            </a>}
          </span>
        </span>
        {!existing && <button className={registryButton} type="button" onClick={changePreset}>
          <RefreshCw size={14} />{zh ? "更换" : translate("Change")}
        </button>}
      </div>
      <div className={styles.fields}>
        <RegistryField label={t("settings.providerServices.name")} value={connection.name} onChange={name => change("name", name)}
          placeholder={zh ? "例如，我的中转站" : translate("My gateway")} />
        {!managed && languageModel && (custom || preset.api_formats?.length !== 0) &&
          <ProviderProtocol value={format} formats={custom ? undefined : preset.api_formats}
            onChange={value => change("api_format", value)} />}
      </div>
      {managed ? <CodexOAuthCard /> : <>
        {source.provider === "codebuddy" && <CodeBuddyAuthCard />}
        <div className={styles.address}>
          <RegistryField label={t("Provider URL")} value={invalidAddress ?? connection.base_url}
            commitOnBlur={!!existing} onChange={changeAddress}
            placeholder={full ? "https://relay.example/v1/responses" : defaultAddress || "https://relay.example/v1"} />
          {invalidAddress !== undefined && <p role="alert" className={styles.error}>{addressError}</p>}
          {languageModel && <label className={styles.inline}>
            <input type="checkbox" checked={full} onChange={e => change("endpoint_mode", e.target.checked ? "full" : "base")} />
            {zh ? "使用完整接口地址" : translate("Use the full endpoint URL")}
          </label>}
        </div>
        {preset.requires_api_key !== false && (Array.isArray(connection.api_key) ?
          connection.api_key.map((key, index) => <RegistryField key={index} type="password"
            label={t("API key {{number}}", { number: index + 1 })} value={key} onChange={value => {
              const keys = [...connection.api_key];
              keys[index] = value;
              change("api_key", keys);
            }} />) :
          <div className={styles.secret}>
            <RegistryField label={t(source.provider === "volcengine_speech" && connection.app_id ? "Speech access token" : "API key")}
              type={showKey ? "text" : "password"} commitOnBlur={!!existing}
              value={connection.api_key} onChange={key => change("api_key", key)} placeholder={zh ? "输入该渠道的 API Key" : translate("Enter the channel API key")} />
            {!!connection.api_key && connection.api_key !== "***" && <button type="button"
              aria-label={showKey ? (zh ? "隐藏密钥" : translate("Hide key")) : (zh ? "显示密钥" : translate("Show key"))}
              onClick={() => setShowKey(value => !value)}>{showKey ? <EyeOff size={17} /> : <Eye size={17} />}</button>}
          </div>)}
        {source.provider === "volcengine_speech" && <RegistryField label={t("Speech App ID (legacy console only)")}
          value={connection.app_id ?? ""} onChange={value => change("app_id", value)} />}
        <details className={`dt-preferences-advanced ${styles.advanced}`}>
          <summary><ChevronDown size={16} />{zh ? "认证方式和附加请求头" : translate("Authentication and extra headers")}</summary>
          {languageModel && <ChannelRouting connection={connection} hideEndpoint change={change} />}
          {source.provider !== "volcengine_speech" && <RegistryField label={t("API version")}
            value={connection.api_version || ""} onChange={value => change("api_version", value)} />}
          <RegistryField label={t("Extra headers (JSON)")} value={invalidHeaders ?? stringifyExtraHeaders(connection.extra_headers)}
            commitOnBlur={!!existing} onChange={changeHeaders} placeholder={'{"X-Project":"classroom"}'} />
          {invalidHeaders !== undefined && <p role="alert" className={styles.error}>{headersError}</p>}
          {supported("search") && <RegistryField label={t("Proxy")} value={connection.proxy || ""}
            onChange={value => change("proxy", value)} />}
        </details>
        <div className={styles.modelSection}>
          {(languageModel || !supported("search")) && invalidHeaders === undefined && invalidAddress === undefined &&
            <RegistryProbe input={input} listing discovery={connection.discovery}
            showCapabilities={false} onResult={result => {
              const selected = connection.discovery?.selected_model_ids ?? Array.from(configuredIds());
              const available = new Set(result.models?.map(item => item.id));
              const retained = (ids?: string[]) => result.status === "connected" ? ids?.filter(id => available.has(id)) : ids;
              if (result.status === "connected") change("discovery", { ...result, selected_model_ids: retained(selected) });
            }} />}
          <ChannelModels source={source} creating={!existing} value={modelDraft} allowLanguage={languageModel}
            changeTypes={changeTypes} selectModels={selectModels}
            change={value => { setError(""); setDirty(true); setModelDraft(value); }} />
          <ChannelServiceModels source={source} creating={!existing} profiles={profiles} requested={requested}
            savedMaterials={savedMaterials}
            updateProfiles={value => { setDirty(true); setProfiles(value); }}
            changeMaterials={value => change("material_models", value)}
            changeOverrides={changeOverrides}
            selectModels={selectModels} changeTypes={changeTypes} />
        </div>
        <ProviderServices source={source} onChange={changeOverrides}
          onSelectModels={ids => change("discovery", { ...connection.discovery, service_model_ids: ids })} />
      </>}
      {error && <p role="alert" className={styles.error}>{error}</p>}
      {existing ? (actionHost ? createPortal(footer, actionHost) : footer) : <footer className={styles.actions}>
        <button type="button" className={registryButton} onClick={onCancel}>{t("Cancel")}</button>
        <button type="button" className={registryPrimary} onClick={() => add()} disabled={busy}>
          <Plus size={16} />{zh ? "添加" : translate("Add")}
        </button>
      </footer>}
    </div>
  </section>;
}
