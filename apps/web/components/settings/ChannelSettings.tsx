"use client";

import { translate } from "@/i18n/label";
import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import type { Catalog, CatalogConnection, CatalogModel, CatalogProfile, Discovery, ProviderRef } from "@/lib/model-catalog-types";
import { flattenModels, modelProvider, providerAdapter, stageRegistryAction, type ProviderSource } from "@/lib/provider-registry";
import { randomUuid } from "@/lib/random-uuid";
import { useSettingsSectionAddress } from "@/leornian/settings-location";
import { modelIsChecked, serviceCandidates, servicesForModel, type ModelService } from "@/leornian/model-services";
import { ModelServiceTypes, modelTypes, serviceLabel, type TypeChange } from "./ModelServiceTypes";
import { ChannelModelRow } from "./ChannelModelRow";
import { RegistryField } from "./RegistryControls";
import { inputClass, selectClass } from "./shared";
import styles from "./ProviderManager.module.css";

export function languageModels(catalog: Catalog, includeIncomplete = false) {
  return flattenModels(catalog, ["llm"]).flatMap(row => {
    const { profile, model } = row;
    if (!model || (!includeIncomplete && !model.model.trim())) return [];
    const channel = modelProvider(catalog, "llm", profile, model);
    if (!channel || channel.source.service_overrides?.llm?.enabled === false ||
      (!includeIncomplete && channel.source.model_services?.[model.model]?.includes("llm") === false)) return [];
    const name = model.name && model.name !== model.model ? `${model.name} (${model.model})` : model.model;
    return [{
      row, model,
      key: JSON.stringify([profile.id, model.id]),
      label: `${channel.name} · ${name}`,
      name,
      upstream: model.model,
      channelId: channel.id,
      selection: { profile_id: profile.id, model_id: model.id },
    }];
  });
}

export function listedLanguageModels(source: ProviderSource) {
  return serviceCandidates(source, "llm");
}

export function newLanguageSelection() {
  return { profile_id: `llm-profile-${randomUuid()}`, model_id: `llm-model-${randomUuid()}` };
}

export function addLanguageModel(next: Catalog, ref: ProviderRef, providerName: string,
  entry: Pick<CatalogModel, "model" | "name" | "context_window" | "reasoning_effort">,
  makeDefault: boolean, selection = newLanguageSelection()) {
  const { profile_id: profileId, model_id: id } = selection;
  const service = next.services.llm;
  const profile: CatalogProfile = {
    id: profileId, name: providerName, binding: ref.binding || "custom", provider_ref: ref,
    api_key: "", base_url: "", api_version: "",
    models: [{ id, model: entry.model.trim(), name: entry.name.trim() || entry.model.trim(), provider_ref: ref,
      ...(entry.context_window ? { context_window: entry.context_window, context_window_source: "manual" } : {}),
      ...(entry.reasoning_effort ? { reasoning_effort: entry.reasoning_effort } : {}) }],
  };
  service.profiles.push(profile);
  const provider = modelProvider(next, "llm", profile)?.source;
  const discovery = provider?.discovery;
  const model = profile.models[0].model;
  if (provider && discovery?.selected_model_ids && !modelIsChecked(discovery, model)) {
    provider.discovery = { ...discovery, selected_model_ids: [...discovery.selected_model_ids, model] };
  }
  if (makeDefault || !service.active_model_id) {
    stageRegistryAction(next, { kind: "default", service: "llm", profile_id: profileId, model_id: id });
  }
}

export type ModelDraft = { rows: CatalogModel[]; defaultId: string };

function emptyModel(model = ""): CatalogModel {
  return { id: randomUuid(), name: "", model };
}

function AvailableModels({ source, discovery, onChange, changeTypes }: {
  source: ProviderSource; discovery: Discovery; onChange: (ids: string[]) => void; changeTypes: TypeChange;
}) {
  const { t, i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const [editing, setEditing] = useState("");
  const selected = new Set(discovery.selected_model_ids);
  const candidates = new Map<string, ModelService[]>();
  for (const item of discovery.models) {
    const id = item.id.trim();
    if (id) candidates.set(id, servicesForModel(source, id));
  }
  const filter = query.trim().toLowerCase();
  const visible = [...candidates].filter(([id, services]) => id.toLowerCase().includes(filter) &&
    (!kind || services.some(service => service === kind)));
  function pick(ids: string[], checked: boolean) {
    const next = new Set(selected);
    for (const id of ids) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    onChange([...candidates.keys()].filter(id => next.has(id)));
  }
  if (!candidates.size) return <p className="text-[13px] text-muted-foreground">
    {zh ? "提供方返回了空列表，可手动填写模型 ID。" : translate("The list is empty. Enter a model ID manually.")}
  </p>;
  return <div className={styles.available}>
    <div className={styles.modelFilter}>
      <input type="search" className={inputClass} aria-label={t("Search models…")} placeholder={t("Search models…")}
        value={query} onChange={event => setQuery(event.target.value)} />
      <select className={`${selectClass} ${styles.service}`} aria-label={zh ? "筛选服务类型" : translate("Filter by service")}
        value={kind} onChange={event => setKind(event.target.value)}>
        <option value="">{zh ? "全部类型" : translate("All types")}</option>
        {modelTypes.map(type => <option value={type} key={type}>{serviceLabel(type, zh)}</option>)}
      </select>
      <span>{zh ? `已选 ${selected.size} / ${candidates.size}` : translate("{{selected}} / {{total}} selected", { selected: selected.size, total: candidates.size })}</span>
      <button type="button" disabled={visible.every(([id]) => selected.has(id))}
        onClick={() => pick(visible.map(([id]) => id), true)}>
        {zh ? "全选筛选结果" : translate("Select filtered")}
      </button>
      <button type="button" disabled={!selected.size} onClick={() => onChange([])}>
        {zh ? "清空选择" : translate("Clear selection")}
      </button>
    </div>
    <div className={`dt-choice-list ${styles.discovered}`} role="group" aria-label={zh ? "可用模型" : translate("Available models")}>
      {visible.map(([id, services]) => {
        return <div key={id} className={styles.listedModel} data-open={editing === id}>
          <label>
          <input type="checkbox" aria-label={id} checked={selected.has(id)}
            onChange={event => pick([id], event.target.checked)} />
          <span>{id}</span>
          <small>{services.map(type => serviceLabel(type, zh)).join(" · ")}</small>
          </label>
          <button type="button" className={styles.icon} aria-expanded={editing === id}
            aria-label={zh ? `调整 ${id} 的服务类型` : translate("Service types for {{id}}", { id })}
            onClick={() => setEditing(editing === id ? "" : id)}><SlidersHorizontal size={14} /></button>
          {editing === id && <div className="col-span-full px-2 py-2">
            <ModelServiceTypes source={source} model={id} onChange={changeTypes} />
          </div>}
        </div>;
      })}
      {!visible.length && <p className="p-3 text-muted-foreground">{t("No matching models")}</p>}
    </div>
  </div>;
}

export function ChannelModels({ source, creating, value, change, allowLanguage, selectModels, changeTypes }: {
  source: ProviderSource; creating: boolean; value: ModelDraft; change: (next: ModelDraft) => void; allowLanguage: boolean;
  selectModels: (ids: string[]) => void;
  changeTypes: TypeChange;
}) {
  const { draft, mutateCatalog, connectionTargets, providers } = useSettings();
  const { i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const discovery = source.source.discovery;
  const configured = languageModels(draft, true).filter(item => item.channelId === source.id);
  const included = (id: string) => modelIsChecked(discovery, id) && source.source.model_services?.[id]?.includes("llm") !== false;
  const models = configured.filter(item => included(item.upstream));
  const params = new URLSearchParams(useSettingsSectionAddress()?.search);
  const [editing, setEditing] = useState(() => models.find(item =>
    item.selection.profile_id === params.get("profile") && item.selection.model_id === params.get("model"))?.model.id);
  const [placeholder] = useState(() => emptyModel());
  const listed = listedLanguageModels(source);
  const [virtual] = useState(() => new Map<string, CatalogModel>());
  const byId = new Map(models.map(row => [row.upstream, row.model]));
  const savedByKey = new Map(models.map(row => [row.model.id, row]));
  const pending = value.rows.filter(row => included(row.model));
  const checked = new Set(listed);
  const ordered = listed.map(id => {
    const model = byId.get(id) ?? pending.find(row => row.model === id);
    if (model) return model;
    if (!virtual.has(id)) virtual.set(id, emptyModel(id));
    return virtual.get(id)!;
  });
  ordered.push(...[...models.map(item => item.model), ...pending].filter(model => !checked.has(model.model)));
  if (!ordered.length) ordered.push(placeholder);
  const { active_profile_id, active_model_id } = draft.services.llm;
  const known = new Set([...models.map(item => item.upstream), ...listed, ...pending.map(item => item.model.trim())].filter(Boolean));
  const ref = allowLanguage ? providerAdapter(source, "llm", connectionTargets, providers) : null;

  function forget(id: string) {
    change({ rows: value.rows.filter(row => row.id !== id), defaultId: value.defaultId === id ? "" : value.defaultId });
  }

  function modelRow(model: CatalogModel, saved?: typeof models[number]) {
    const key = model.id;
    const active = saved ? saved.selection.profile_id === active_profile_id && model.id === active_model_id
      : value.defaultId === model.id;
    const others = new Set([
      ...configured.filter(item => item.model.id !== key).map(item => item.model.model.trim()),
      ...value.rows.filter(item => item.id !== key).map(item => item.model.trim()),
    ]);
    const last = ordered.at(-1)?.id === key;
    function stage(changed: CatalogModel) {
      if (!creating && changed.model && ref) {
        mutateCatalog(catalog => addLanguageModel(catalog, ref, source.name, changed, false, {
          ...newLanguageSelection(), model_id: changed.id,
        }));
        if (value.rows.some(row => row.id === key)) forget(key);
      } else {
        const rows = value.rows.some(row => row.id === key) ? value.rows.map(row => row.id === key ? changed : row)
          : [...value.rows, changed];
        change({ ...value, rows });
      }
    }
    return <ChannelModelRow key={key} model={model} row={saved?.row} source={source}
      options={listed} active={active}
      includeId={id => {
        const kinds = source.source.model_services?.[id];
        if (source.source.model_services?.[model.model] || kinds ||
          (discovery?.models.some(item => item.id === id) && !servicesForModel(source, id).includes("llm"))) {
          changeTypes(id, [...new Set([...servicesForModel(source, id), "llm" as const])], { id: model.model, service: "llm" });
        }
        if (saved && !modelIsChecked(discovery, id)) selectModels([...(discovery?.selected_model_ids ?? []), id]);
      }}
      binding={source.source.service_overrides?.llm?.binding || ref?.binding || source.provider}
      editing={editing === key} toggle={() => {
        if (!saved && !value.rows.includes(model)) stage(model);
        setEditing(editing === key ? undefined : key);
      }}
      otherIds={others}
      services={<ModelServiceTypes source={source} model={model.model} service="llm" onChange={changeTypes} />}
      update={edit => {
        if (saved) {
          mutateCatalog(catalog => {
            const target = catalog.services.llm.profiles.find(p => p.id === saved.selection.profile_id)
              ?.models.find(m => m.id === model.id);
            if (target) edit(target);
          });
        } else {
          const changed = { ...model };
          edit(changed);
          stage(changed);
        }
      }}
      markDefault={creating ? checked => change({ ...value, defaultId: checked ? key : "" }) : undefined}
      add={last && model.model ? () => change({ ...value, rows: [...value.rows, emptyModel()] }) : undefined}
      remove={saved || model.model || pending.length + models.length > 1 ? () => {
        if (saved) mutateCatalog(catalog => stageRegistryAction(catalog, {
          kind: "model", service: "llm", ...saved.selection, delete: true,
        }));
        else forget(key);
        const remaining = servicesForModel(source, model.model).filter(service => service !== "llm");
        if (model.model && (remaining.length || source.source.model_services?.[model.model])) {
          changeTypes(model.model, remaining.length ? remaining : undefined);
        }
        if (!remaining.length && discovery?.selected_model_ids?.includes(model.model)) {
          selectModels(discovery.selected_model_ids.filter(id => id !== model.model));
        }
        if (editing === key) setEditing(undefined);
      } : undefined} />;
  }

  return <>
    {discovery?.status === "connected" && <AvailableModels key={discovery.checked_at || source.id}
      source={source} discovery={discovery} onChange={selectModels} changeTypes={changeTypes} />}
    {allowLanguage && <section aria-label={zh ? "模型配置" : translate("Model configuration")} className="min-w-0 space-y-3 text-[13px]">
      <h4 className="font-medium">{serviceLabel("llm", zh)}{known.size ? ` · ${known.size}` : ""}</h4>
      {ordered.map(model => modelRow(model, savedByKey.get(model.id)))}
    </section>}
  </>;
}

type ChannelFields = Pick<CatalogConnection, "auth_mode" | "auth_header" | "endpoint_mode">;

export function ChannelRouting({ connection, change, hideEndpoint = false }: {
  connection: ChannelFields;
  change: (key: string, value: string) => void;
  hideEndpoint?: boolean;
}) {
  const { i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  return <div className="grid min-w-0 gap-4 sm:grid-cols-2">
    {!hideEndpoint && <label className="block min-w-0 space-y-1.5 text-[13px] font-medium">
      <span>{zh ? "地址类型" : translate("Endpoint type")}</span>
      <select className={selectClass} value={connection.endpoint_mode ?? "base"}
        onChange={event => change("endpoint_mode", event.target.value)}>
        <option value="base">{zh ? "基础地址，按协议补全路径" : translate("Base URL · append protocol path")}</option>
        <option value="full">{zh ? "完整地址，直接请求" : translate("Full URL · use as entered")}</option>
      </select>
    </label>}
    <label className="block min-w-0 space-y-1.5 text-[13px] font-medium">
      <span>{zh ? "认证方式" : translate("Authentication")}</span>
      <select className={selectClass} value={connection.auth_mode ?? "auto"}
        onChange={event => change("auth_mode", event.target.value)}>
        <option value="auto">{zh ? "跟随协议" : translate("Protocol default")}</option>
        <option value="bearer">Authorization · Bearer</option>
        <option value="x-api-key">X-API-Key</option>
        <option value="api-key">API-Key</option>
        <option value="custom">{zh ? "自定义请求头" : translate("Custom header")}</option>
      </select>
    </label>
    {connection.auth_mode === "custom" && <RegistryField label={zh ? "认证请求头名称" : translate("Authentication header name")}
      value={connection.auth_header ?? ""} placeholder="X-Gateway-Key" onChange={value => change("auth_header", value)} />}
  </div>;
}
