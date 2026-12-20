"use client";

import { useState } from "react";
import { Search, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import { availableSettings, settingsGroup, settingsItems, settingTargets } from "./settings-groups";
import { useSettingsLocation } from "./settings-location";

export default function SettingsNavigation({ activeSection, onNavigate }: { activeSection: string; onNavigate?: () => void }) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const access = useSettingsAccess();
  const { groups, agents } = availableSettings(access);
  const location = useSettingsLocation();
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase().trim();
  const active = settingsGroup(activeSection)?.key;
  const go = (key: string, focus?: string, query?: string) => {
    const search = query === "services=1" && focus ? `${query}&focus=${encodeURIComponent(focus)}`
      : query ?? (focus ? `focus=${encodeURIComponent(focus)}` : "");
    location?.navigate(`/settings/${key}${search ? `?${search}` : ""}`);
    setQuery("");
    onNavigate?.();
  };
  const hits = needle ? groups.flatMap(group => {
    const items = [...group.inline, ...group.details].filter(key => key !== "learner-profile" &&
      (group.key !== "services" || ["connections", "task-models", "usage"].includes(key)));
    const rows = items.map(key => {
      const agent = agents.find(page => page.key === key);
      const name = agent ? t(agent.label) : "";
      return [key, ...(settingsItems[key] ?? [name, name, key])];
    });
    const fields = settingTargets.filter(([key, , name]) => (items.includes(key) || key === group.key)
      && (key !== "learning" || name === "Model output language" || items.includes("memory"))
      && (name !== "Default model" || group.details.includes("llm")));
    return [...fields, ...rows].filter(row => row.slice(1, 4).join(" ").toLowerCase().includes(needle))
      .map(row => ({ group, key: row[0], title: row[zh ? 1 : 2], focus: fields.includes(row) ? row[2] : undefined, query: row[4] }));
  }) : [];
  return <nav className="dt-preferences-nav" aria-label={t("Settings sections")}>
    <div className="dt-preferences-search">
      <Search size={16} aria-hidden />
      <input type="search" value={query} placeholder={t("Search settings")} aria-label={t("Search settings")}
        onChange={event => setQuery(event.target.value)}
        onKeyDown={event => {
          if (event.key === "Escape" && query) { event.stopPropagation(); setQuery(""); }
          if (event.key === "Enter" && needle && hits[0] && !event.nativeEvent.isComposing) go(hits[0].key, hits[0].focus, hits[0].query);
        }} />
      {query && <button type="button" aria-label={t("Clear")} onClick={() => setQuery("")}><X size={14} /></button>}
    </div>
    <div className="min-h-0 overflow-y-auto">
      {needle ? hits.length ? hits.map(({ group, key, title, focus, query }) => (
        <button type="button" key={`${key}:${focus ?? ""}`} className="dt-preferences-link" onClick={() => go(key, focus, query)}>
          <span>{title}<small>{zh ? group.zh : t(group.en)}</small></span>
        </button>
      )) : <p className="p-3 text-sm text-muted-foreground">{zh ? "没有匹配的设置" : "No matching settings"}</p>
        : groups.map(({ key, icon: Icon, zh: label, en }) => (
          <button type="button" key={key} className="dt-preferences-link" data-tour={`tour-nav-${key}`}
            aria-current={key === active ? "page" : undefined} onClick={() => go(key)}>
            <Icon size={17} strokeWidth={1.7} aria-hidden />{zh ? label : t(en)}
          </button>
        ))}
    </div>
  </nav>;
}
