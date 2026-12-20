import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CapabilityAccessProvider } from "@/components/access/CapabilityAccessContext";
import StandaloneComposer from "@/components/chat/home/StandaloneComposer";
import { initI18n } from "@/i18n/init";
import { listLLMOptions } from "@/lib/llm-options";

initI18n("en");
const recorder = vi.hoisted(() => ({ state: "idle", error: null, toggle: vi.fn() }));
const settings = vi.hoisted(() => ({ services: {} as Record<string, unknown>, admin: true, shared: false }));
vi.mock("@/lib/api", async original => ({
  ...await original<typeof import("@/lib/api")>(),
  apiUrl: (url: string) => url,
  apiFetch: async (url: string) => {
    if (url.endsWith("/api/settings")) return Response.json(settings.admin ? { catalog: { services: settings.services } } : {});
    if (url.endsWith("/api/voice/stt-availability")) return Response.json({ configured: settings.shared });
    return Response.json({});
  },
}));
vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: async () => null,
  saveWorkspaceDraft: async () => undefined,
}));
vi.mock("@/hooks/useVoiceRecorder", () => ({ useVoiceRecorder: () => recorder }));
vi.mock("@/lib/llm-options", async original => ({
  ...await original<typeof import("@/lib/llm-options")>(), listLLMOptions: vi.fn(),
}));
vi.mock("@/features/knowledge/api/catalog", async original => ({
  ...await original<typeof import("@/features/knowledge/api/catalog")>(), listKnowledgeBases: async () => [],
}));

beforeEach(() => {
  recorder.state = "idle";
  settings.services = {};
  settings.admin = true;
  settings.shared = false;
  vi.mocked(listLLMOptions).mockResolvedValue({ options: [], active: null });
});

const voice = () => screen.queryByRole("button", { name: "Record voice" });
const chat = <CapabilityAccessProvider>
  <StandaloneComposer hasMessages={false} isStreaming={false} onSubmit={vi.fn()} onCancelStreaming={vi.fn()} />
</CapabilityAccessProvider>;
const service = { active_profile_id: "profile", active_model_id: "speech",
  profiles: [{ id: "profile", models: [{ id: "speech", model: "voice" }] }] };

it("keeps recording hidden with only a language model and text-to-speech", async () => {
  settings.services = { tts: service, stt: { ...service, active_model_id: null } };
  const active = { profile_id: "profile", model_id: "model" };
  vi.mocked(listLLMOptions).mockResolvedValue({
    active, options: [{ ...active, profile_name: "Local", model_name: "Demo", model: "demo",
      provider: "local", is_active_default: true }],
  });
  await act(async () => { render(chat); });
  expect(voice()).toBeNull();
  settings.services.stt = service;
  await act(async () => { window.dispatchEvent(new Event("leornian:catalog-saved")); });
  expect(await screen.findByRole("button", { name: "Record voice" })).toBeVisible();
});

it("uses the shared speech service without requiring catalog access or a chat model", async () => {
  settings.admin = false;
  settings.shared = true;
  render(chat);
  expect(voice()).toBeNull();
  expect(await screen.findByRole("button", { name: "Record voice" })).toBeVisible();
  settings.shared = false;
  await act(async () => { window.dispatchEvent(new Event("focus")); });
  await waitFor(() => expect(voice()).toBeNull());
});

it("uses speech recognition in study and keeps an active recording stoppable", async () => {
  settings.services = { stt: service };
  const course = () => <CapabilityAccessProvider><StandaloneComposer hasMessages editor={{
    value: "", change: vi.fn(), submit: vi.fn(), upload: vi.fn(),
    disabled: false, sendDisabled: false, maxLength: 100, modelControl: null,
    accept: "", fileDescription: "", fileCount: 0,
  }} /></CapabilityAccessProvider>;
  const view = render(course());
  expect(voice()).toBeNull();
  expect(await screen.findByRole("button", { name: "Record voice" })).toBeVisible();
  recorder.state = "recording";
  settings.services = {};
  await act(async () => { window.dispatchEvent(new Event("leornian:catalog-saved")); });
  expect(screen.getByRole("button", { name: "Stop recording" })).toBeEnabled();
  recorder.state = "idle";
  view.rerender(course());
  expect(voice()).toBeNull();
});
