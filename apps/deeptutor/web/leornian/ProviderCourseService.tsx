"use client";

import { Expand } from "./Expand";
import { detectedServices } from "./model-services";
import { useId, useState } from "react";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import type { ProviderServiceOverrides } from "@/lib/model-catalog-types";
import { providerRegistry, type ProviderSource } from "@/lib/provider-registry";
import { selectClass } from "@/components/settings/shared";
import { RegistryField } from "@/components/settings/RegistryControls";
import { Button } from "@/shared/ui/Button";
import { Field } from "@/shared/ui/Field";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import type { components } from "./shared/course-contracts";

type S = components["schemas"];
type Connection = S["ModelConnection"];
export type CourseService = "ocr" | "rerank";
const links = (source?: ProviderSource): string[] => source?.source.leornian_course_connections ?? [];

export function isCourseService(value: string | null): value is CourseService {
  return value === "ocr" || value === "rerank";
}

function useServiceLabel(service: CourseService) {
  const c = useCopy();
  switch (service) {
    case "ocr": return c("文字识别（OCR）", "Text recognition (OCR)");
    case "rerank": return c("检索重排", "Search reranking");
  }
}

export function CourseMaterialServices({ source, open, toggle, onChange }: {
  source: ProviderSource; open: CourseService | null; toggle: (service: CourseService) => void;
  onChange: (value: ProviderServiceOverrides) => void;
}) {
  const overrides = source.source.service_overrides ?? {};
  return <>{(["ocr", "rerank"] as const).map(service =>
    <MaterialServiceCard key={service} source={source} service={service} open={open === service}
      toggle={() => toggle(service)}
      patch={value => onChange({ ...overrides, [service]: { ...overrides[service], ...value } })} />)}</>;
}

function MaterialServiceCard({ source, service, open, toggle, patch }: {
  source: ProviderSource; service: CourseService; open: boolean; toggle: () => void;
  patch: (value: NonNullable<ProviderServiceOverrides[CourseService]>) => void;
}) {
  const c = useCopy(), title = useServiceLabel(service), id = useId();
  const settings = source.source.service_overrides?.[service];
  const enabled = settings?.enabled ?? detectedServices(source.source.discovery).includes(service);
  return <div className={`${enabled && open ? "sm:col-span-2" : ""} min-w-0 rounded-xl border p-3.5 transition-colors ${enabled
    ? "border-[color-mix(in_srgb,var(--primary)_22%,var(--border))] bg-[color-mix(in_srgb,var(--primary)_3%,var(--background))]"
    : "border-[color-mix(in_srgb,var(--border)_70%,transparent)]"}`}>
    <label className="flex cursor-pointer items-start gap-3 text-[13px] leading-5">
      <input type="checkbox" checked={enabled} onChange={event => {
        patch({ enabled: event.target.checked });
        if (event.target.checked !== open) toggle();
      }} className="mt-0.5 h-4 w-4 shrink-0 accent-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]" />
      <span>
        <span className="block font-medium">{title}</span>
        <span className="mt-1 block text-[12px] text-muted-foreground">
          {service === "ocr"
            ? c("为扫描页提取文字", "Read the text on scanned pages")
            : c("重新排序找到的教材段落", "Rerank retrieved course passages")}
        </span>
      </span>
    </label>
    {enabled && <div className="mt-3 border-t border-[color-mix(in_srgb,var(--border)_65%,transparent)] pt-3 text-[13px]">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={toggle}
        className="flex w-full items-center gap-1.5 rounded text-start text-muted-foreground hover:text-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
        <ChevronRight aria-hidden size={14} className={`dt-nav-disclosure-caret${open ? " rotate-90" : ""}`} />{c("此服务的接入设置", "Service connection settings")}
      </button>
      <Expand id={id} open={open} className="mt-3 space-y-3">
          <Field label={c("服务接口协议", "Service protocol")}>
            <select className={selectClass} value={settings?.binding ?? ""}
              onChange={event => patch({ enabled: true, binding: event.target.value })}>
              <option value="">{service === "ocr" ? c("沿用语言模型协议", "Use language model protocol") : c("按提供方自动选择", "Auto by provider")}</option>
              <option value="dashscope">DashScope</option>
              {service === "rerank" ? <option value="cohere_v2">Cohere v2</option> : <>
                <option value="chat_completions">OpenAI Chat Completions</option>
                <option value="openai_responses">OpenAI Responses</option>
                <option value="anthropic">Anthropic Messages</option>
                <option value="azure_openai">Azure OpenAI v1</option>
              </>}
            </select>
          </Field>
          <RegistryField label={c("服务接口地址", "Service endpoint")} commitOnBlur value={settings?.base_url ?? ""}
            placeholder={c("沿用提供方地址，留空用默认地址", "Use the provider address or the default")}
            onChange={base_url => patch({ enabled: true, base_url })} />
          <SavedProviderModels providerId={source.id} service={service} />
      </Expand>
    </div>}
  </div>;
}

function SavedProviderModels({ providerId, service }: { providerId: string; service: CourseService }) {
  const c = useCopy(), scope = useActiveWorkspaceId(), { catalog, draft, settingsSaveError } = useSettings();
  const saved = providerRegistry(catalog).find(row => row.id === providerId);
  const staged = providerRegistry(draft).find(row => row.id === providerId);
  const persistedOverride = saved?.source.service_overrides?.[service];
  const draftOverride = staged?.source.service_overrides?.[service];
  const connectionChanged = (["base_url", "api_key", "api_format", "wire_api"] as const).some(
    field => saved?.source[field] !== staged?.source[field],
  );
  if (!saved || JSON.stringify(persistedOverride) !== JSON.stringify(draftOverride) ||
    connectionChanged || !persistedOverride?.enabled) {
    return <p className="text-muted-foreground">{settingsSaveError
      ? c("提供方设置未保存。", "Provider settings were not saved.")
      : c("提供方设置保存成功后，即可配置课程模型。", "Course models become available once provider settings are saved.")}</p>;
  }
  return <CourseConnections key={`${scope}:${providerId}:${service}`} provider={saved} service={service} />;
}

function describe(x: Connection, connections: Connection[]) {
  const duplicate = connections.some(other => other.id !== x.id && other.label === x.label && other.base_url === x.base_url);
  return `${x.label} · ${x.base_url}${duplicate ? ` · ${x.id.slice(-8)}` : ""}`;
}

function CourseConnections({ provider, service: operation }: { provider: ProviderSource; service: CourseService }) {
  const c = useCopy(), { draft, mutateCatalog, applying, settingsSaveError } = useSettings();
  const read = useCourseRead<S["ModelConfiguration"]>("/v1/model-configuration");
  const [linking, setLinking] = useState(false);
  const [pick, setPick] = useState(""), [active, setActive] = useState("");
  if (!read.data) return <ReadState {...read} />;

  const sources = providerRegistry(draft);
  const ids = links(sources.find(p => p.id === provider.id)), live = links(provider);
  const occupied = new Set(sources.flatMap(p => links(p)));
  const protocols = (read.data.protocols ?? []).filter(item => item.operations.includes(operation));
  const connections = read.data.connections.filter(connection =>
    !connection.deleted && protocols.some(item => item.id === connection.protocol));
  const workspace = connections.find(x => x.workspace_provider_id === provider.id && x.workspace_operation === operation);
  const linked = connections.filter(x => !x.workspace_provider_id && ids.includes(x.id));
  const free = connections.filter(x => !x.workspace_provider_id && !occupied.has(x.id));
  const visible = workspace ? [workspace, ...linked] : linked;
  const selected = visible.find(x => x.id === active) ?? visible[0];
  const pending = ids.length !== live.length || ids.some(id => !live.includes(id));
  function stage(id: string, add: boolean) {
    mutateCatalog(next => {
      const rows = providerRegistry(next), row = rows.find(p => p.id === provider.id);
      if (!row || (add && rows.some(p => links(p).includes(id)))) return;
      const remaining = add ? [...links(row), id] : links(row).filter(v => v !== id);
      if (remaining.length) row.source.leornian_course_connections = remaining;
      else delete row.source.leornian_course_connections;
    });
    setActive(add ? id : ""); setLinking(false); setPick("");
  }
  const params = new URLSearchParams({ tab: operation, provider: provider.id });
  return <>
    {pending && <p role="status" className="text-muted-foreground">{settingsSaveError
      ? c("关联未保存。", "Course links were not saved.")
      : c("正在保存关联…", "Saving course links…")}</p>}
    {linking ? <div className="dt-expand-in space-y-3">
      <Field label={c("选择已有课程连接", "Choose an existing course connection")}>
        <select className={selectClass} value={pick} onChange={e => setPick(e.target.value)}>
          <option value="">{c("选择连接", "Select a connection")}</option>
          {free.map(x => <option key={x.id} value={x.id}>{describe(x, connections)}</option>)}
        </select>
      </Field>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={applying || !free.some(x => x.id === pick)} onClick={() => stage(pick, true)}>{c("关联连接", "Link connection")}</Button>
        <Button size="sm" variant="ghost" onClick={() => setLinking(false)}>{c("取消", "Cancel")}</Button>
      </div>
    </div> : <>
      {linked.length > 0 && <Field label={c("当前课程连接", "Current course connection")}>
        <select className={selectClass} value={selected?.id} onChange={e => setActive(e.target.value)}>
          {visible.map(x => <option key={x.id} value={x.id}>{describe(x, connections)}</option>)}
        </select>
      </Field>}
      <div className="flex flex-wrap gap-2">
        <Link href={`/settings/embedding?${params}`} className="self-center text-primary underline underline-offset-4">
          {c("管理模型", "Manage models")}
        </Link>
        {free.length > 0 && <Button size="sm" variant="ghost" disabled={applying}
          onClick={() => { setLinking(true); setPick(""); }}>{c("关联已有课程连接", "Link an existing connection")}</Button>}
        {selected && !selected.workspace_provider_id && <Button size="sm" variant="ghost" disabled={applying}
          onClick={() => stage(selected.id, false)}>{c("解除提供方关联", "Unlink from provider")}</Button>}
        {selected && !selected.workspace_provider_id && live.includes(selected.id) &&
          <Link href={`/settings/embedding?tab=${operation}&connection=${selected.id}`} className="self-center underline underline-offset-4">
          {c("管理已关联的模型", "Manage linked models")}
        </Link>}
      </div>
    </>}
  </>;
}
