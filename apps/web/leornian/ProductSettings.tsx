"use client";

import { useCallback, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { SettingsAccessProvider } from "@/features/settings/navigation/SettingsAccessProvider";
import { ModelCatalogProvider, SettingsDraftProvider, SettingsProvider, UiSettingsProvider } from "@/features/settings/store";
import SettingsMain from "@/components/settings/SettingsMain";
import { SettingsTourOverlay } from "@/components/settings/SettingsTourOverlay";
import { SETTINGS_RETURN_KEY } from "@/components/settings/SettingsReturnTracker";
import { browserStorage } from "@/shared/storage";
import { scopedUrl } from "@/lib/workspace-scope";
import { SettingsLocation, settingsAddress } from "./settings-location";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { PagePending, usePageOpening } from "./PageStage";

function SettingsOpening({ standalone, onShow, children }: {
  standalone: boolean; onShow?: () => void; children: ReactNode;
}) {
  const { settingsLoading, settingsError } = useSettings();
  const [opened, setOpened] = useState(false);
  const waiting = !opened && settingsLoading && !settingsError;
  usePageOpening(standalone && waiting);
  useLayoutEffect(() => {
    if (!waiting && !opened) {
      setOpened(true);
      onShow?.();
    }
  }, [onShow, opened, waiting]);
  return waiting ? null : children;
}

function initialLocation(href: string) {
  const address = settingsAddress(href, "http://localhost") ?? { key: "general", search: "" };
  return {
    target: { key: address.key, revision: 0, detail: Boolean(address.search) },
    sections: { [address.key]: { search: address.search, instance: 0 } },
  };
}

export default function ProductSettings({
  href, standalone = false, onDismiss, onShow,
}: {
  href: string; standalone?: boolean; onDismiss: () => void; onShow?: () => void;
}) {
  const [location, setLocation] = useState(() => {
    if (typeof window === "undefined") return initialLocation(href);
    const address = settingsAddress(href, window.location.origin);
    return initialLocation(address ? `/settings/${address.key}${address.search}` : "/settings/general");
  });
  const replaceAddress = useCallback((key: string, search: string) => {
    if (standalone) window.history.replaceState(null, "", scopedUrl(`/settings/${key}${search}`));
  }, [standalone]);
  const navigate = useCallback((nextHref: string) => {
    const address = settingsAddress(nextHref, window.location.origin);
    if (!address) return;
    const { key, search } = address;
    setLocation(previous => {
      const previousSection = previous.sections[key];
      return {
        target: { key, revision: previous.target.revision + 1, detail: Boolean(search) },
        sections: search ? {
          ...previous.sections, [key]: { search, instance: (previousSection?.instance ?? 0) + (search.startsWith("?focus=") ? 0 : 1) },
        } : previous.sections,
      };
    });
    replaceAddress(key, search);
  }, [replaceAddress]);
  const setSearch = useCallback((key: string, search: string) => {
    setLocation(previous => {
      const entry = previous.sections[key];
      if ((entry?.search ?? "") === search) return previous;
      return { ...previous, sections: { ...previous.sections, [key]: { search, instance: entry?.instance ?? 0 } } };
    });
    if (standalone && settingsAddress(window.location.href, window.location.origin)?.key === key) {
      replaceAddress(key, search);
    }
  }, [replaceAddress, standalone]);
  const navigation = useMemo(() => ({ ...location, navigate, setSearch }), [location, navigate, setSearch]);

  return <SettingsLocation.Provider value={navigation}>
    <SettingsProvider>
      <SettingsAccessProvider>
        <UiSettingsProvider>
          <ModelCatalogProvider>
            <SettingsDraftProvider>
              <SettingsOpening standalone={standalone} onShow={onShow}>
                <SettingsMain onDismiss={onDismiss}><SettingsTourOverlay /></SettingsMain>
              </SettingsOpening>
            </SettingsDraftProvider>
          </ModelCatalogProvider>
        </UiSettingsProvider>
      </SettingsAccessProvider>
    </SettingsProvider>
  </SettingsLocation.Provider>;
}

export function ProductSettingsRoute() {
  const router = useRouter();
  const [href, setHref] = useState<string | null>(null);
  useLayoutEffect(() => {
    setHref(window.location.href);
    const address = settingsAddress(window.location.href, window.location.origin);
    if (address && window.location.pathname !== `/settings/${address.key}`) {
      window.history.replaceState(null, "", scopedUrl(`/settings/${address.key}${address.search}`));
    }
  }, []);
  const dismiss = useCallback(() => {
    const stored = browserStorage.readRaw("session", SETTINGS_RETURN_KEY);
    const destination = stored?.startsWith("/") && !stored.startsWith("//") && !stored.startsWith("/settings")
      ? stored : "/";
    router.push(scopedUrl(destination), { scroll: false });
  }, [router]);
  return href ? <ProductSettings href={href} standalone onDismiss={dismiss} />
    : <PagePending />;
}
