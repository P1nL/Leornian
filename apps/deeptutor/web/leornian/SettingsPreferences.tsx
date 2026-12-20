"use client";

import { useTranslation } from "react-i18next";
import Link from "next/link";
import { ChartColumn, KeyRound } from "lucide-react";
import { APP_LANGUAGES, isAppLanguage } from "@/i18n/init";
import { RESPONSE_LANGUAGE_OPTIONS, useUiSettings } from "@/features/settings/store";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { providerRegistry } from "@/lib/provider-registry";
import { SettingRow, selectClass } from "@/components/settings/shared";

export function LanguageSetting({ response = false }: { response?: boolean }) {
  const { t, i18n } = useTranslation();
  const { language, responseLanguage, updateLanguage, updateResponseLanguage } = useUiSettings();
  const title = response && i18n.language.startsWith("zh") ? "回复语言" : t(response ? "Model output language" : "Interface language");
  return <SettingRow title={title} control={
    <select aria-label={title} className={`${selectClass} min-w-44`} value={response ? responseLanguage : language}
      onChange={event => {
        const value = event.currentTarget.value;
        if (response) void updateResponseLanguage(value as typeof responseLanguage);
        else if (isAppLanguage(value)) void updateLanguage(value);
      }}>
      {response ? RESPONSE_LANGUAGE_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)
        : APP_LANGUAGES.map(option => <option key={option.code} value={option.code}>{t(option.labelKey)}</option>)}
    </select>
  } />;
}

export function ModelManagementLinks({ pages }: { pages: string[] }) {
  const { draft } = useSettings();
  const { t, i18n } = useTranslation();
  const link = "inline-flex min-h-9 items-center gap-2 rounded-lg border border-border px-3 text-[13px] font-medium transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring";
  return <div className="flex flex-wrap gap-2">
    {pages.includes("usage") && <Link href="/settings/usage" className={link}>
      <ChartColumn size={15} aria-hidden />{i18n.language.startsWith("zh") ? "用量统计" : "Usage statistics"}
    </Link>}
    {pages.includes("connections") && <Link href="/settings/connections" aria-label={t("Providers")} data-tour="tour-nav-connections" className={link}>
    <KeyRound size={15} aria-hidden />{t("Providers")}<span className="tabular-nums text-muted-foreground">{providerRegistry(draft).length}</span>
    </Link>}
  </div>;
}
