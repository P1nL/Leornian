"use client";
import { LoadProgress } from "@/leornian/LoadProgress";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ConversationOptions } from "@/leornian/SettingsConversation";
import { useTranslation } from "react-i18next";


import { useSettings } from "@/features/settings/store/SettingsStore";
import { apiFetch, apiUrl } from "@/lib/api";
import { EXTENSION_ENDPOINTS } from "@/lib/settings-extensions";

type StarterSettings = { trace_count: number; ask_hint_enabled: boolean };

type StarterSettingsPayload = {
  settings: StarterSettings;
  bounds: { trace_count: [number, number] };
};

export default function StarterSettingsPage() {
  const { t } = useTranslation();
  const { registerExtension, pendingExtensionPayload, draftRevision } =
    useSettings();
  const [payload, setPayload] = useState<StarterSettingsPayload | null>(null);
  const [draft, setDraft] = useState<StarterSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const response = await apiFetch(
          apiUrl(EXTENSION_ENDPOINTS["chat-starters"]),
        );
        const data = (await response.json().catch(() => ({}))) as
          StarterSettingsPayload | { detail?: string };
        if (!response.ok) {
          throw new Error(
            "detail" in data && data.detail
              ? String(data.detail)
              : t("Failed to load starter settings."),
          );
        }
        if (cancelled) return;
        const next = data as StarterSettingsPayload;
        setPayload(next);
        // An edit left behind earlier in this session (or parked in a saved
        // draft) wins over the server value — leaving the page is not a way
        // to discard changes. Spread over the server value because a draft
        // parked before a field existed does not carry it.
        const pending = pendingExtensionPayload("chat-starters") as
          Partial<StarterSettings> | undefined;
        setDraft({ ...next.settings, ...pending });
      } catch (err) {
        if (!cancelled)
          setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [draftRevision, pendingExtensionPayload, t]);

  const dirty = useMemo(
    () =>
      Boolean(
        payload &&
          draft &&
          (payload.settings.trace_count !== draft.trace_count ||
            payload.settings.ask_hint_enabled !== draft.ask_hint_enabled),
      ),
    [draft, payload],
  );

  const save = useCallback(async () => {
    const current = draft;
    if (!current) return;
    setError(null);
    try {
      const response = await apiFetch(
        apiUrl(EXTENSION_ENDPOINTS["chat-starters"]),
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(current),
        },
      );
      const data = (await response.json().catch(() => ({}))) as
        StarterSettingsPayload | { detail?: string };
      if (!response.ok) {
        throw new Error(
          "detail" in data && data.detail
            ? String(data.detail)
            : t("Failed to save starter settings."),
        );
      }
      const next = data as StarterSettingsPayload;
      setPayload(next);
      window.dispatchEvent(new CustomEvent("leornian:input-hints", { detail: next.settings.ask_hint_enabled }));
      setDraft(value => value === current ? { ...next.settings } : value);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      throw err;
    }
  }, [draft, t]);

  useEffect(() => {
    registerExtension("chat-starters", { dirty, save, payload: draft });
    return () => registerExtension("chat-starters", null);
  }, [dirty, draft, save, registerExtension]);

  return <ConversationOptions draft={draft} setDraft={setDraft} loading={loading}
    error={error} bounds={payload?.bounds.trace_count} />;
}
