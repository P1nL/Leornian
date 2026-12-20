"use client";

import { useEffect, useState } from "react";
import { inputClass, selectClass, SettingRow, SettingSection } from "@/components/settings/shared";
import KbIndexVersionsSection from "@/components/knowledge/KbIndexVersionsSection";
import { listKnowledgeBases, listRagProviders, reindexKnowledgeBase } from "@/features/knowledge/api/catalog";
import { getLlamaIndexConfig, updateLlamaIndexConfig, type LlamaIndexConfig } from "@/features/knowledge/api/engines";
import { useKnowledgeProgress } from "@/hooks/useKnowledgeProgress";
import { useSettings } from "@/features/settings/store/SettingsStore";
import {
  knowledgeBaseRef, kbHasLiveProgress, kbNeedsReindex, kbDocCount, kbProvider,
  resolveKbStatus, resolveProgressPercent, type KnowledgeBase,
} from "@/lib/knowledge-helpers";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { useCopy, ReadState } from "./CourseSettings";
import { LoadProgress } from "./LoadProgress";

type Parameters = Partial<Omit<LlamaIndexConfig, "version">>;

export function RetrievalOptions() {
  const c = useCopy();
  const { setToast } = useSettings();
  const [settings, setSettings] = useState<LlamaIndexConfig | null>();
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<Parameters>();
  const [failed, setFailed] = useState<Parameters>();
  useEffect(() => {
    let active = true;
    setError("");
    listRagProviders({ force: true }).then(providers => {
      if (!providers.some(row => row.id === "llamaindex")) return null;
      return getLlamaIndexConfig({ force: true });
    }).then(value => { if (active) setSettings(value); })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);

  async function save(change: Parameters) {
    if (pending) return;
    setPending(change);
    setToast("");
    setFailed(undefined);
    setError("");
    try {
      setSettings(await updateLlamaIndexConfig(change));
      setToast(c("已保存。", "Saved."));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
      setFailed(change);
    } finally {
      setPending(undefined);
    }
  }
  if (settings === undefined) return <ReadState error={error} reload={() => setRevision(value => value + 1)} />;
  if (!settings) return <p className="dt-profile-empty">{c("暂无支持独立设置的知识库引擎。", "No configurable knowledge engine is available.")}</p>;
  const config = { ...settings, ...pending };
  function numberField(key: "chunk_size" | "chunk_overlap" | "top_k" | "rerank_top_k", title: string) {
    const value = config[key];
    return <SettingRow title={title} control={<input key={`${key}:${value}`} className={`${inputClass} w-28`}
      type="number" min={key === "chunk_overlap" ? 0 : 1} step={1} aria-label={title} defaultValue={value}
      onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); }}
      onBlur={event => {
        const input = event.currentTarget;
        if (!input.value || !input.validity.valid) {
          input.value = String(value);
          return;
        }
        if (input.valueAsNumber !== value) void save({ [key]: input.valueAsNumber });
      }} />} />;
  }
  return <fieldset disabled={!!pending} className="min-w-0">
    <legend className="px-3 pt-4 text-sm font-semibold">{c("工作区知识库 · LlamaIndex", "Workspace knowledge bases · LlamaIndex")}</legend>
    <p className="px-3 py-2 text-xs leading-relaxed text-muted-foreground">
      {c("仅适用于使用此引擎的知识库。分块用于新文档，索引方式在下一次完整重建时生效。",
        "Applies only to this engine. Chunking affects new documents. The index type applies at the next full rebuild.")}
    </p>
    <SettingRow title={c("检索方式", "Retrieval method")} control={
      <select className={selectClass} aria-label={c("检索方式", "Retrieval method")} value={config.retrieval_profile}
        onChange={event => void save({ retrieval_profile: event.currentTarget.value as LlamaIndexConfig["retrieval_profile"] })}>
        <option value="hybrid">{c("关键词与语义", "Keywords and meaning")}</option>
        <option value="vector">{c("语义检索", "Semantic search")}</option>
      </select>} />
    {numberField("chunk_size", c("分块大小", "Chunk size"))}
    {numberField("chunk_overlap", c("分块重叠量", "Chunk overlap"))}
    <SettingRow title={c("向量索引方式", "Vector indexing")} control={
      <select className={selectClass} aria-label={c("向量索引方式", "Vector indexing")} value={config.vector_index_type}
        onChange={event => void save({ vector_index_type: event.currentTarget.value as LlamaIndexConfig["vector_index_type"] })}>
        <option value="flat">{c("精确检索 · Flat", "Exact · Flat")}</option>
        <option value="hnsw">{c("近似检索 · HNSW", "Approximate · HNSW")}</option>
      </select>} />
    {numberField("top_k", c("召回数量", "Retrieval count"))}
    {config.reranker_model && numberField("rerank_top_k", c("参与重排的数量", "Reranking candidates"))}
    {failed && <InlineAlert tone="danger" action={<Button size="sm" variant="secondary"
      onClick={() => void save(failed)}>{c("重试", "Retry")}</Button>}>{error}</InlineAlert>}
  </fieldset>;
}

export function IndexManagement() {
  const c = useCopy();
  const [rows, setRows] = useState<KnowledgeBase[]>();
  const [refresh, setRefresh] = useState(0);
  const [failure, setFailure] = useState("");
  const [working, setWorking] = useState("");
  const [actionError, setActionError] = useState("");
  const reload = () => setRefresh(value => value + 1);
  const { tasksByKb, progressByKb, resumeTask, startTask } = useKnowledgeProgress({ onTaskSettled: reload });
  useEffect(() => {
    let active = true;
    setFailure("");
    listKnowledgeBases({ force: true }).then(list => {
      if (!active) return;
      const libraries: KnowledgeBase[] = list;
      setRows(libraries);
      for (const kb of libraries) {
        const progress = kb.progress ?? kb.statistics?.progress;
        if (progress && kbHasLiveProgress({ ...kb, progress })) resumeTask(knowledgeBaseRef(kb), progress, kb.name);
      }
    }).catch(reason => { if (active) setFailure(reason.message); });
    return () => { active = false; };
  }, [refresh, resumeTask]);

  return <SettingSection title={c("索引管理", "Index management")}>
    <div className="flex items-center justify-between gap-3 py-2">
      <p className="text-xs text-muted-foreground">{c("按知识库查看索引版本。重建时可能调用已配置的外部服务。", "Review versions by library. Rebuilding may use configured external services.")}</p>
      <Button variant="ghost" size="sm" onClick={reload}>{c("刷新", "Refresh")}</Button>
    </div>
    {actionError && <InlineAlert tone="danger">{actionError}</InlineAlert>}
    {failure ? <ReadState error={failure} reload={reload} /> :
      !rows ? <LoadProgress label={c("读取索引状态", "Loading index status")} /> :
      !rows.length ? <p className="dt-profile-empty">{c("当前工作区还没有知识库。", "No knowledge bases in this workspace.")}</p> :
      rows.map(kb => {
        const ref = knowledgeBaseRef(kb);
        const task = tasksByKb[ref];
        const progress = progressByKb[ref] ?? kb.progress ?? kb.statistics?.progress;
        const count = kbDocCount(kb);
        const busy = task?.executing || kbHasLiveProgress({ ...kb, progress });
        const status = resolveKbStatus(kb);
        const label = busy ? `${c("处理中", "Processing")} ${resolveProgressPercent(progress)}%` :
          task?.error || status === "error" ? c("处理失败", "Failed") :
          kbNeedsReindex(kb) ? c("需要重建", "Rebuild required") :
          status === "ready" ? c("已就绪", "Ready") : c("待检查", "Unchecked");
        return <details key={ref} className="dt-profile-entry">
          <summary className="flex items-center justify-between gap-3">
            <span className="min-w-0 break-words">{kb.name}
              <small className="block text-muted-foreground">{kbProvider(kb)}{count != null && ` · ${count} ${c("份资料", "documents")}`}</small>
            </span>
            <span className="shrink-0 text-[13px]">{label} ›</span>
          </summary>
          {task?.error && <p className="mt-2 text-sm text-destructive" role="alert">{task.error}</p>}
          {kb.read_only || kb.available === false || kb.metadata?.type
            ? <p className="dt-profile-empty">{c("此资料来源需要在知识中心管理。", "Manage this source in the knowledge center.")}</p>
            : <fieldset className="mt-3 min-w-0" disabled={!!working || busy}>
              <KbIndexVersionsSection kb={kb} task={task} onReindex={async (fingerprint, selection) => {
                if (busy || working) return;
                const provider = kbProvider(kb);
                const opensDialog = ["llamaindex", "graphrag", "lightrag"].includes(provider);
                if (!opensDialog && !window.confirm(c(`确认重建「${kb.name}」的索引？`, `Rebuild the index for “${kb.name}”?`))) return;
                setWorking(ref);
                setActionError("");
                try {
                  const result = await reindexKnowledgeBase(ref, fingerprint, selection);
                  if (result.task_id) startTask({ kbName: ref, taskId: result.task_id, kind: "reindex", label: kb.name });
                  reload();
                } catch (reason) {
                  setActionError(reason instanceof Error ? reason.message : String(reason));
                  reload();
                  if (opensDialog) throw reason;
                } finally {
                  setWorking("");
                }
              }} />
            </fieldset>}
        </details>;
      })}
  </SettingSection>;
}
