"use client";

import { translate } from "@/i18n/label";
import { useState } from "react";
import { Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { useSettings } from "@/features/settings/store/SettingsStore";
import type { CatalogModel, CatalogProfile, ProviderServiceOverrides } from "@/lib/model-catalog-types";
import {
  modelProvider, providerAdapter, providerServiceSupport, stageRegistryAction, type ProviderSource,
} from "@/lib/provider-registry";
import { voiceModelOptions } from "@/lib/voice-settings";
import { Expand } from "@/leornian/Expand";
import { vectorDimension, type MaterialConfig } from "@/leornian/material-setup";
import { modelIsChecked, serviceCandidates, servicesForModel } from "@/leornian/model-services";
import { createServiceProfile, type WorkspaceService } from "@/leornian/service-options";
import { ServicePricing } from "@/leornian/ServicePricing";
import { ServiceTest } from "@/leornian/ServiceTest";
import { ModelIdInput } from "./ChannelModelRow";
import EmbeddingModelUsage from "./EmbeddingModelUsage";
import { ModelServiceTypes, serviceLabel, type TypeChange } from "./ModelServiceTypes";
import { ModelParameters } from "./ModelsWorkspace";
import { RegistryField, RegistryModelIdField } from "./RegistryControls";
import { VoiceDiscoveryField } from "./VoiceDiscoveryField";
import { VoiceModelFields } from "./VoiceModelFields";
import { selectClass } from "./shared";
import styles from "./ProviderManager.module.css";

const services = ["ocr", "embedding", "rerank", "search", "stt", "tts", "imagegen", "videogen"] as const;
type Service = typeof services[number];
type Material = NonNullable<ProviderSource["source"]["material_models"]>[number];
export type DraftProfile = { service: WorkspaceService; profile: CatalogProfile };
type Props = {
  source: ProviderSource;
  creating: boolean;
  requested: string;
  profiles: DraftProfile[];
  savedMaterials: MaterialConfig["profiles"];
  updateProfiles: (next: DraftProfile[]) => void;
  changeMaterials: (models: Material[]) => void;
  changeTypes: TypeChange;
  changeOverrides: (overrides: ProviderServiceOverrides) => void;
  selectModels: (ids: string[]) => void;
};
type Row = { id: string; profile?: CatalogProfile; model?: CatalogModel; material?: Material; courseLabel?: string };

function materialProtocol(service: "ocr" | "rerank") {
  return service === "rerank" ? ["dashscope", "cohere_v2"]
    : ["dashscope", "chat_completions", "openai_responses", "anthropic", "azure_openai"];
}

export function ChannelServiceModels(props: Props) {
  const { source, requested, changeOverrides } = props;
  const { providers, connectionTargets } = useSettings();
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const overrides = source.source.service_overrides ?? {};
  const search = providerServiceSupport(source, "search", connectionTargets, providers).enabled;
  return <>
    {services.map(service => {
      if (overrides[service]?.enabled === false || (service === "search" && !search)) return null;
      return <ServiceGroup key={service} {...props} service={service} />;
    })}
    <div className="flex flex-wrap gap-2">
      <select className={`${selectClass} max-w-56`} value="" aria-label={zh ? "添加其他服务" : translate("Add another service")}
        onChange={event => {
          const service = event.target.value as Service;
          const current = overrides[service];
          const binding = service === "search" && !search ? current?.binding ||
            providers.search?.find(option => option.value !== "none" && option.status !== "deprecated")?.value : undefined;
          changeOverrides({ ...overrides, [service]: { ...current, enabled: true, ...(binding && { binding }) } });
        }}>
        <option value="" disabled>{zh ? "＋ 添加其他服务" : translate("+ Add another service")}</option>
        {services.filter(service => !overrides[service]?.enabled && service !== requested &&
          (service !== "search" || (!search && providers.search?.some(option => option.value !== "none" && option.status !== "deprecated"))))
          .map(service => <option value={service} key={service}>{serviceLabel(service, zh)}</option>)}
      </select>
    </div>
  </>;
}

function ServiceGroup({ source, service, requested, creating, profiles, savedMaterials, updateProfiles, changeMaterials,
  changeOverrides, changeTypes, selectModels }: Props & { service: Service }) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const { draft, mutateCatalog, providers, connectionTargets } = useSettings();
  const [adding, setAdding] = useState(false);
  const [expanded, setExpanded] = useState<string>();
  const settings = source.source.service_overrides?.[service];
  const listed = serviceCandidates(source, service);
  const materials = source.source.material_models ?? [];
  const discovery = source.source.discovery;
  const rows: Row[] = [];
  const catalogService = service === "ocr" || service === "rerank" ? undefined : service;
  if (!catalogService) {
    for (const material of materials) {
      if (material.service === service) rows.push({ id: material.model, material });
    }
    for (const saved of savedMaterials) {
      if (saved.operation !== service) continue;
      const row = rows.find(item => item.id === saved.model);
      if (row) row.courseLabel = saved.label;
      else rows.push({ id: saved.model, courseLabel: saved.label });
    }
  } else {
    const bucket = creating ? profiles.filter(row => row.service === service).map(row => row.profile)
      : draft.services[catalogService].profiles;
    for (const profile of bucket) {
      if (service === "search" && profile.provider_only && !profile.provider_ref) continue;
      for (const model of service === "search" ? [undefined] : profile.models) {
        if (!creating && modelProvider(draft, catalogService, profile, model)?.id !== source.id) continue;
        rows.push({ id: model?.model ?? "", profile, model });
      }
    }
  }
  const checked = new Set(listed);
  const visible: Row[] = listed.map(id => rows.find(item => item.id === id) ?? { id });
  visible.push(...rows.filter(row => !checked.has(row.id) && modelIsChecked(discovery, row.id) &&
    source.source.model_services?.[row.id]?.includes(service) !== false));
  const primary = source.service ?? ("source_service" in source.source ? source.source.source_service : undefined);
  if (!visible.length && service !== "search" && !settings?.enabled && requested !== service && primary !== service) return null;
  if (!visible.length || adding) visible.push({ id: "" });
  const title = serviceLabel(service, zh);
  const adapter = catalogService && providerAdapter(source, catalogService, connectionTargets, providers);
  const binding = adapter?.binding ?? source.provider;
  const voiceOptions = (service === "stt" || service === "tts")
    ? providers[service]?.find(option => option.value === binding)?.voice_options : undefined;

  function override(patch: { binding?: string; base_url?: string }) {
    changeOverrides({ ...source.source.service_overrides, [service]: { ...settings, enabled: true, ...patch } });
  }

  function edit(row: Row, id: string, fields: Partial<CatalogModel> = {}, search: Partial<CatalogProfile> = {}) {
    if (!id && service !== "search") return;
    if (service === "ocr" || service === "rerank") {
      const material = { service, model: id, name: fields.name ?? (row.material?.name === row.id ? id : row.material?.name || id) } satisfies Material;
      changeMaterials(row.material ? materials.map(item => item === row.material ? material : item) : [...materials, material]);
      if (!settings) override({});
    } else {
      const { profile, model } = row.profile ? { profile: structuredClone(row.profile), model: row.model }
        : createServiceProfile(source, service, id, connectionTargets, providers);
      if (!row.profile) profile.provider_only = true;
      if (service === "search") {
        Object.assign(profile, search);
      } else {
        const target = profile.models.find(item => item.id === model?.id)!;
        if (target.name === target.model) target.name = id;
        target.model = id;
        if (service === "embedding" && (!row.profile || row.id !== id)) {
          target.dimension = vectorDimension({ source, id }, connectionTargets, providers);
          delete target.supported_dimensions;
        }
        if ((service === "tts" || service === "stt") && row.id !== id) {
          const preset = voiceModelOptions(voiceOptions, id);
          if (preset && preset !== voiceOptions?.fallback) {
            if (!preset.languages.some(item => item.id === target.language)) delete target.language;
            if (!preset.voices.some(item => item.id === target.voice)) delete target.voice;
            if (!preset.formats.includes(target.response_format ?? "")) target.response_format = preset.formats[0];
            if (!preset.speed) delete target.speed;
            if (!preset.instructions) delete target.instructions;
          }
        }
        Object.assign(target, fields);
      }
      if (creating) {
        updateProfiles(row.profile ? profiles.map(item => item.profile.id === profile.id ? { service, profile } : item)
          : [...profiles, { service, profile }]);
      } else mutateCatalog(next => {
        const bucket = next.services[service].profiles;
        const index = bucket.findIndex(item => item.id === profile.id);
        if (index === -1) bucket.push(profile);
        else bucket[index] = profile;
      });
    }
    if (id && row.id !== id) {
      const kinds = source.source.model_services?.[id] ??
        (discovery?.models.some(item => item.id === id) ? servicesForModel(source, id) : []);
      changeTypes(id, [...new Set([...kinds, service])], { id: row.id, service });
      if (!modelIsChecked(discovery, id)) selectModels([...(discovery?.selected_model_ids ?? []), id]);
    }
    if (adding && !row.id) setAdding(false);
  }

  function remove(row: Row) {
    if (row.material) changeMaterials(materials.filter(item => item !== row.material));
    else if (row.profile && catalogService) {
      if (creating) updateProfiles(profiles.filter(item => item.profile.id !== row.profile!.id));
      else mutateCatalog(next => stageRegistryAction(next, {
        kind: "model", service: catalogService, profile_id: row.profile!.id, model_id: row.model?.id, delete: true,
      }));
    }
    if (row.id) {
      const remaining = servicesForModel(source, row.id).filter(kind => kind !== service);
      changeTypes(row.id, remaining.length ? remaining : undefined);
      if (!remaining.length && discovery?.selected_model_ids?.includes(row.id)) {
        selectModels(discovery.selected_model_ids.filter(id => id !== row.id));
      }
    } else setAdding(false);
    setExpanded(undefined);
  }

  function renderRow(row: Row, index: number) {
    const { profile, model, material, id } = row;
    const key = service === "search" ? "search" : id;
    const active = !!profile && !!catalogService && draft.services[catalogService].active_profile_id === profile.id &&
      (!model || draft.services[catalogService].active_model_id === model.id);
    const managed = !!(profile?.managed_by || profile?.read_only || model?.managed_by);
    const label = id || title;
    const name = model?.name ?? material?.name ?? row.courseLabel ?? (service === "search" ? profile?.display_name : "");
    const preset = voiceModelOptions(voiceOptions, id);
    const update = (field: keyof CatalogModel, value: unknown) => edit(row, id, { [field]: value });
    const open = expanded === key;
    const otherIds = new Set(rows.filter(item => item !== row).map(item => item.id));
    const usable = service === "search" || !!id;
    const configTitle = zh ? `配置 ${label}` : translate("Configure {{name}}", { name: label });
    return <div key={key} className={styles.channelItem}>
      <div className={`${styles.channelRow} ${styles.serviceRow}`}>
        {service === "search" ? <label className="block min-w-0 space-y-1.5 font-medium">
          <span>{zh ? "搜索引擎" : translate("Search engine")}</span>
          <select className={selectClass} value={binding} disabled={managed} onChange={event => {
            const value = event.target.value;
            override({ binding: value });
            edit(row, "", {}, { provider: value, binding: value, provider_ref: { ...adapter!, binding: value } });
          }}>
            {providers.search?.filter(option => option.value !== "none" && option.status !== "deprecated")
              .map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        </label> : <ModelIdInput value={id} otherIds={otherIds} options={listed} disabled={managed || !!row.courseLabel}
          onChange={value => edit(row, value)} />}
        <RegistryField label={service === "search" ? (zh ? "引擎别名" : translate("Engine alias")) : (zh ? "模型别名" : translate("Model alias"))}
          disabled={!usable || managed} value={name === id ? "" : name || ""} placeholder={id || source.name}
          onChange={value => service === "search" ? edit(row, "", {}, { display_name: value }) : update("name", value)} />
        {service === "search" ? <RegistryField label={t("Maximum results")} type="number"
          value={String(profile?.max_results ?? 5)} commitOnBlur disabled={managed}
          onChange={value => edit(row, "", {}, { max_results: Math.max(1, Math.min(10, Math.round(Number(value)) || 5)) })} />
          : (service === "ocr" || service === "rerank") ? <label className="block min-w-0 space-y-1.5 font-medium">
            <span>{zh ? "服务接口协议" : translate("Service protocol")}</span>
            <select className={selectClass} value={settings?.binding || ""} onChange={event => override({ binding: event.target.value })}>
              <option value="">{t("Auto")}</option>
              {materialProtocol(service).map(item => <option key={item} value={item}>{item}</option>)}
            </select>
          </label> : service === "embedding" ? <DimensionField value={vectorDimension({ source, model, id }, connectionTargets, providers)}
            disabled={managed || !id}
            onChange={value => update("dimension", value)} />
          : service === "tts" || service === "stt" ? <RegistryModelIdField label={t(service === "tts" ? "Voice" : "Speech language")}
            options={(service === "tts" ? preset?.voices : preset?.languages)?.map(item => item.id) ?? []}
            value={(service === "tts" ? model?.voice : model?.language) || ""} disabled={managed || !id}
            placeholder={t("Default")} onChange={value => update(service === "tts" ? "voice" : "language", value)} />
          : <RegistryField label={t(service === "imagegen" ? "Image size" : "Resolution")}
            disabled={!id || managed} value={(service === "imagegen" ? model?.size : model?.resolution) || ""}
            placeholder={t("Default")} onChange={value => update(service === "imagegen" ? "size" : "resolution", value)} />}
        <div className={styles.modelButtons}>
          {usable && <Tooltip label={configTitle}>
            <button type="button" data-action="settings" className={styles.icon} aria-label={configTitle}
            aria-expanded={open} onClick={() => {
              if (!profile && catalogService) {
                edit(row, id);
                setExpanded(id || "search");
              } else setExpanded(open ? undefined : key);
            }}><SlidersHorizontal size={16} /></button></Tooltip>}
          {(id || adding || profile) && <Tooltip label={row.courseLabel
              ? (zh ? "已授权的资料模型可在模型与服务中管理" : translate("Manage authorized material models in Models & services"))
              : active ? (zh ? "请先调整服务分配" : translate("Reassign the service first")) : t("Remove model")}>
            <button type="button" className={styles.icon} data-action="remove" disabled={managed || active || !!row.courseLabel}
              aria-label={`${t("Remove model")} ${label}`} onClick={() => remove(row)}><Trash2 size={16} /></button></Tooltip>}
          {service !== "search" && index === visible.length - 1 && !!id && <button type="button" className={styles.icon}
            data-action="add" aria-label={zh ? `新增${title}` : translate("Add {{title}}", { title })} onClick={() => setAdding(true)}><Plus size={17} /></button>}
        </div>
      </div>
      <Expand open={open} className="space-y-4 pt-4">
        {id && <ModelServiceTypes source={source} model={id} service={service} onChange={changeTypes} />}
        {service === "embedding" && profile && model && !creating && !profile.provider_only &&
          <EmbeddingModelUsage profileId={profile.id} modelId={model.id} />}
        {profile && model && service === "tts" && !creating && <VoiceDiscoveryField profileId={profile.id} modelId={model.id}
          value={model.voice || ""} update={value => update("voice", value)} disabled={managed} />}
        {model && (service === "tts" || service === "stt") ?
          <VoiceModelFields embedded service={service} provider={binding} model={model} options={voiceOptions} preset={preset}
            update={update} disabled={managed} />
          : model && catalogService && <ModelParameters embedded binding={binding} service={catalogService} model={model}
            update={update} managed={managed} />}
        {!creating && <>
          <ServicePricing source={source} service={service} model={id} />
          <ServiceTest source={source} service={service} profile={profile} model={model}
            materialModel={catalogService ? undefined : id} />
        </>}
      </Expand>
    </div>;
  }
  return <section className="min-w-0 space-y-3 text-[13px]" aria-label={title}>
    <h4 className="font-medium">{title}</h4>
    {visible.map(renderRow)}
  </section>;
}

function DimensionField({ value, disabled, onChange }: { value: string; disabled: boolean; onChange: (value: string) => void }) {
  const { i18n, t } = useTranslation();
  const [error, setError] = useState(false);
  return <div>
    <RegistryField label={t("Dimensions")} type="number" value={value} disabled={disabled} commitOnBlur onChange={next => {
      const valid = /^\d+$/.test(next) && Number(next) >= 1 && Number(next) <= 16384;
      setError(!valid);
      if (valid) onChange(next);
    }} />
    {error && <p role="alert" className={styles.error}>{i18n.language.startsWith("zh") ?
      "向量维度须为 1 到 16384 之间的整数。" : translate("Enter an integer from 1 to 16384.")}</p>}
  </div>;
}
