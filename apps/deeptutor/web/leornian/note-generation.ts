"use client";

import { createContext, useEffect, useState } from "react";
import type { LLMSelection } from "@/features/chat/model/protocol";
import { apiFetch, apiUrl } from "@/lib/api";

type Availability = {
  chat: boolean;
  imagegen: "ready" | "model_missing" | "tool_disabled";
};

export type GenerationStatus = Availability | "loading" | "error";

export const NoteGenerationStatus = createContext<GenerationStatus>("loading");

export function useNoteGenerationStatus(selection: LLMSelection | null, enabled: boolean): GenerationStatus {
  const profileId = selection?.profile_id;
  const modelId = selection?.model_id;
  const key = JSON.stringify([profileId, modelId]);
  const [result, setResult] = useState<{ key: string; status: GenerationStatus }>();

  useEffect(() => {
    if (!enabled) return;
    const params = new URLSearchParams();
    if (profileId) params.set("profile_id", profileId);
    if (modelId) params.set("model_id", modelId);
    const suffix = params.size ? `?${params}` : "";
    let request: AbortController | undefined;
    const refresh = () => {
      request?.abort();
      const controller = new AbortController();
      request = controller;
      void apiFetch(apiUrl(`/api/documents/generation-availability${suffix}`), {
        cache: "no-store",
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]),
      }).then(async response => {
        if (!response.ok) throw new Error("Generation settings unavailable");
        return await response.json() as Availability;
      }).then(
        status => { if (!controller.signal.aborted) setResult({ key, status }); },
        () => { if (!controller.signal.aborted) setResult({ key, status: "error" }); },
      );
    };
    const onFocus = () => {
      setResult({ key, status: "loading" });
      refresh();
    };
    refresh();
    window.addEventListener("focus", onFocus);
    return () => {
      request?.abort();
      window.removeEventListener("focus", onFocus);
    };
  }, [enabled, key, modelId, profileId]);

  return enabled && result?.key === key ? result.status : "loading";
}

export function noteGenerationIssue(kind: string, status: GenerationStatus): string | null {
  if (status === "loading") return "Checking generation settings…";
  if (status === "error") return "Could not check generation settings. Reopen the note to try again.";
  if (!status.chat) return "Choose a language model to generate content.";
  if (kind === "image" && status.imagegen !== "ready") {
    return status.imagegen === "tool_disabled"
      ? "Enable image generation in Tools settings."
      : "Select an image model in Media Generation settings.";
  }
  return null;
}
