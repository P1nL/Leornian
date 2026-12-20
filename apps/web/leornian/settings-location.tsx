"use client";

import { createContext, useContext, type MouseEvent } from "react";
import { legacySettingsDestination } from "@/features/settings/navigation/settings-pages";
import { resolveSettingsKey } from "@/features/settings/navigation/settings-nav";

export function settingsAddress(href: string, origin: string) {
  const target = new URL(href, origin);
  if (target.origin !== origin || !/^\/settings(?:\/[^/]+)?\/?$/.test(target.pathname)) return null;
  const legacy = target.pathname.replace(/\/$/, "") === "/settings";
  const address = legacy ? new URL(legacySettingsDestination(target.hash, target.search), origin) : target;
  const page = resolveSettingsKey(address.pathname.split("/")[2] || "general");
  const key = page === "learner-profile" ? "memory" : page;
  address.searchParams.delete("dt_workspace");
  address.searchParams.delete("workspace");
  return { key, search: address.search };
}

export function settingsLink(event: MouseEvent) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  const anchor = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
  if (!anchor || (anchor.target && anchor.target !== "_self") || anchor.hasAttribute("download")) return;
  if (settingsAddress(anchor.href, window.location.origin)) return anchor;
}

type SectionAddress = { search: string; instance: number };
export type SettingsTarget = { key: string; revision: number; detail: boolean };
export const SettingsLocation = createContext<{
  target: SettingsTarget;
  sections: Record<string, SectionAddress>;
  navigate: (href: string) => void;
  setSearch: (key: string, search: string) => void;
} | null>(null);
export const SettingsSectionKey = createContext<string | null>(null);

export function useSettingsLocation() {
  return useContext(SettingsLocation);
}

export function useSettingsSectionAddress() {
  const location = useSettingsLocation();
  const key = useContext(SettingsSectionKey);
  if (!location || !key) return null;
  return {
    search: location.sections[key]?.search ?? "",
    replaceSearch: (search: string) => location.setSearch(key, search ? `?${new URLSearchParams(search)}` : ""),
  };
}
