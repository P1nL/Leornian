"use client";

import { useEffect, useRef, useState } from "react";
import { AssignmentPicker, assignmentRow, type AssignmentOption } from "@/components/settings/AssignmentPicker";
import { registryButton, registryPrimary } from "@/components/settings/RegistryControls";
import { inputClass, selectClass } from "@/components/settings/shared";
import { getEmbeddingUsage } from "@/features/knowledge/api/engines";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { modelProvider, providerRegistry } from "@/lib/provider-registry";
import { useCopy } from "./CourseSettings";
import { Expand } from "./Expand";
import {
  assignMaterialModel, courseOptions, embeddingOptions, type CourseOption, type MaterialConfig,
} from "./material-setup";
import type { CourseService } from "./ProviderCourseService";
import { assignService } from "./service-options";
import { modelConfigurationChanged } from "./useCourseRead";

function IndexImpact({ profile, model }: { profile: string; model: string }) {
  const c = useCopy();
  const [names, setNames] = useState<string[] | null>();
  useEffect(() => {
    let current = true;
    getEmbeddingUsage().then(rows => {
      if (current) setNames(rows.filter(row => row.profile_id === profile && row.model_id === model)
        .map(row => [row.workspace_name, row.name].filter(Boolean).join(" · ")));
    }).catch(() => { if (current) setNames(null); });
    return () => { current = false; };
  }, [profile, model]);
  return <div className="space-y-1 text-muted-foreground">
    <p>{c("切换默认模型后，旧向量需要用新模型重新生成。已单独指定模型的知识库沿用原配置。",
      "Existing vectors need reindexing to use the new model. Knowledge bases with pinned models keep their settings.")}</p>
    {names === undefined ? <p role="status">{c("正在读取知识库引用…", "Loading references…")}</p>
      : names === null ? <p role="alert">{c("暂时无法读取知识库引用。", "Knowledge base references are unavailable.")}</p>
      : names.length > 0 && <p className="break-words">{c("使用原模型的知识库", "Knowledge bases using the previous model")} · {names.join("、")}</p>}
  </div>;
}

export function EmbeddingAssignment({ config }: { config: MaterialConfig }) {
  const c = useCopy();
  const { draft, mutateCatalog, applying, saving, connectionTargets, providers } = useSettings();
  const [pending, setPending] = useState("");
  const [size, setSize] = useState("");
  const bucket = draft.services.embedding;
  const choices = embeddingOptions(draft, config, connectionTargets, providers);
  const active = choices.find(row => row.profile && row.profile.id === bucket.active_profile_id &&
    row.model?.id === bucket.active_model_id);
  const oldProfile = bucket.profiles.find(row => row.id === bucket.active_profile_id);
  const oldModel = oldProfile?.models.find(row => row.id === bucket.active_model_id);
  const options: AssignmentOption[] = [...choices];
  const missing = !!bucket.active_model_id && !active;
  if (missing) options.unshift({
    key: "unavailable", disabled: true, source: oldProfile && modelProvider(draft, "embedding", oldProfile, oldModel),
    name: [oldModel?.name || oldModel?.model, c("不可用", "Unavailable")].filter(Boolean).join(" · "),
  });
  const title = c("嵌入模型", "Embedding model");
  const choice = choices.find(row => row.key === pending);
  const dimension = size;
  const valid = /^\d+$/.test(dimension) && Number(dimension) >= 1 && Number(dimension) <= 16384;
  return <div data-setting-title={title} className={assignmentRow}>
    <div>
      <div className="text-sm font-medium">{title}</div>
      <p className="mt-1 text-[13px] text-muted-foreground">{c("按语义检索教材和知识库内容", "Find related passages by meaning")}</p>
    </div>
    <AssignmentPicker service="embedding" title={title} options={options} disabled={applying || saving}
      value={choice?.key || active?.key || (missing ? "unavailable" : "")}
      onChange={key => {
        setSize(choices.find(row => row.key === key)?.detail ?? "");
        setPending(key === active?.key ? "" : key);
      }} />
    <div className="col-span-full empty:hidden" hidden={!choice}>
      <Expand open={!!choice} className="space-y-3 text-[13px]">
        {choice && <>
          <p>{c("允许以下模型为已授权的学习资料生成向量", "Allow this model to embed authorized materials")} · {choice.source.name} · {choice.id}</p>
          <label className="flex items-center gap-3">{c("向量维度", "Dimensions")}
            <input type="number" min={1} max={16384} value={dimension} disabled={!!choice.model?.dimension || saving || applying}
              aria-invalid={!valid} className={`${inputClass} max-w-40`} placeholder="1–16384"
              onChange={event => setSize(event.target.value)} />
          </label>
          {oldProfile && oldModel && <IndexImpact profile={oldProfile.id} model={oldModel.id} />}
          <div className="flex justify-end gap-2">
            <button type="button" className={registryButton} onClick={() => setPending("")}>{c("取消", "Cancel")}</button>
            <button type="button" className={registryPrimary} disabled={!valid || saving || applying} onClick={() => {
              mutateCatalog(next => assignService(next, "embedding", choice, connectionTargets, providers, dimension));
              setPending("");
            }}>{c("允许并使用", "Allow and use")}</button>
          </div>
        </>}
      </Expand>
    </div>
  </div>;
}

export function CourseAssignment({ config, service }: { config: MaterialConfig; service: CourseService }) {
  const c = useCopy();
  const settings = useSettings();
  const { catalog, saveModelCatalog } = settings;
  const [pending, setPending] = useState("");
  const [protocol, setProtocol] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const title = service === "ocr" ? c("文字识别（OCR）", "Text recognition (OCR)") : c("检索重排", "Reranking");
  const hint = service === "ocr" ? c("从扫描页和图片中提取文字", "Extract text from scans and images")
    : c("优先展示与问题最相关的段落", "Rank retrieved passages by relevance");
  const choices = courseOptions(catalog, config, service);
  const mapping = config.mappings.find(row => row.role === service);
  const active = mapping && choices.find(row => row.saved?.id === mapping.profile_id &&
    row.saved?.enabled && row.saved.allow_private_material);
  const options: AssignmentOption[] = [...choices];
  const unavailable = !!mapping && !active;
  if (unavailable) {
    const old = config.profiles.find(row => row.id === mapping.profile_id);
    const connection = config.connections.find(row => row.id === old?.connection_id);
    options.unshift({ key: "unavailable", disabled: true,
      name: [connection?.label, old?.label, c("不可用", "Unavailable")].filter(Boolean).join(" · ") });
  }
  const choice = choices.find(row => row.key === pending);
  const sources = providerRegistry(catalog);
  const needsProtocol = (target: CourseOption) => service === "rerank" && !target.legacy &&
    !sources.find(row => row.id === target.source.id)?.source.service_overrides?.rerank?.binding &&
    !["dashscope", "qwen", "aliyun", "cohere", "cohere_v2"].includes(target.source.provider);
  const blocked = saving || settings.saving || settings.applying || settings.autoSavePending ||
    settings.catalogDirty || settings.hasUnsavedChanges || !!settings.storedDraft;
  async function assign(target: CourseOption, binding = "") {
    if (blocked || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setSaving(true);
    setError("");
    try {
      const next = structuredClone(catalog);
      const source = providerRegistry(next).find(row => row.id === target.source.id);
      if (source && (!source.source.service_overrides?.[service]?.enabled || binding)) {
        const overrides = source.source.service_overrides ??= {};
        overrides[service] = { ...overrides[service], enabled: true, ...(binding ? { binding } : {}) };
        if (!await saveModelCatalog(next)) throw Error(c("请核对提供方设置后重试。", "Check the provider settings and retry."));
      }
      await assignMaterialModel(config, service, target, controller.signal,
        c("请检查模型状态和资料权限。", "Check model status and material permissions."), !!error);
      setPending("");
    } catch (problem) {
      if (!controller.signal.aborted) setError(problem instanceof TypeError || problem instanceof SyntaxError
        ? c("未收到保存结果，请重新核对。", "No receipt. Check the refreshed settings.") : (problem as Error).message);
    } finally {
      request.current = null;
      if (!controller.signal.aborted) {
        setSaving(false);
        window.dispatchEvent(new Event(modelConfigurationChanged));
      }
    }
  }
  return <div data-setting-title={title} className={assignmentRow}>
    <div>
      <div className="text-sm font-medium">{title}</div>
      <p className="mt-1 text-[13px] text-muted-foreground">{hint}</p>
    </div>
    <AssignmentPicker service={service} title={title} options={options} disabled={blocked}
      value={choice?.key || active?.key || (unavailable ? "unavailable" : "")} onChange={key => {
        setProtocol("");
        setError("");
        const selected = choices.find(row => row.key === key);
        setPending(selected && selected !== active ? key : "");
        if (selected && selected !== active && selected.saved?.enabled && selected.saved.allow_private_material &&
            !needsProtocol(selected)) void assign(selected);
      }} />
    {saving && <p role="status" className="col-span-full text-end text-xs">{c("正在保存…", "Saving…")}</p>}
    {error && <p role="alert" className="col-span-full text-sm text-destructive">{error}</p>}
    <div className="col-span-full" hidden={!choice || saving}>
      <Expand open={!!choice && !saving} className="space-y-3 text-[13px]">
        {choice && <>
          <p>{c("允许以下模型处理已授权的学习资料", "Allow this model to process authorized materials")} · {choice.source.name} · {choice.id}</p>
          {needsProtocol(choice) && <label className="flex items-center gap-3">{c("重排接口协议", "Reranking protocol")}
            <select className={`${selectClass} max-w-48`} value={protocol} onChange={event => setProtocol(event.target.value)}>
              <option value="">{c("选择接口协议", "Select protocol")}</option>
              <option value="cohere_v2">Cohere v2</option>
              <option value="dashscope">DashScope</option>
            </select>
          </label>}
          <div className="flex justify-end gap-2">
            <button type="button" className={registryButton} onClick={() => { setPending(""); setError(""); }}>
              {c("取消", "Cancel")}
            </button>
            <button type="button" className={registryPrimary} disabled={blocked || (needsProtocol(choice) && !protocol)}
              onClick={() => void assign(choice, needsProtocol(choice) ? protocol : "")}>
              {error ? c("重试", "Retry") : c("允许并使用", "Allow and use")}
            </button>
          </div>
        </>}
      </Expand>
    </div>
  </div>;
}
