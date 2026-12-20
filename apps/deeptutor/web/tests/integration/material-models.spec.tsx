import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { providerRegistry, REGISTRY_SERVICES } from "@/lib/provider-registry";
import type { Catalog } from "@/lib/model-catalog-types";
import MaterialSettingsPage from "@/features/settings/sections/models/EmbeddingSettingsSection";
import MaterialAssignments from "@/leornian/MaterialAssignments";
import { ServiceTest } from "@/leornian/ServiceTest";

initI18n("en");
const settings = vi.hoisted(() => ({
  catalogEditable: true, providers: {}, catalog: { connections: [{
    id: "account", name: "Saved account", provider: "custom",
    service_overrides: { embedding: { enabled: true }, ocr: { enabled: true }, rerank: { enabled: true } },
    discovery: { models: [{ id: "listed-model" }] },
  }], services: {} },
}));
settings.catalog.services = {
  ...Object.fromEntries(REGISTRY_SERVICES.map(key => [key, { profiles: [] }])),
  embedding: { profiles: [{ id: "original", name: "Saved account", provider_ref: { connection_id: "account" },
    models: [{ id: "vector", model: "vector-id", name: "Saved embedding", dimension: "768" }] }] },
};
vi.mock("@/features/settings/store/SettingsStore", () => ({ useSettings: () => ({
  ...settings, draft: settings.catalog, connectionTargets: [], modelTests: {}, testRunning: null,
}) }));
vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "home" }));
vi.mock("@/leornian/course-host", () => ({ connectLearner: async () => "actor", courseHost: () => ({}) }));
vi.mock("@/leornian/Programming", () => ({ Frame: () => null }));
vi.mock("@/features/knowledge/api/engines", () => ({ getEmbeddingUsage: async () => [] }));
const address = vi.hoisted(() => ({ search: "", replaceSearch: vi.fn() }));
vi.mock("@/leornian/settings-location", () => ({ useSettingsSectionAddress: () => address }));

afterEach(() => { vi.unstubAllGlobals(); address.search = ""; });

it("saves a timeout and tests an unassigned OCR candidate without authorizing learner materials", async () => {
  const source = providerRegistry(settings.catalog as unknown as Catalog)[0];
  const connection = { id: "link", workspace_provider_id: source.id, workspace_operation: "ocr",
    enabled: true, credential_present: true, revision: 4 };
  let profile: Record<string, unknown> | undefined;
  const writes: string[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const path = url.replace("/leornian/v1/", "");
    if (path === "model-configuration") return Response.json({
      profiles: profile ? [profile] : [], connections: profile ? [connection] : [], mappings: [],
    });
    if (path === "model-connection-tests") return Response.json([]);
    const data = JSON.parse(String(init.body));
    writes.push(path);
    if (path === "workspace-models") {
      expect(data.allow_private_material).toBe(false);
      profile = { ...data.profile, id: "scan", connection_id: "link", allow_private_material: false, revision: 1, enabled: true };
      return Response.json(connection);
    }
    if (path === "model-profiles/scan?assign_roles=false") {
      expect(data).toMatchObject({ allow_private_material: false, expected_revision: 1, timeout_seconds: 120 });
      profile = { ...profile, timeout_seconds: data.timeout_seconds, revision: 2 };
      return Response.json(profile);
    }
    if (path === "model-connections/link/tests") {
      expect(data).toEqual({ expected_connection_revision: 4, profile_id: "scan", allow_billable: true });
      return Response.json({ id: "receipt" });
    }
    throw Error(path);
  });
  render(<ServiceTest source={source} service="ocr" materialModel="scan" />);
  const timeout = await screen.findByLabelText("Timeout (seconds)");
  fireEvent.change(timeout, { target: { value: "5" } });
  fireEvent.blur(timeout);
  expect(writes).toEqual([]);
  fireEvent.change(timeout, { target: { value: "90" } });
  fireEvent.blur(timeout);
  await waitFor(() => expect(profile?.timeout_seconds).toBe(90));
  await waitFor(() => expect(timeout).toBeEnabled());
  fireEvent.change(timeout, { target: { value: "120" } });
  fireEvent.blur(timeout);
  await waitFor(() => expect(profile?.timeout_seconds).toBe(120));
  const test = screen.getByRole("button", { name: "Start test (charges may apply)" });
  await waitFor(() => expect(test).toBeEnabled());
  fireEvent.click(test);
  await waitFor(() => expect(writes).toEqual([
    "workspace-models", "model-profiles/scan?assign_roles=false", "model-connections/link/tests",
  ]));
});

it("offers material models by service and requests permission only when assigning a new destination", async () => {
  const accounts = settings.catalog.connections;
  accounts.push({ ...accounts[0], id: "bailian", name: "Bailian", provider: "dashscope" });
  const config = {
    capabilities: ["explicit-role-assignment.v1"], profiles: [], connections: [], mappings: [],
    presets: [{ id: "qwen", model_details: [
      { operation: "ocr", model: "qwen3.5-ocr" }, { operation: "embedding", model: "text-embedding-v4" },
      { operation: "rerank", model: "qwen3-rerank" },
    ] }],
  };
  const calls = vi.fn(async (_url: string, _init?: RequestInit) => Response.json(config));
  vi.stubGlobal("fetch", calls);
  try {
    render(<MaterialAssignments />);
    const panel = within(screen.getByRole("region", { name: "Material models" }));
    fireEvent.click(await panel.findByRole("combobox", { name: "Embedding model" }));
    expect(panel.queryByRole("option", { name: /qwen3.5-ocr/ })).toBeNull();
    fireEvent.change(panel.getByRole("searchbox"), { target: { value: "bailian" } });
    expect(panel.getAllByRole("option")).toHaveLength(1);
    fireEvent.click(panel.getByRole("option", { name: "Bailian · text-embedding-v4" }));
    expect(panel.getByLabelText("Dimensions")).toHaveValue(1024);
    fireEvent.change(panel.getByLabelText("Dimensions"), { target: { value: "0" } });
    expect(panel.getByRole("button", { name: "Allow and use" })).toBeDisabled();
    fireEvent.click(panel.getByRole("button", { name: "Cancel" }));
    for (const [title, name] of [["Text recognition (OCR)", "qwen3.5-ocr"], ["Reranking", "qwen3-rerank"]]) {
      fireEvent.click(panel.getByRole("combobox", { name: title }));
      fireEvent.click(panel.getByRole("option", { name: `Bailian · ${name}` }));
      expect(panel.getByRole("button", { name: "Allow and use" })).toBeEnabled();
      fireEvent.click(panel.getByRole("button", { name: "Cancel" }));
    }
    expect(calls.mock.calls.every(args => args[0] === "/leornian/v1/model-configuration" && !args[1]?.method)).toBe(true);
  } finally {
    accounts.pop();
  }
});

it("grants a tested profile access once and retries only its failed assignment", async () => {
  const account = settings.catalog.connections[0];
  const provider = { ...account, id: "tested", name: "Tested", material_models: [
    { service: "ocr", model: "scan", name: "Fast scan" },
  ] };
  settings.catalog.connections.push(provider);
  const profile = { id: "a", connection_id: "conn", enabled: true, model: "scan", operation: "ocr",
    label: "Fast scan", revision: 6, allow_private_material: false, timeout_seconds: 140 };
  const config = { capabilities: ["explicit-role-assignment.v1"], profiles: [profile], mappings: [] as object[],
    connections: [{ id: "conn", enabled: true, credential_present: true,
      workspace_provider_id: "connection:tested", workspace_operation: "ocr" }] };
  const writes: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith("model-configuration")) return Response.json(config);
    writes.push(url);
    const data = JSON.parse(String(init.body));
    if (init.method === "PATCH") {
      expect(data).toMatchObject({ allow_private_material: true, expected_revision: 6, timeout_seconds: 140 });
      Object.assign(profile, { allow_private_material: true, revision: 7 });
      return Response.json(profile);
    }
    if (writes.length === 2) return Response.json({ message: "Mapping changed" }, { status: 409 });
    expect(data).toMatchObject({ expected_profile_revision: 7, profile_id: "a" });
    config.mappings.push({ role: "ocr", profile_id: "a", revision: 1 });
    return Response.json(config.mappings[0]);
  }));
  try {
    render(<MaterialAssignments />);
    fireEvent.click(await screen.findByRole("combobox", { name: "Text recognition (OCR)" }));
    fireEvent.click(screen.getByRole("option", { name: "Tested · Fast scan" }));
    expect(writes).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Allow and use" }));
    await screen.findByText("Mapping changed");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Retry" })).toBeNull());
    expect(writes).toEqual(["/leornian/v1/model-profiles/a?assign_roles=false",
      "/leornian/v1/model-role-mappings/ocr", "/leornian/v1/model-role-mappings/ocr"]);
  } finally {
    settings.catalog.connections.pop();
  }
});

it("keeps embedding links and independently creates, assigns and tests a material model", async () => {
  address.search = "?profile=original&model=vector";
  const writes: { path: string; data: Record<string, unknown> }[] = [];
  const connection = { id: "linked", workspace_provider_id: "connection:account", workspace_operation: "ocr",
    enabled: true, credential_present: true, revision: 7 };
  const config = { profiles: [] as object[], connections: [] as object[], mappings: [] as object[],
    capabilities: ["explicit-role-assignment.v1"] };
  const tests: object[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    const path = url.replace("/leornian/v1/", "");
    if (path === "model-configuration") return Response.json(config);
    if (path === "model-connection-tests") return Response.json(tests);
    const data = JSON.parse(String(init.body));
    writes.push({ path, data });
    if (path === "workspace-models") {
      config.connections.push(connection);
      return Response.json(connection);
    }
    if (path === "model-profiles?assign_roles=false") {
      const profile = { ...data, id: "scan", revision: 3 };
      config.profiles.push(profile);
      return Response.json(profile);
    }
    if (path === "model-role-mappings/ocr") {
      config.mappings.push({ role: "ocr", profile_id: "scan", revision: 1 });
      return Response.json(config.mappings[0]);
    }
    if (path === "model-connections/linked/tests") {
      tests.push({ id: "one", status: "unknown", connection_id: "linked", profile_id: "scan", created_at: new Date().toISOString() });
      return Response.json(tests[0]);
    }
    throw Error(path);
  }));
  render(<MaterialSettingsPage />);
  const embedding = await screen.findByRole("region", { name: "Model settings" });
  expect(within(embedding).getByRole("combobox", { name: "Model ID" })).toHaveValue("vector-id");
  expect(within(embedding).getByLabelText("Dimensions")).toHaveValue("768");
  const testPanel = within(embedding).getByRole("region", { name: "Model connection test" });
  fireEvent.keyDown(screen.getByRole("tab", { name: "Embedding models" }), { key: "ArrowLeft" });
  expect(address.replaceSearch).toHaveBeenCalledWith("tab=ocr");
  const ocr = within(screen.getByRole("tabpanel"));
  fireEvent.click(await ocr.findByRole("button", { name: "Add model" }));
  expect(ocr.getByRole("region", { name: "Add model" })).toBeVisible();
  const field = await ocr.findByRole("combobox", { name: "Model ID" });
  expect(ocr.getByLabelText("Configured provider")).toHaveValue("connection:account");
  fireEvent.change(field, { target: { value: "scan-text" } });
  expect(ocr.queryByRole("checkbox", { name: /Enable model|Allow sending learning materials/ })).toBeNull();
  fireEvent.click(screen.getByRole("tab", { name: "Reranking" }));
  fireEvent.click(await within(screen.getByRole("tabpanel")).findByRole("button", { name: "Add model" }));
  expect(await within(screen.getByRole("tabpanel")).findByRole("combobox", { name: "Model ID" })).toHaveValue("");
  fireEvent.click(screen.getByRole("tab", { name: /OCR/ }));
  expect(field).toHaveValue("scan-text");
  expect(writes).toEqual([]);
  fireEvent.click(ocr.getByRole("button", { name: "Save model" }));
  const assign = await ocr.findByRole("button", { name: "Set as default" });
  await waitFor(() => expect(assign).toBeEnabled());
  const detail = ocr.getByRole("region", { name: "Model settings" });
  expect(detail.className).toBe(embedding.className);
  expect(within(detail).getByRole("region", { name: "Model connection test" }).className).toBe(testPanel.className);
  expect(ocr.queryByLabelText("Dimensions")).toBeNull();
  expect(within(detail).getByText("Provider model list")).toBeVisible();
  expect(writes.map(entry => entry.path)).toEqual(["workspace-models", "model-profiles?assign_roles=false"]);
  expect(writes[0].data).toEqual({ provider_id: "connection:account", operation: "ocr" });
  expect(writes[1].data).toMatchObject({ connection_id: "linked", operation: "ocr", roles: ["ocr"],
    enabled: true, allow_private_material: true, model: "scan-text" });
  fireEvent.click(assign);
  await waitFor(() => expect(ocr.queryByRole("button", { name: "Set as default" })).toBeNull());
  expect(writes[2]).toEqual({ path: "model-role-mappings/ocr", data: {
    profile_id: "scan", expected_profile_revision: 3, expected_mapping_revision: 0,
  } });
  const test = ocr.getByRole("button", { name: "Start test (charges may apply)" });
  expect(ocr.queryByRole("checkbox")).toBeNull();
  expect(test).toBeEnabled();
  expect(writes).toHaveLength(3);
  fireEvent.click(test);
  expect(test).toBeDisabled();
  fireEvent.click(test);
  await ocr.findByText(/Test history .*Unknown result/);
  expect(ocr.getByRole("button", { name: "Retest (charges may apply)" })).toBeEnabled();
  expect(writes[3].data).toEqual({ profile_id: "scan", expected_connection_revision: 7, allow_billable: true });
  expect(writes).toHaveLength(4);
});

it("enables a linked reranker and permits materials only when the user saves it", async () => {
  address.search = "?tab=rerank&connection=legacy";
  const config = {
    capabilities: ["explicit-role-assignment.v1"], protocols: [{ id: "cohere_v2", operations: ["rerank"] }],
    profiles: [{ id: "ranking", label: "Ranking A", model: "rerank-a", operation: "rerank", connection_id: "legacy",
      enabled: false, revision: 2, timeout_seconds: 300, allow_private_material: false }],
    connections: [{ id: "legacy", label: "Existing account", protocol: "cohere_v2", base_url: "https://example.org",
      enabled: true, credential_present: true }], mappings: [{ role: "rerank", profile_id: "ranking" }],
  };
  const writes: object[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url.endsWith("model-configuration")) return Response.json(config);
    if (url.endsWith("model-connection-tests")) return Response.json([]);
    const data = JSON.parse(String(init.body));
    writes.push({ url, method: init.method, data });
    Object.assign(config.profiles[0], data, { revision: 3 });
    return Response.json(config.profiles[0]);
  }));
  render(<MaterialSettingsPage />);
  expect(screen.getByRole("tab", { selected: true })).toHaveTextContent("Reranking");
  expect(await screen.findByRole("combobox", { name: "Model ID" })).toHaveValue("rerank-a");
  expect(screen.getByLabelText("Configured provider")).toHaveValue("legacy");
  expect(writes).toEqual([]);
  expect(screen.queryByRole("checkbox")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save model" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Save model" })).toBeNull());
  expect(writes).toEqual([{ url: "/leornian/v1/model-profiles/ranking?assign_roles=false", method: "PATCH",
    data: expect.objectContaining({ connection_id: "legacy", expected_revision: 2, enabled: true, allow_private_material: true }) }]);
  expect(screen.queryByRole("button", { name: "Set as default" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Add model" }));
  expect(screen.getByRole("region", { name: "Add model" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByRole("combobox", { name: "Model ID" })).toHaveValue("rerank-a");
  await waitFor(() => expect(screen.getByRole("button", { name: "Start test (charges may apply)" })).toBeEnabled());
  expect(writes).toHaveLength(1);
});
