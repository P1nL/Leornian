import { apiFetch, apiUrl } from "@/lib/api";
import type { Catalog } from "@/lib/model-catalog-types";

export function speechInputConfigured(catalog: Catalog) {
  const service = catalog.services?.stt;
  if (!service?.active_profile_id || !service.active_model_id) return false;
  const profile = service.profiles.find(item => item.id === service.active_profile_id && !item.provider_only);
  const model = profile?.models.find(item => item.id === service.active_model_id);
  return Boolean(model?.model?.trim());
}

export async function sharedSpeechInputConfigured() {
  const response = await apiFetch(apiUrl("/api/voice/stt-availability"), { cache: "no-store" });
  return response.ok && (await response.json()).configured === true;
}
