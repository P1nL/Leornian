"use client";

import { createContext, type ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { Button } from "@/shared/ui/Button";

export const ProviderActionHost = createContext<HTMLDivElement | null>(null);

export function SettingsSaveStatus({ provider = false, beforeSave }: {
  provider?: boolean;
  beforeSave?: ReactNode;
}) {
  const { t, i18n } = useTranslation();
  const {
    applying, saving, autoSavePending, autoSaveBlocked, settingsSaveError,
    draftState, storedDraft, toast, retrySettingsSave, applyCatalog, discardDraft, connectionDirty,
  } = useSettings();
  const reviewing = Boolean(storedDraft && draftState !== "clean");
  const busy = applying || saving;
  const manual = connectionDirty || autoSaveBlocked;
  const zh = i18n?.language?.startsWith("zh");
  const message = settingsSaveError ?? (
    busy || autoSavePending ? t("Saving settings…")
      : reviewing ? toast || t("Review your saved draft before using it.")
      : autoSaveBlocked ? t("Add the missing model ID to save your changes.")
      : manual ? "" : toast
  );
  if (!message && !manual && !provider) return null;

  return (
    <div data-tour="tour-actions" className="flex min-w-0 flex-wrap items-center justify-end gap-2">
        {message && <p role={settingsSaveError ? "alert" : "status"}
          className={settingsSaveError ? "text-xs text-red-600 dark:text-red-400" : "text-xs text-muted-foreground"}>
          {busy && <Loader2 aria-hidden size={14} className="me-1.5 inline animate-spin" />}
          {message}
        </p>}
        {(provider || reviewing || manual || settingsSaveError) && (
          <div className="flex flex-wrap gap-2">
            {(reviewing || manual || settingsSaveError) && <Button size="sm" variant="ghost" disabled={busy || autoSavePending} onClick={() => {
              if (window.confirm(zh ? "放弃所有未应用的更改？" : "Discard all unapplied changes?")) void discardDraft();
            }}>
              {t("Discard")}
            </Button>}
            {beforeSave}
            {reviewing ? (
              <Button size="sm" disabled={busy} onClick={() => void applyCatalog()}>{t("Use saved draft")}</Button>
            ) : (settingsSaveError || (connectionDirty && !provider)) && (
              <Button size="sm" disabled={busy || autoSavePending || autoSaveBlocked}
                onClick={() => void retrySettingsSave()}>
                {settingsSaveError ? t("Retry") : t("Save")}
              </Button>
            )}
          </div>
        )}
    </div>
  );
}
