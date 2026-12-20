"use client";

import { ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { SettingRow } from "@/components/settings/shared";
import { settingsItems } from "./settings-groups";
import { useSettingsLocation } from "./settings-location";

export function SettingsLinkRow({ page, title, description, focus }: {
  page: string;
  title?: string;
  description?: string;
  focus?: string;
}) {
  const { i18n } = useTranslation();
  const navigation = useSettingsLocation();
  const label = title ?? settingsItems[page][i18n.language.startsWith("zh") ? 0 : 1];
  const address = `/settings/${page}${focus ? `?focus=${encodeURIComponent(focus)}` : ""}`;
  return <button type="button" data-setting-title={label} className="dt-settings-destination"
    data-tour={`tour-nav-${page}`} onClick={() => navigation?.navigate(address)}>
    <span>{label}{description && <small>{description}</small>}</span>
    <ChevronRight size={16} aria-hidden />
  </button>;
}

export function PendingSetting({ title, description }: { title: string; description?: string }) {
  const { i18n } = useTranslation();
  return <SettingRow title={title} description={description}
    control={<span className="text-xs text-muted-foreground">{i18n.language.startsWith("zh") ? "待接入" : "Not connected"}</span>} />;
}
