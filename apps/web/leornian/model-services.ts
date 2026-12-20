import type { Discovery, ProviderServiceOverrides } from "@/lib/model-catalog-types";
import type { ProviderSource } from "@/lib/provider-registry";

export type ModelService = keyof ProviderServiceOverrides;

export function checkedModels(discovery?: Discovery) {
  if (discovery?.status !== "connected") return [];
  const selected = new Set(discovery.selected_model_ids);
  return discovery.models.filter(item => selected.has(item.id));
}

export function modelIsChecked(discovery?: Discovery, model?: string) {
  if (!model || !discovery?.selected_model_ids) return true;
  // Manually configured IDs can be absent from the provider's listing.
  return discovery.selected_model_ids.includes(model) || !discovery.models.some(item => item.id === model);
}

export function modelIsAvailable(source: ProviderSource, model?: string) {
  return source.source.models_enabled !== false && modelIsChecked(source.source.discovery, model);
}

const knownIds: [ModelService, RegExp][] = [
  ["rerank", /(?:^|[-/_.])rerank(?:er)?(?:[-/_.]|$)/i],
  ["embedding", /(?:^|[-/_.])(?:embeddings?|embed)(?:[-/_.]|$)/i],
  ["ocr", /(?:^|[-/_.])ocr(?:[-/_.]|$)/i],
  ["stt", /(?:^|[-/_.])(?:whisper|transcribe|asr|stt|paraformer)(?:[-/_.]|$)/i],
  ["tts", /(?:^|[-/_.])(?:tts|cosyvoice)(?:[-/_.]|$)/i],
  ["imagegen", /(?:^|[-/_.])(?:dall-e|gpt-image|qwen-image|imagen|stable-diffusion|flux|wanx)(?:[-/_.]|$)/i],
  ["videogen", /(?:^|[-/_.])(?:sora|veo|kling|t2v|i2v|video-generation)(?:[-/_.]|$)/i],
];

const modelKinds = new Set<ModelService>(["llm", "embedding", "tts", "stt", "imagegen", "videogen", "ocr", "rerank"]);

function inferredServices(id: string, metadata?: readonly ModelService[]): ModelService[] {
  const declared = metadata?.map(kind => kind === "task" ? "llm" : kind).filter(kind => modelKinds.has(kind));
  // Older DashScope lists grouped text reranking with embeddings and OCR with text output.
  if (declared?.length === 1 && /^(?:.*\/)?qwen[\d.]*-/i.test(id)) {
    if (declared[0] === "embedding" && /-rerank(?:-|$)/i.test(id)) return ["rerank"];
    if (declared[0] === "llm" && /-ocr(?:-|$)/i.test(id)) return ["ocr"];
  }
  if (declared?.length) return declared;
  const match = knownIds.find(([, pattern]) => pattern.test(id));
  return match ? [match[0]] : [];
}

export function servicesForModel(source: ProviderSource, id: string): ModelService[] {
  const model = id.trim();
  if (!model) return [];
  const manual = source.source.model_services?.[model];
  if (Array.isArray(manual)) return manual;
  const discovery = source.source.discovery;
  const metadata = discovery?.status === "connected"
    ? discovery.models.find(entry => entry.id === model)?.services : undefined;
  const kinds = inferredServices(model, metadata);
  if (kinds.length) return kinds;
  const material = source.source.material_models?.filter(row => row.model === model).map(row => row.service);
  return material?.length ? material : ["llm"];
}

export function serviceCandidates(source: ProviderSource, service: ModelService): string[] {
  const { discovery, model_services, material_models, service_overrides } = source.source;
  if (service_overrides?.[service]?.enabled === false) return [];
  const ids = new Set([
    ...checkedModels(discovery).map(entry => entry.id),
    ...Object.keys(model_services ?? {}),
    ...(material_models ?? []).map(entry => entry.model),
  ]);
  return Array.from(ids).filter(id => modelIsChecked(discovery, id) && servicesForModel(source, id).includes(service));
}

export function suggestedServices(ids: string[], discovery?: Discovery, overrides: ProviderServiceOverrides = {}) {
  const result = new Set<ModelService>();
  const models = new Map(discovery?.status === "connected"
    ? discovery.models.map(model => [model.id.trim(), model.services]) : []);
  for (const id of ids) {
    for (const kind of inferredServices(id.trim(), models.get(id.trim()))) {
      if (!overrides[kind]) result.add(kind);
    }
  }
  return [...result];
}

export function detectedServices(discovery?: Discovery, source?: ProviderSource) {
  if (source?.source.model_services || source?.source.material_models?.length) {
    const ids = new Set([
      ...checkedModels(discovery).map(item => item.id),
      ...Object.keys(source.source.model_services ?? {}),
      ...(source.source.material_models ?? []).map(item => item.model),
    ]);
    return Array.from(new Set(Array.from(ids).filter(id => modelIsChecked(discovery, id))
      .flatMap(id => servicesForModel(source, id))));
  }
  if (discovery?.status !== "connected") return [];
  const selected = discovery.service_model_ids;
  const models = discovery.selected_model_ids ? checkedModels(discovery) : discovery.models ?? [];
  const ids = selected ? new Set(selected) : null;
  const services = suggestedServices(models.filter(item => !ids || ids.has(item.id)).map(item => item.id), discovery);
  if (!ids && models.length === discovery.models?.length) {
    for (const item of discovery.capabilities ?? []) {
      if (item.evidence === "metadata" && !services.includes(item.category as ModelService) &&
          modelKinds.has(item.category as ModelService)) {
        services.push(item.category as ModelService);
      }
    }
  }
  return services;
}

export function withServiceChoices(overrides: ProviderServiceOverrides = {}, choices: ModelService[]) {
  const next = { ...overrides };
  for (const service of choices) {
    if (!next[service]) next[service] = { enabled: true };
  }
  return next;
}
