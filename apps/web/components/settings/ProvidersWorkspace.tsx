"use client";

import { ProviderManager } from "./ProviderManager";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { REGISTRY_SERVICES, PROVIDER_SERVICES } from "@/lib/provider-registry";

export function ProvidersWorkspace() {
  const { t } = useTranslation();
  const { providers, connectionTargets, catalogEditable } = useSettings();
  if (!catalogEditable) return <p>{t("Only administrators can manage providers.")}</p>;
  const options = [
    ...new Map(
      REGISTRY_SERVICES.flatMap((service) => (providers[service] ?? [])
        .filter(p => p.value !== "none" && p.status !== "deprecated")
        .map(option => [option.value, { ...option, service }] as const)).reverse(),
    ).values(),
  ].map(option => ({ ...option, services: PROVIDER_SERVICES.filter(service =>
    providers[service]?.some(p => p.value === option.value && p.status !== "deprecated") ||
    Boolean(connectionTargets.find(target => target.provider === option.value)?.services[service]))
  })).sort((a, b) => a.label.localeCompare(b.label));
  return <ProviderManager options={options} />;
}
