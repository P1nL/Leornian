"use client";

import { translate } from "@/i18n/label";
import { useId, useRef, useState } from "react";
import { ArrowLeft, Check, Pencil, Plus, Plug, Power } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useSettingsLocation, useSettingsSectionAddress } from "@/leornian/settings-location";
import { SlidingPane } from "@/leornian/SlidingPane";
import { checkedModels, modelIsAvailable, modelIsChecked } from "@/leornian/model-services";
import type { MaterialConfig } from "@/leornian/material-setup";
import { useCourseRead } from "@/leornian/useCourseRead";
import { formatConfiguredProviderName } from "@/lib/provider-branding";
import {
  PROVIDER_SERVICES, REGISTRY_SERVICES, modelProviderRef, providerIdentity, providerAdapter, providerRegistry, providerServiceSupport,
  SERVICE_TITLES, updateProvider, type ProviderSource,
} from "@/lib/provider-registry";
import { addLanguageModel, languageModels } from "./ChannelSettings";
import { CodexOAuthCard } from "./CodexOAuthCard";
import { AddProviderPanel, displayHost, ProviderMark, ProviderSearch, type Preset } from "./ProviderPresets";
import { ProviderSetup, type ChannelInput } from "./ProviderSetup";
import { registryButton, registryPrimary } from "./RegistryControls";
import { SettingsPageHeader } from "./shared";
import styles from "./ProviderManager.module.css";

type Choice = ReturnType<typeof languageModels>[number];

function ProviderRow({ source, active, address, count, onEdit, onToggle }: {
  source: ProviderSource; active?: Choice; address: string; count: number;
  onEdit: () => void; onToggle: () => void;
}) {
  const { t, i18n } = useTranslation();
  const language = i18n?.resolvedLanguage || i18n?.language || "en";
  const zh = language.startsWith("zh");
  const { catalog, applying, saving, connectionTargets, providers } = useSettings();
  const nameId = useId();
  const enabled = source.source.models_enabled !== false;
  const saved = catalog.services.llm;
  const pending = active && (saved.active_profile_id !== active.selection.profile_id ||
    saved.active_model_id !== active.selection.model_id);
  const name = formatConfiguredProviderName(source.provider, source.name, language);
  const services = PROVIDER_SERVICES.filter(service =>
    providerServiceSupport(source, service, connectionTargets, providers).enabled);
  const status = pending ? (zh ? "待保存" : translate("Pending save")) : (zh ? "默认模型" : translate("Default"));
  const current = active && modelIsAvailable(source, active.upstream);
  return <article className={styles.row} data-active={Boolean(current)}>
    <button type="button" className={styles.account} onClick={onEdit}>
      <ProviderMark vendor={source.provider} />
      <span className={styles.identity}>
        <span className={styles.accountName}>
          <strong id={nameId}>{name}</strong>
          {current && <small>{status} · {active.name}</small>}
        </span>
        <small>{displayHost(address) || services.map(service => t(SERVICE_TITLES[service])).join(" · ")}
          {count > 0 && <span> · {t("{{count}} configured models", { count })}</span>}
        </small>
      </span>
    </button>
    <div className={styles.rowControls}>
      <Tooltip label={enabled ? (zh ? "停用" : translate("Disable")) : (zh ? "启用" : translate("Enable"))}>
      <button type="button" className={styles.enableProvider} aria-pressed={enabled}
        aria-describedby={nameId}
        disabled={applying || saving} onClick={onToggle}>
        {enabled ? <Check size={15} /> : <Power size={15} />}
        {enabled ? (zh ? "已启用" : translate("Enabled")) : (zh ? "启用" : translate("Enable"))}
      </button></Tooltip>
      <Tooltip label={zh ? "编辑" : translate("Edit")}>
      <button type="button" className={styles.icon} onClick={onEdit}
        aria-label={zh ? "编辑提供方" : translate("Edit provider")} aria-describedby={nameId}>
        <Pencil size={16} aria-hidden />
      </button></Tooltip>
    </div>
  </article>;
}

export function ProviderManager({ options }: { options: Preset[] }) {
  const { t, i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const { draft, mutateCatalog, applying, saving, providers, connectionTargets } = useSettings();
  const { data: materialConfig } = useCourseRead<MaterialConfig>("/v1/model-configuration");
  const location = useSettingsSectionAddress();
  const navigation = useSettingsLocation();
  const [query, setQuery] = useState("");
  const [fallbackSearch, setFallbackSearch] = useState(() =>
    typeof window === "undefined" ? "" : window.location.search);
  const params = new URLSearchParams(location?.search ?? fallbackSearch);
  const sources = providerRegistry(draft);
  const selected = sources.find(item => item.id === params.get("provider"));
  const adding = params.get("add") === "1";
  const choices = options.filter(option => option.status !== "legacy");
  const preset = adding && choices.find(option => option.value === params.get("preset"));
  const root = useRef<HTMLDivElement>(null);
  const page = adding ? (preset ? preset.value : "presets") : selected?.id || "providers";
  const models = languageModels(draft);
  const llm = draft.services.llm;
  const active = models.find(item => item.selection.profile_id === llm.active_profile_id &&
    item.selection.model_id === llm.active_model_id);

  function navigate(provider?: string, add = false, vendor?: string) {
    const next = new URLSearchParams(params);
    for (const key of ["add", "provider", "preset", "courseService"]) next.delete(key);
    if (provider) next.set("provider", provider);
    if (add) next.set("add", "1");
    if (vendor) next.set("preset", vendor);
    const search = next.toString();
    if (location) location.replaceSearch(search);
    else {
      setFallbackSearch(search);
      window.history.replaceState(null, "", `${window.location.pathname}${search ? `?${search}` : ""}`);
    }
    const scroll = root.current?.closest("[data-settings-scroll]");
    if (scroll && scroll.scrollTop > 0) scroll.scrollTop = 0;
  }
  function create({ entry, models: additions, defaultId, profiles }: ChannelInput) {
    const id = `connection:${entry.id}`;
    mutateCatalog(next => {
      (next.connections ??= []).push(entry);
      for (const { service, profile } of profiles) {
        next.services[service].profiles.push({ ...profile, name: entry.name });
      }
      if (additions.length) {
        const source = providerRegistry(next).find(item => item.id === id)!;
        const ref = providerAdapter(source, "llm", connectionTargets, providers);
        for (const model of additions) {
          addLanguageModel(next, ref, entry.name, model, defaultId === model.id);
        }
      }
    });
    setQuery("");
    navigate();
  }
  const close = () => navigate();
  const choosePreset = () => navigate(undefined, true);
  const back = <button type="button" className="dt-preferences-back" onClick={close}>
    <ArrowLeft size={16} />{zh ? "返回提供方列表" : translate("Back to providers")}
  </button>;
  const existing = adding ? undefined : selected;
  const option = preset || (existing && (options.find(item => item.value === existing.provider) ?? {
    value: existing.provider, label: existing.provider, service: existing.service ?? "llm", services: [],
  }));
  const filter = query.trim().toLowerCase();
  const rows = sources.map(source => {
    const option = options.find(item => item.value === source.provider);
    const address = source.source.service_overrides?.llm?.base_url || source.source.base_url || option?.base_url || "";
    const { discovery, material_models } = source.source;
    const savedMaterials = (materialConfig?.profiles ?? []).filter(model =>
      (model.operation === "ocr" || model.operation === "rerank") && model.enabled && model.allow_private_material &&
      materialConfig?.connections.some(connection => connection.id === model.connection_id && !connection.deleted &&
        connection.workspace_provider_id === source.id));
    const names = new Map(checkedModels(discovery).map(item => [item.id, ""]));
    for (const service of REGISTRY_SERVICES) {
      for (const profile of draft.services[service].profiles) {
        for (const model of profile.models) {
          if (providerIdentity(modelProviderRef(service, profile, model)) === source.id && modelIsChecked(discovery, model.model)) {
            names.set(model.model, model.name);
          }
        }
      }
    }
    for (const row of [...savedMaterials, ...(material_models ?? [])]) {
      if (modelIsChecked(discovery, row.model)) names.set(row.model, "label" in row ? row.label : row.name);
    }
    return { source, address, names, savedMaterials };
  });
  const matches = rows.filter(({ source, address, names }) =>
    [source.name, source.provider, displayHost(address), ...names.keys(), ...names.values()]
      .join(" ").toLowerCase().includes(filter));

  return <div ref={root} className={styles.manager}>
    <SlidingPane paneKey={page} order={preset ? 2 : adding || selected ? 1 : 0}>
      {option ? option.value === "openai_codex" && !existing ? <>{back}<CodexOAuthCard /></> :
        <ProviderSetup key={existing?.id ?? option.value} preset={option} existing={existing} onBack={choosePreset} onCancel={close}
          savedMaterials={rows.find(row => row.source.id === existing?.id)?.savedMaterials}
          onCreate={create} busy={applying || saving} />
        : adding ? <>
          {back}
          <SettingsPageHeader title={t("Add provider")} />
          <AddProviderPanel options={choices} initialService={params.get("service") || ""} onVendor={vendor => navigate(undefined, true, vendor)} />
        </> : <>
          {navigation && <button type="button" className="dt-preferences-back"
            onClick={() => navigation.navigate("/settings/services")}>
            <ArrowLeft size={16} />{zh ? "模型与服务" : translate("Models & services")}
          </button>}
          <SettingsPageHeader title={t("Providers")} actions={
            <button className={registryPrimary} type="button" onClick={choosePreset}>
              <Plus size={17} />{t("Add provider")}
            </button>
          } />
          {sources.length > 0 && <ProviderSearch label={t("Find provider")} query={query} onChange={setQuery}
            placeholder={zh ? "搜索名称、模型或地址" : translate("Search by name, model or host")} />}
          <div className={styles.list}>
            {matches.map(({ source, address, names }) => <ProviderRow key={source.id}
              source={source} address={address} count={names.size}
              active={active?.channelId === source.id ? active : undefined}
              onEdit={() => navigate(source.id)}
              onToggle={() => mutateCatalog(next => updateProvider(next, source.ref, "models_enabled", source.source.models_enabled === false))} />)}
            {!matches.length && <div className={styles.empty}>
              <Plug size={26} />
              {sources.length ? t("No providers match your search.") : t("Add your first provider to start configuring models.")}
              {sources.length === 0 && <button type="button" className={registryButton}
                onClick={() => navigate(undefined, true, "custom")}>{zh ? "配置中转站" : translate("Set up a gateway")}</button>}
            </div>}
          </div>
        </>}
    </SlidingPane>
  </div>;
}
