"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { SettingRow, SettingSection, inputClass, selectClass } from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { Button } from "@/shared/ui/Button";
import { setupRead } from "./first-run-client";
import { useCourseRead, ReadState, useCopy } from "./CourseSettings";
import { availableSettings } from "./settings-groups";
import { IndexManagement, RetrievalOptions } from "./SettingsIndexes";
import type { components } from "./shared/course-contracts";

type Schema = components["schemas"];
type Settings = Schema["PolicySettings"];
type Policy = Required<Settings["policy"]>;
type Choice = [string, string, boolean?];
const path = "/v1/rag/settings";

export default function SettingsMaterials({ parser, attachments }: { parser: ReactNode; attachments: ReactNode }) {
  const c = useCopy();
  const { setToast } = useSettings();
  const access = useSettingsAccess();
  const allowed = availableSettings(access).groups.some(group => group.inline.includes("task-models"));
  const read = useCourseRead<Settings>(path);
  const capabilities = useCourseRead<Schema["MaterialCapabilities"]>("/v1/rag/capabilities");
  const [saving, setSaving] = useState<Partial<Policy>>();
  const [failed, setFailed] = useState<{ change: Partial<Policy>; message: string }>();
  const [advanced, setAdvanced] = useState(false);
  const data = read.data;
  const available = capabilities.data;

  async function save(change: Partial<Policy>) {
    if (saving || !data) return;
    setSaving(change);
    setFailed(undefined);
    setToast("");
    try {
      const saved = await setupRead<Settings>(path.slice(1), {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: data.revision, ...change }),
      });
      read.update({ data: saved });
      const reparse = saved.impact?.reparse_documents ?? 0;
      const rebuild = saved.impact?.rebuild_documents ?? 0;
      setToast(rebuild ? c(
        `已保存。将新策略应用于已有资料时，需重新解析 ${reparse} 份、重建索引 ${rebuild} 份。`,
        `Saved. Applying this to existing materials requires ${reparse} reparses and ${rebuild} index rebuilds.`,
      ) : c("已保存。", "Saved."));
    } catch (reason) {
      setFailed({ change, message: reason instanceof Error ? reason.message : String(reason) });
      read.reload();
    } finally {
      setSaving(undefined);
    }
  }
  if (!data) return <ReadState {...read} />;
  if (!available) return <ReadState {...capabilities} />;
  const policy = { ...data.policy, ...saving } as Policy;
  const auto: Choice = ["auto", c("自动", "Automatic")];
  const off: Choice = ["off", c("关闭", "Off")];
  const lexical: Choice = ["lexical", c("关键词", "Keywords")];
  const hybrid: Choice = ["hybrid", c("混合检索", "Hybrid")];

  function select(title: string, field: keyof Policy, options: Choice[], description?: ReactNode) {
    const selected = String(policy[field]);
    return <SettingRow title={title} control={<div className="flex flex-col items-end gap-1">
      <select className={selectClass} aria-label={title} value={selected}
        onChange={event => {
          const value = event.currentTarget.value;
          void save({ [field]: typeof policy[field] === "boolean" ? value === "true" : value });
        }}>
        {options.map(([value, label, disabled]) =>
          <option key={value} value={value} disabled={disabled}>{label}</option>)}
      </select>
      {description && <span className="text-xs text-muted-foreground">{description}</span>}
    </div>} />;
  }
  function toggle(title: string, field: keyof Policy, description?: string) {
    return select(title, field, [["true", c("开启", "On")], ["false", c("关闭", "Off")]], description);
  }
  function number(title: string, field: "chunk_size" | "recall_count" | "rerank_count", min: number, max: number) {
    const value = policy[field];
    return <SettingRow title={title} control={<input key={`${field}:${value}`}
      className={`${inputClass} w-28`} type="number" aria-label={title} min={min} max={max}
      defaultValue={value} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }}
      onBlur={event => {
        const input = event.currentTarget;
        if (!input.value || !input.validity.valid) input.value = String(value);
        else if (input.valueAsNumber !== value) void save({ [field]: input.valueAsNumber });
      }} />} />;
  }
  function optionalModel(role: "embedding" | "rerank" | "ocr", description: string) {
    if (available?.[role]) return undefined;
    const focus = { ocr: "Text recognition (OCR)", embedding: "Embedding model", rerank: "Reranking" }[role];
    return <>{description} {allowed && <Link className="underline underline-offset-4"
      href={`/settings/task-models?focus=${encodeURIComponent(focus)}`}>{c("配置模型", "Configure model")} ↗</Link>}</>;
  }
  const parsers: Choice[] = available.parsers.map(option => [option.id, option.label, !option.available]);
  const engines: Choice[] = available.retrievers.map(option => [option.id, option.label, !option.available]);
  const priority = policy.parser_priority ?? [];
  const primary = priority[0] ?? "";
  return <>
    {failed && <InlineAlert tone="danger" action={<Button size="sm" variant="secondary"
      onClick={() => void save(failed.change)}>{c("重试", "Retry")}</Button>}>{failed.message}</InlineAlert>}
    <fieldset className="min-w-0" disabled={!!saving}>
      <SettingSection title={c("文档处理", "Document processing")}>
        {select(c("文档解析方式", "Document parsing method"), "parser", [auto, ...parsers])}
        {select(c("扫描件文字识别", "Scanned document recognition"), "ocr", [auto, off],
          policy.ocr === "auto" && optionalModel("ocr", c("目前可读取有文字层的页面。", "Text layers remain readable.")))}
        {select(c("公式与表格识别", "Formula and table recognition"), "formula_table", [auto, off])}
      </SettingSection>
      <SettingSection title={c("知识检索", "Knowledge retrieval")}>
        {select(c("检索策略", "Retrieval strategy"), "retrieval",
          [["auto", c("智能混合", "Smart hybrid")], lexical, hybrid],
          policy.retrieval === "auto" && optionalModel("embedding",
            c("当前使用关键词和原文定位。", "Using keywords and source locations.")))}
        {select(c("结果重排", "Result reranking"), "rerank", [auto, off, ["required", c("始终启用", "Required")]],
          policy.rerank === "auto" && optionalModel("rerank",
            c("当前按检索排名返回结果。", "Using retrieval ranking.")))}
      </SettingSection>
      <SettingSection title={c("资料使用", "Material use")}>
        {toggle(c("优先使用已有资料", "Prefer existing materials"), "prefer_existing")}
        {toggle(c("自动补充缺失资料", "Fill material gaps automatically"), "auto_supplement",
          c("仅在已有授权范围内补充。", "Limited to existing permissions."))}
      </SettingSection>
    </fieldset>
    <details className="dt-preferences-advanced" data-settings-expand="Vector indexing|Retrieval count|Chunk size|Index management"
      onToggle={event => { if (event.currentTarget.open) setAdvanced(true); }}>
      <summary>{c("高级设置", "Advanced settings")}</summary>
      <fieldset className="min-w-0" disabled={!!saving}>
        <SettingSection title={c("解析与分块", "Parsing and chunking")}>
          <SettingRow title={c("自动解析时优先使用", "Preferred automatic parser")} control={
            <select className={selectClass} aria-label={c("解析器优先级", "Parser priority")} value={primary}
              onChange={event => {
                const value = event.currentTarget.value as Policy["parser_priority"][number];
                void save({ parser_priority: value ? [value, ...priority.filter(item => item !== value)] : [] });
              }}>
              <option value="">{c("按文档内容判断", "Based on document content")}</option>
              {parsers.map(([value, label, disabled]) =>
                <option key={value} value={value} disabled={disabled}>{label}</option>)}
            </select>
          } />
          {toggle(c("解析失败时自动回退", "Parser fallback"), "fallback")}
          {select(c("文档分块策略", "Document chunking"), "chunk_strategy",
            [["structure", c("按结构", "Structure-aware")], ["fixed", c("固定长度", "Fixed length")]])}
          {number(c("分块字符数", "Chunk size"), "chunk_size", 256, 2000)}
        </SettingSection>
        <SettingSection title={c("检索与排序", "Retrieval and ranking")}>
          {select(c("知识检索引擎", "Knowledge retrieval engine"), "retriever", engines)}
          {select(c("索引方式", "Index mode"), "index_mode", [auto, lexical, hybrid])}
          {number(c("每路召回数量", "Retrieval count per channel"), "recall_count", 1, 40)}
          {number(c("重排候选数量", "Rerank candidates"), "rerank_count", 1, 80)}
        </SettingSection>
      </fieldset>
      {advanced && <MaterialIndexStatus />}
      {advanced && <IndexManagement />}
      <details className="dt-preferences-advanced">
        <summary>{c("工作区知识库兼容设置", "Workspace knowledge base compatibility")}</summary>
        {parser}
        {advanced && <RetrievalOptions />}
      </details>
      {attachments && <details className="dt-preferences-advanced">
        <summary>{c("附件与上传", "Attachments & uploads")}</summary>{attachments}
      </details>}
    </details>
  </>;
}

function MaterialIndexStatus() {
  const c = useCopy();
  const read = useCourseRead<Schema["IndexStatus"]>("/v1/rag/status");
  if (!read.data) return <ReadState {...read} />;
  const { documents, lexical, vector, waiting_config, blocked_unknown } = read.data;
  return <p className="px-3 py-2 text-xs text-muted-foreground">{c(
    `课程资料 ${documents} 份，关键词索引 ${lexical} 份，向量索引 ${vector} 份。`,
    `${documents} course documents, ${lexical} keyword indexes, ${vector} vector indexes.`,
  )} {!!(waiting_config || blocked_unknown) && c(
    `${waiting_config} 项等待配置，${blocked_unknown} 项需核对调用结果。`,
    `${waiting_config} awaiting configuration, ${blocked_unknown} awaiting provider confirmation.`,
  )}</p>;
}
