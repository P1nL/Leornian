"use client";

import { translate } from "@/i18n/label";
import { useState } from "react";
import { Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";
import { useSettings } from "@/features/settings/store/SettingsStore";
import type { CatalogModel } from "@/lib/model-catalog-types";
import type { flattenModels, ProviderSource } from "@/lib/provider-registry";
import { Expand } from "@/leornian/Expand";
import { ModelEditor, modelAssignments } from "./ModelsWorkspace";
import { ModelReasoningFields, modelEfforts } from "./ModelReasoningFields";
import { RegistryModelIdField } from "./RegistryControls";
import { inputClass } from "./shared";
import styles from "./ProviderManager.module.css";

type Props = {
  model: CatalogModel;
  row?: ReturnType<typeof flattenModels>[number];
  source: ProviderSource;
  binding: string;
  options: string[];
  includeId: (id: string) => void;
  active: boolean;
  editing: boolean;
  otherIds: Set<string>;
  toggle: () => void;
  update: (edit: (target: CatalogModel) => void) => void;
  markDefault?: (checked: boolean) => void;
  services?: React.ReactNode;
  add?: () => void;
  remove?: () => void;
};

function listedEfforts(source: ProviderSource, model: string) {
  const discovery = source.source.discovery;
  return discovery?.status === "connected"
    ? discovery.models.find(item => item.id.trim() === model.trim())?.supported_reasoning_efforts : undefined;
}

export function validContext(context?: string) {
  return !context || (/^\d+$/.test(context) && Number.isSafeInteger(Number(context)) && Number(context) > 0);
}

export function ModelIdInput({ value, options, otherIds, disabled, onChange }: {
  value: string; options: string[]; otherIds: Set<string>; disabled: boolean; onChange: (id: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [input, setInput] = useState<string>();
  const id = (input ?? value).trim();
  const duplicate = !!id && id !== value && otherIds.has(id);
  const missing = !id && !!value;
  function commit() {
    if (input === undefined || duplicate || missing) return;
    if (id !== value) onChange(id);
    setInput(undefined);
  }
  return <div onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) commit();
  }} onKeyDown={event => {
    if (event.key === "Enter" && !event.defaultPrevented && !event.nativeEvent.isComposing) commit();
  }}>
    <RegistryModelIdField label={t("Model ID")} value={input ?? value}
      options={options.filter(option => !otherIds.has(option))} disabled={disabled} invalid={missing}
      onChange={next => {
        if (options.includes(next) && !otherIds.has(next)) {
          if (next !== value) onChange(next);
          setInput(undefined);
        } else setInput(next);
      }}
      placeholder={zh ? "选择或输入模型 ID" : translate("Choose or enter a model ID")} />
    {duplicate && <p role="alert" className={styles.error}>{zh ? "此渠道已配置这个模型。" : translate("This model is already configured on this channel.")}</p>}
  </div>;
}

export function ChannelModelRow({ model, row, source, binding, options, includeId, active, editing,
  otherIds, toggle, update, markDefault, services, add, remove }: Props) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const { draft } = useSettings();
  const [typingAlias, setTypingAlias] = useState(false);
  const [invalidValue, setInvalidValue] = useState<string>();
  const managed = !!(model.managed_by || row?.profile.read_only || row?.profile.managed_by);
  const assigned = row && modelAssignments(draft, row);
  const locked = managed || assigned?.assignedToCourse || assigned?.assignedToTask;
  const name = model.name && model.name !== model.model ? `${model.name} (${model.model})` : model.model;
  const context = invalidValue ?? model.context_window ?? String(model.context_window_tokens || "");
  const invalidContext = !validContext(context);
  const filled = !!model.model.trim();
  const removeLabel = locked ? (zh ? "请先调整模型分配" : translate("Reassign the model first")) : t("Remove model");
  const addLabel = zh ? "新增模型行" : translate("Add model row");
  const configureLabel = zh ? `配置 ${name}` : translate("Configure {{name}}", { name });

  function chooseModel(id: string) {
    includeId(id.trim());
    update(target => {
      if (row && (!target.name || target.name === target.model)) target.name = id;
      if (target.model !== id) delete target.capabilities;
      target.model = id;
      const levels = modelEfforts(binding, target, listedEfforts(source, id));
      if (target.reasoning_effort && !levels.includes(target.reasoning_effort)) delete target.reasoning_effort;
      if (target.course_reasoning_efforts) {
        target.course_reasoning_efforts = Object.fromEntries(Object.entries(target.course_reasoning_efforts)
          .filter(([, effort]) => effort === "default" || levels.includes(effort) ||
            (effort === "adaptive" && levels.includes("low"))));
      }
      if (target.context_window_source === "detected") {
        delete target.context_window;
        delete target.context_window_tokens;
        delete target.context_window_detected_at;
        delete target.context_window_source;
      }
    });
  }

  function setContext(value: string) {
    setInvalidValue(validContext(value) ? undefined : value);
    if (!validContext(value)) return;
    update(target => {
      target.context_window = value;
      target.context_window_source = value ? "manual" : "default";
      delete target.context_window_tokens;
      delete target.context_window_detected_at;
    });
  }

  return <div className={styles.channelItem}>
    <div className={styles.channelRow}>
      <div className={styles.modelId}>
        <ModelIdInput value={model.model} onChange={chooseModel} options={options} otherIds={otherIds} disabled={managed} />
        {active && <span className={styles.defaultMark}>{zh ? "当前默认" : translate("Default")}</span>}
      </div>
      <label className="block min-w-0 space-y-1.5 text-[13px] font-medium">
        <span className="block">{zh ? "模型别名" : translate("Model alias")}</span>
        <input className={inputClass} value={!typingAlias && model.name === model.model ? "" : model.name}
          placeholder={zh ? "默认使用模型 ID" : translate("Use model ID")}
          onBlur={() => setTypingAlias(false)}
          onChange={event => {
            const alias = event.target.value;
            setTypingAlias(true);
            update(target => { target.name = alias; });
          }} />
      </label>
      <label className="block min-w-0 space-y-1.5 text-[13px] font-medium">
        <span className="block">{zh ? "上下文长度" : translate("Context length")}</span>
        <input className={inputClass} type="number" min="1" step="1" value={context} disabled={managed}
          aria-invalid={invalidContext || undefined} placeholder={zh ? "默认" : translate("Default")}
          onChange={event => setContext(event.target.value)} />
      </label>
      <ModelReasoningFields binding={binding} model={model} course variant="base" disabled={managed}
        supportedLevels={listedEfforts(source, model.model)}
        update={(field, value) => update(target => Object.assign(target, { [field]: value }))} />
      <div className={styles.modelButtons}>
        {filled && <Tooltip label={zh ? "更多设置" : translate("More settings")}>
          <button type="button" className={styles.icon} data-action="settings" aria-label={configureLabel}
          aria-expanded={editing} onClick={toggle}>
          <SlidersHorizontal size={16} />
        </button></Tooltip>}
        {remove && <Tooltip label={removeLabel}>
          <button type="button" className={styles.icon} data-action="remove" disabled={locked}
          aria-label={`${t("Remove model")} ${name}`.trim()}
          onClick={remove}>
          <Trash2 size={16} />
        </button></Tooltip>}
        {add && <Tooltip label={addLabel}><button type="button" className={styles.icon} data-action="add" aria-label={addLabel}
          onClick={add}><Plus size={17} /></button></Tooltip>}
      </div>
    </div>
    {invalidContext && <p role="alert" className={styles.error}>{zh ? "上下文长度须为正整数。" : translate("Enter a positive context length.")}</p>}
    <Expand open={editing} className="pt-4">
      {services}
      {row ? <ModelEditor embedded row={row} sources={[source]} declared={() => true} onRemoved={toggle} /> :
        markDefault && <label className={styles.inline}>
          <input type="checkbox" checked={active} onChange={event => markDefault(event.target.checked)} />
          {zh ? "设为默认语言模型" : translate("Use as the default language model")}
        </label>}
    </Expand>
  </div>;
}
