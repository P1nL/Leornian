"use client";

import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { ModelsWorkspace } from "@/components/settings/ModelsWorkspace";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { SettingsPageHeader } from "@/components/settings/shared";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { useCopy } from "@/leornian/CourseSettings";
import { MaterialModels } from "@/leornian/MaterialModels";
import MaterialAssignments from "@/leornian/MaterialAssignments";
import { materialServices as services, type MaterialService as Service } from "@/leornian/material-setup";
import { useSettingsSectionAddress } from "@/leornian/settings-location";

export default function MaterialSettingsPage() {
  const { t } = useTranslation();
  const { catalogEditable } = useSettings();
  const c = useCopy(), id = useId(), workspace = useActiveWorkspaceId();
  const address = useSettingsSectionAddress();
  const params = new URLSearchParams(address?.search ?? "");
  const initial = services.find(service => service === params.get("tab")) ?? "embedding";
  const [active, setActive] = useState<Service>(initial);
  const [visited, setVisited] = useState<Service[]>([initial]);
  const labels = {
    ocr: c("文字识别（OCR）", "Text recognition (OCR)"),
    embedding: t("Embedding models"),
    rerank: c("检索重排", "Reranking"),
  };
  const descriptions = {
    ocr: c("从扫描页和图片中提取文字。仅向已授权的模型发送学习材料。", "Extract text from scans and images. Only authorized models receive learning materials."),
    embedding: c("课程使用默认嵌入模型处理已授权的教材。知识库可各自选择嵌入模型。", "Courses use the default embedding model for authorized materials. Knowledge bases can select their own models."),
    rerank: c("对检索到的段落重新排序，优先展示与问题最相关的内容。", "Rank retrieved passages by their relevance to the question."),
  };
  function select(service: Service) {
    if (service === active) return;
    setActive(service);
    if (!visited.includes(service)) setVisited([...visited, service]);
    address?.replaceSearch(service === "embedding" ? "" : `tab=${service}`);
  }
  return <>
    <SettingsPageHeader title={t("Material processing and retrieval")} />
    {catalogEditable && params.get("setup") === "1" && <MaterialAssignments />}
    <div role="tablist" aria-label={t("Material processing and retrieval")}
      className="flex gap-1 overflow-x-auto border-b border-border sm:gap-3">
      {services.map((service, index) => <button key={service} type="button" role="tab"
        id={`${id}-${service}`} aria-controls={`${id}-${service}-panel`}
        aria-selected={active === service} tabIndex={active === service ? 0 : -1}
        className="relative shrink-0 px-2 py-3 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring aria-selected:text-primary sm:px-3"
        onClick={() => select(service)}
        onKeyDown={event => {
          const target = { ArrowRight: (index + 1) % 3, ArrowLeft: (index + 2) % 3, Home: 0, End: 2 }[event.key];
          if (target === undefined) return;
          event.preventDefault();
          select(services[target]);
          document.getElementById(`${id}-${services[target]}`)?.focus();
        }}>
        {labels[service]}
        {active === service && <span aria-hidden className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-current sm:inset-x-3" />}
      </button>)}
    </div>
    {services.map(service => <div key={`${workspace}:${service}`} role="tabpanel"
      id={`${id}-${service}-panel`} aria-labelledby={`${id}-${service}`} hidden={active !== service}>
      <p className="mb-5 mt-3 text-[13px] leading-relaxed text-muted-foreground">{descriptions[service]}</p>
      {service === "embedding" ? active === service && <ModelsWorkspace page="embedding" />
        : visited.includes(service) && <MaterialModels operation={service} title={labels[service]}
          initialProvider={initial === service ? params.get("provider") : null}
          initialConnection={initial === service ? params.get("connection") : null} />}
    </div>)}
  </>;
}
