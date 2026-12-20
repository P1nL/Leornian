import type { Catalog, ConnectionTarget, ProviderOption, ServiceName } from "@/lib/model-catalog-types";
import { providerAdapter, providerRegistry, type ProviderSource } from "@/lib/provider-registry";
import type { components } from "./shared/course-contracts";
import type { CourseService } from "./ProviderCourseService";
import { serviceCandidates } from "./model-services";
import { availableFor, serviceOptions, type ServiceOption } from "./service-options";

type S = components["schemas"];
export type MaterialConfig = S["ModelConfiguration"];
export const materialServices = ["ocr", "embedding", "rerank"] as const;
export type MaterialService = typeof materialServices[number];
type Providers = Record<ServiceName, ProviderOption[]>;
export type CourseOption = {
  key: string;
  source: Pick<ProviderSource, "id" | "name" | "provider">;
  id: string;
  name: string;
  saved?: S["ModelProfile"];
  legacy?: boolean;
};

export async function writeMaterialSetting<T>(path: string, method: "POST" | "PATCH" | "PUT", body: unknown,
  signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/leornian/v1/${path}`, {
    method, headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify(body), signal,
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.message || `HTTP ${response.status}`);
  return result;
}

function preset(config: MaterialConfig, source: ProviderSource, service: MaterialService) {
  if (source.source.discovery?.selected_model_ids || !["qwen", "aliyun", "dashscope"].includes(source.provider)) return;
  return config.presets?.find(item => item.id === "qwen")?.model_details?.find(item => item.operation === service)?.model;
}

export function courseOptions(catalog: Catalog, config: MaterialConfig, service: CourseService) {
  const options: CourseOption[] = [];
  for (const source of providerRegistry(catalog)) {
    if (!availableFor(source, service) || ["none", "openai_codex"].includes(source.provider)) continue;
    const connection = config.connections.find(row => row.workspace_provider_id === source.id &&
      row.workspace_operation === service && !row.deleted);
    if (connection && (!connection.enabled || !connection.credential_present)) continue;
    const profiles = config.profiles.filter(profile => profile.operation === service && profile.connection_id === connection?.id);
    const candidates = new Set(serviceCandidates(source, service));
    for (const profile of profiles) {
      if (profile.enabled && profile.allow_private_material) candidates.add(profile.model);
    }
    const suggested = preset(config, source, service);
    if (suggested) candidates.add(suggested);
    for (const id of candidates) {
      if (!availableFor(source, service, id)) continue;
      const saved = profiles.find(profile => profile.model === id);
      const alias = source.source.material_models?.find(item => item.service === service && item.model === id)?.name;
      options.push({ key: JSON.stringify([source.id, id]), source, id, name: alias || saved?.label || id, saved });
    }
  }
  for (const saved of config.profiles) {
    if (saved.operation !== service || !saved.enabled || !saved.allow_private_material) continue;
    const connection = config.connections.find(row => row.id === saved.connection_id);
    if (!connection || connection.workspace_provider_id || connection.deleted || !connection.enabled || !connection.credential_present) continue;
    const source = { id: connection.id, name: connection.label, provider: "custom" };
    options.push({ key: saved.id, source, id: saved.model, name: saved.label, saved, legacy: true });
  }
  return options;
}

export function embeddingOptions(catalog: Catalog, config: MaterialConfig, targets: ConnectionTarget[], providers: Providers) {
  const options = serviceOptions(catalog, "embedding", targets, providers);
  for (const source of providerRegistry(catalog)) {
    const id = preset(config, source, "embedding");
    if (id && availableFor(source, "embedding", id) && !options.some(row => row.source.id === source.id && row.id === id)) {
      options.push({ key: JSON.stringify([source.id, "embedding", id]), source, id, name: id });
    }
  }
  return options.map(option => ({ ...option, detail: vectorDimension(option, targets, providers) }));
}

export function vectorDimension({ source, model, id }: Pick<ServiceOption, "source" | "model" | "id">,
  targets: ConnectionTarget[], providers: Providers) {
  if (model?.dimension) return String(model.dimension);
  const ref = providerAdapter(source, "embedding", targets, providers);
  const target = targets.find(item => item.provider === source.provider)?.services.embedding;
  const option = providers.embedding?.find(item => item.value === ref.binding);
  const defaults = [target, option].find(item => item?.default_model === id && item?.default_dim);
  return id === "text-embedding-v4" ? "1024" : String(defaults?.default_dim || "");
}

async function readMaterialProfile(choice: CourseOption, operation: CourseService, signal: AbortSignal) {
  const response = await fetch("/leornian/v1/model-configuration", { cache: "no-store", signal });
  if (!response.ok) throw Error(`HTTP ${response.status}`);
  const data: MaterialConfig = await response.json();
  if (choice.legacy) return data.profiles.find(row => row.id === choice.saved?.id && row.operation === operation);
  const connection = data.connections.find(row => !row.deleted && row.workspace_provider_id === choice.source.id &&
    row.workspace_operation === operation);
  return data.profiles.find(row => row.connection_id === connection?.id && row.operation === operation && row.model === choice.id);
}

export async function assignMaterialModel(config: MaterialConfig, operation: CourseService,
  choice: CourseOption, signal: AbortSignal, unavailable: string, retry: boolean) {
  const mapping = config.mappings.find(item => item.role === operation);
  let profile = retry ? await readMaterialProfile(choice, operation, signal) : choice.saved;
  if (choice.saved && !profile) throw Error(unavailable);
  if (!profile) {
    await writeMaterialSetting("workspace-models", "POST", {
      provider_id: choice.source.id, operation, allow_private_material: true,
      profile: { operation, model: choice.id, label: choice.name.slice(0, 100) },
    }, signal);
    profile = await readMaterialProfile(choice, operation, signal);
  }
  if (!profile) throw Error(unavailable);
  if (!profile.enabled || !profile.allow_private_material) {
    const { id, revision, created_at: _created, ...fields } = profile;
    profile = await writeMaterialSetting<S["ModelProfile"]>(`model-profiles/${id}?assign_roles=false`, "PATCH", {
      ...fields, expected_revision: revision, enabled: true, allow_private_material: true,
    }, signal);
  }
  if (mapping?.profile_id === profile.id) return;
  await writeMaterialSetting(`model-role-mappings/${operation}`, "PUT", {
    profile_id: profile.id, expected_profile_revision: profile.revision, expected_mapping_revision: mapping?.revision ?? 0,
  }, signal);
}
