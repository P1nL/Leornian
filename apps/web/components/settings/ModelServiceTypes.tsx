"use client";

import { translate } from "@/i18n/label";
import { useTranslation } from "react-i18next";
import type { ProviderSource } from "@/lib/provider-registry";
import { servicesForModel, type ModelService } from "@/leornian/model-services";

export const modelTypes = ["llm", "ocr", "embedding", "rerank", "stt", "tts", "imagegen", "videogen"] as const;
export type TypeChange = (id: string, services: ModelService[] | undefined, previous?: { id: string; service: ModelService }) => void;

const labels = {
  llm: ["语言模型", "Language models"],
  task: ["语言模型", "Language models"],
  ocr: ["文字识别（OCR）", "Text recognition (OCR)"],
  embedding: ["嵌入模型", "Embedding models"],
  rerank: ["检索重排", "Reranking"],
  stt: ["语音识别", "Speech to text"],
  tts: ["语音合成", "Text to speech"],
  imagegen: ["图片生成", "Image generation"],
  videogen: ["视频生成", "Video generation"],
  search: ["联网搜索", "Web search"],
};

export function serviceLabel(service: ModelService, zh: boolean) {
  return labels[service][zh ? 0 : 1];
}

export function ModelServiceTypes({ source, model, service, onChange }: {
  source: ProviderSource; model: string; service?: ModelService; onChange: TypeChange;
}) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const manual = source.source.model_services?.[model];
  const selected = manual ?? (service
    ? [...new Set([service, ...servicesForModel(source, model).filter(kind => kind !== "llm" ||
      source.source.discovery?.models.some(row => row.id === model && row.services?.includes("llm")))])]
    : servicesForModel(source, model));
  return <fieldset className="mb-3 min-w-0 space-y-2 text-[13px]">
    <legend className="font-medium">
      {zh ? "服务类型" : translate("Service types")}
      {manual && <button type="button" className="ms-3 text-muted-foreground underline underline-offset-4"
        onClick={() => onChange(model, undefined)}>{zh ? "恢复自动识别" : translate("Detect automatically")}</button>}
    </legend>
    <div className="flex flex-wrap gap-x-5 gap-y-2">
      {modelTypes.map(kind => <label key={kind} className="flex cursor-pointer items-center gap-2">
        <input type="checkbox" checked={selected.includes(kind)} disabled={selected.length === 1 && selected.includes(kind)}
          className="accent-[var(--primary)]" onChange={event => onChange(model, event.target.checked
            ? [...selected, kind] : selected.filter(id => id !== kind))} />
        {serviceLabel(kind, zh)}
      </label>)}
    </div>
  </fieldset>;
}
