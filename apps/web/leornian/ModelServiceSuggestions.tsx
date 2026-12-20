"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { providerServiceSupport, SERVICE_TITLES, type ProviderSource } from "@/lib/provider-registry";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { suggestedServices } from "./model-services";

function useSuggestions(source: ProviderSource | undefined) {
  const { connectionTargets, providers } = useSettings();
  return (models: string[]) => source ? suggestedServices(models, source.source.discovery, source.source.service_overrides)
    .filter(service => service === "ocr" || service === "rerank" ||
      !providerServiceSupport(source, service, connectionTargets, providers).enabled) : [];
}

export function useServiceSuggestions(source: ProviderSource | undefined, models: string[]) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [excluded, setExcluded] = useState<string[]>([]);
  const suggestions = useSuggestions(source)(models);
  const choices = suggestions.filter(service => !excluded.includes(`${source?.id}:${service}`));
  const control = suggestions.length > 0 && <fieldset className="my-3 space-y-2 text-[13px]">
      <legend className="mb-1 font-medium">{zh ? "根据所选模型预选服务" : "Services suggested for these models"}</legend>
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {suggestions.map(service => <label key={service} className="flex items-center gap-2">
          <input type="checkbox" checked={choices.includes(service)}
            onChange={event => {
              const id = `${source?.id}:${service}`;
              setExcluded(event.target.checked ? excluded.filter(key => key !== id) : [...excluded, id]);
            }} />
          {service === "ocr" ? "OCR" : service === "rerank" ? (zh ? "检索重排" : "Reranking") : t(SERVICE_TITLES[service])}
        </label>)}
      </div>
    </fieldset>;
  return { choices, control };
}
