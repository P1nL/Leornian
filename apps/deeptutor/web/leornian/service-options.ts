import type {
  Catalog, CatalogModel, CatalogProfile, ConnectionTarget, ProviderOption, ServiceName,
} from "@/lib/model-catalog-types";
import {
  modelProvider, providerAdapter, providerRegistry, providerServiceSupport, stageRegistryAction, type ProviderSource,
} from "@/lib/provider-registry";
import { randomUuid } from "@/lib/random-uuid";
import { voiceModelOptions } from "@/lib/voice-settings";
import { modelIsAvailable, serviceCandidates, type ModelService } from "./model-services";

export type WorkspaceService = Exclude<ServiceName, "llm" | "task">;
type Providers = Record<ServiceName, ProviderOption[]>;

export function createServiceProfile(source: ProviderSource, service: WorkspaceService, id: string,
  targets: ConnectionTarget[], providers: Providers): { profile: CatalogProfile; model?: CatalogModel } {
  const ref = providerAdapter(source, service, targets, providers);
  const profile: CatalogProfile = {
    id: `${service}-profile-${randomUuid()}`, name: source.name, binding: ref.binding, provider_ref: ref,
    api_key: "", base_url: "", api_version: "", models: [],
  };
  if (service === "search") {
    profile.provider = ref.binding;
    profile.display_name = source.name;
    return { profile };
  }
  const model: CatalogModel = {
    id: `${service}-model-${randomUuid()}`, name: id, model: id, provider_ref: ref,
  };
  if (service === "tts") {
    const target = providers.tts?.find(item => item.value === ref.binding);
    model.response_format = voiceModelOptions(target?.voice_options, id)?.formats[0] || "mp3";
  }
  profile.models.push(model);
  return { profile, model };
}

export function availableFor(source: ProviderSource, service: ModelService, id?: string) {
  const types = id ? source.source.model_services?.[id] : undefined;
  return source.source.service_overrides?.[service]?.enabled !== false && modelIsAvailable(source, id) &&
    (!types || types.includes(service));
}

export type ServiceOption = {
  key: string;
  name: string;
  source: ProviderSource;
  id: string;
  profile?: CatalogProfile;
  model?: CatalogModel;
};

export function serviceOptions(catalog: Catalog, service: WorkspaceService, targets: ConnectionTarget[], providers: Providers) {
  const options: ServiceOption[] = [];
  for (const profile of catalog.services[service].profiles) {
    if (profile.provider_only && !profile.provider_ref) continue;
    for (const model of service === "search" ? [undefined] : profile.models) {
      const source = modelProvider(catalog, service, profile, model);
      if (!source || !availableFor(source, service, model?.model) || (model && !model.model.trim())) continue;
      options.push({
        key: model ? `${service}:${profile.id}:${model.id}` : `${service}:${profile.id}`,
        source, profile, model, id: model?.model ?? "",
        name: model?.name || model?.model || profile.display_name || profile.name,
      });
    }
  }
  for (const source of providerRegistry(catalog)) {
    if (!availableFor(source, service) || ["none", "openai_codex"].includes(source.provider)) continue;
    const saved = new Set(options.filter(option => option.source.id === source.id).map(option => option.id));
    const ids = service === "search"
      ? providerServiceSupport(source, service, targets, providers).enabled ? [""] : []
      : serviceCandidates(source, service);
    for (const id of ids) {
      if (saved.has(id) || !availableFor(source, service, id)) continue;
      options.push({ key: JSON.stringify([source.id, service, id]), source, id, name: id || source.name });
    }
  }
  return options;
}

export function assignService(catalog: Catalog, service: WorkspaceService, option: ServiceOption,
  targets: ConnectionTarget[], providers: Providers, dimension?: string) {
  const bucket = catalog.services[service];
  let profile = bucket.profiles.find(row => row.id === option.profile?.id);
  let model = profile?.models.find(row => row.id === option.model?.id);
  if (!profile) {
    if (option.profile) return;
    ({ profile, model } = createServiceProfile(option.source, service, option.id, targets, providers));
    bucket.profiles.push(profile);
  }
  delete profile.provider_only;
  if (model && dimension) model.dimension = dimension;
  stageRegistryAction(catalog, { kind: "default", service, profile_id: profile.id, model_id: model?.id });
}
