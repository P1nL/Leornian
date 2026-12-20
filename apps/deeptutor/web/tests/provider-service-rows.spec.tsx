import { useState } from "react";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Catalog, CatalogConnection } from "@/lib/model-catalog-types";
import { providerRegistry } from "@/lib/provider-registry";
import { assignService, serviceOptions } from "@/leornian/service-options";
import type { SettingsContextValue } from "@/features/settings/store/SettingsStore";
import { ProviderSetup } from "@/components/settings/ProviderSetup";

const settings = vi.hoisted(() => ({ current: {} as { draft: Catalog } }));
vi.mock("@/features/settings/store/SettingsStore", () => ({ useSettings: () => settings.current }));
vi.mock("@/leornian/useCourseRead", () => ({ useCourseRead: () => ({ data: { profiles: [], connections: [] } }) }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (s: string) => s, i18n: { language: "en" } }) }));
vi.mock("@/components/settings/CodeBuddyAuthCard", () => ({ CodeBuddyAuthCard: () => null }));
vi.mock("@/components/settings/CodexOAuthCard", () => ({ CodexOAuthCard: () => null }));

function fixture(search: boolean): Catalog {
  const connection: CatalogConnection = {
    id: "source", name: "Example", provider: search ? "tavily" : "custom",
    source_service: search ? "search" : "llm", base_url: "", api_key: "***", api_version: "",
    discovery: search ? undefined : {
      status: "connected", selected_model_ids: [],
      models: [{ id: "speech", services: ["tts"] }, { id: "other-embedding" }, { id: "text-embedding-v4" }, { id: "test-ocr" }],
    },
  };
  const services = Object.fromEntries(["llm", "task", "embedding", "tts", "stt", "search", "imagegen", "videogen"]
    .map(service => [service, { profiles: [], active_profile_id: null, active_model_id: null }])) as unknown as Catalog["services"];
  return { version: 1, connections: [connection], services };
}

function Harness({ search = false }: { search?: boolean }) {
  const [draft, update] = useState(() => fixture(search));
  const existing = providerRegistry(draft)[0];
  Object.assign(settings.current, {
    draft, catalog: draft, connectionTargets: [],
    providers: { llm: [{ value: "custom", label: "Custom" }], search: [{ value: "tavily", label: "Tavily" }] },
    mutateCatalog: (edit: (next: Catalog) => void) => update(previous => {
      const next = structuredClone(previous);
      edit(next);
      return next;
    }),
  });
  return <ProviderSetup existing={existing} busy={false} onBack={vi.fn()} onCancel={vi.fn()} onCreate={vi.fn()}
    preset={{ label: existing.name, value: existing.provider, services: [], service: search ? "search" : "llm" }} />;
}

it("keeps service parameters on reselect and leaves assignment and material authorization to the homepage", () => {
  render(<Harness />);
  const list = within(screen.getByRole("group", { name: "Available models" }));
  const filter = screen.getByLabelText("Filter by service");
  fireEvent.change(filter, { target: { value: "embedding" } });
  expect(list.queryByLabelText("speech")).toBeNull();
  fireEvent.click(list.getByLabelText("text-embedding-v4"));
  const vectors = () => within(screen.getByRole("region", { name: "Embedding models" }));
  expect(vectors().getByLabelText("Dimensions")).toHaveValue(1024);
  fireEvent.click(list.getByLabelText("other-embedding"));
  const alias = vectors().getAllByLabelText("Model alias")[1];
  alias.focus();
  fireEvent.change(alias, { target: { value: "Index" } });
  expect(vectors().getAllByLabelText("Model alias")[1]).toBe(alias);
  expect(alias).toHaveFocus();
  expect(settings.current.draft.services.embedding.profiles[0]).toMatchObject({
    provider_only: true, models: [{ model: "text-embedding-v4", name: "Index", dimension: "1024" }],
  });
  expect(settings.current.draft.services.embedding.active_profile_id).toBeNull();
  fireEvent.click(list.getByLabelText("other-embedding"));
  fireEvent.click(list.getByLabelText("text-embedding-v4"));
  expect(screen.queryByRole("region", { name: "Embedding models" })).toBeNull();
  fireEvent.click(list.getByLabelText("text-embedding-v4"));
  expect(vectors().getByLabelText("Model alias")).toHaveValue("Index");
  fireEvent.change(filter, { target: { value: "" } });
  fireEvent.click(list.getByLabelText("test-ocr"));
  const ocr = within(screen.getByRole("region", { name: "Text recognition (OCR)" }));
  fireEvent.change(ocr.getByLabelText("Model alias"), { target: { value: "Pages" } });
  expect(settings.current.draft.connections?.[0].material_models).toEqual([{ service: "ocr", model: "test-ocr", name: "Pages" }]);
  expect(settings.current.draft.services.llm.profiles).toHaveLength(0);
});

it("edits a search-only connection without creating a language model", () => {
  render(<Harness search />);
  expect(screen.queryByLabelText("Model ID")).toBeNull();
  const engine = within(screen.getByRole("region", { name: "Web search" }));
  fireEvent.change(engine.getByLabelText("Engine alias"), { target: { value: "Research" } });
  const max = engine.getByLabelText("Maximum results");
  fireEvent.change(max, { target: { value: "7" } });
  fireEvent.blur(max);
  expect(settings.current.draft.services.search.profiles).toMatchObject([
    { provider: "tavily", display_name: "Research", max_results: 7, models: [], provider_only: true },
  ]);
  const { draft, providers } = settings.current as SettingsContextValue;
  const options = serviceOptions(draft, "search", [], providers);
  expect(options).toHaveLength(1);
  const search = draft.services.search;
  expect(search.active_profile_id).toBeNull();
  assignService(draft, "search", options[0], [], providers);
  expect(search.active_profile_id).toBe(search.profiles[0].id);
  expect(search.active_model_id).toBeNull();
  expect(search.profiles).toHaveLength(1);
  expect(search.profiles[0]).toMatchObject({ display_name: "Research", max_results: 7, models: [] });
  expect(search.profiles[0].provider_only).toBeUndefined();
});

it("holds connection edits until blur and rejects invalid endpoints and incomplete headers", () => {
  render(<Harness />);
  const source = () => settings.current.draft.connections![0];
  const key = screen.getByLabelText("API key");
  fireEvent.change(key, { target: { value: "replacement" } });
  expect(source().api_key).toBe("***");
  fireEvent.blur(key);
  expect(source().api_key).toBe("replacement");
  const url = screen.getByLabelText("Provider URL");
  fireEvent.change(url, { target: { value: "https://" } });
  fireEvent.blur(url);
  expect(source().base_url).toBe("");
  expect(url).toHaveValue("https://");
  fireEvent.change(url, { target: { value: "https://example.test/v1" } });
  fireEvent.blur(url);
  expect(source().base_url).toBe("https://example.test/v1");
  const headers = screen.getByLabelText("Extra headers (JSON)");
  fireEvent.change(headers, { target: { value: '{"X-Example":' } });
  fireEvent.blur(headers);
  expect(source().extra_headers).toBeUndefined();
  fireEvent.change(headers, { target: { value: '{"X-Example":"demo"}' } });
  fireEvent.blur(headers);
  expect(source().extra_headers).toEqual({ "X-Example": "demo" });
});
