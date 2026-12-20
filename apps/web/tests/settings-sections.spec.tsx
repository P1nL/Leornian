import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { defaultCatalog, SettingsProvider, useSettings } from "@/features/settings/store/SettingsStore";
import { parseDoc } from "@/lib/memory-graph";
import { correctMemory } from "@/leornian/SettingsProfile";
import SettingsWorkspace from "@/leornian/SettingsWorkspace";
import StarterSuggestions from "@/components/chat/home/StarterSuggestions";
import { useStarterVisibility } from "@/leornian/starter-visibility";
import { browserStorage } from "@/shared/storage";

const fixture = vi.hoisted(() => ({ request: vi.fn(), save: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiFetch: fixture.request, apiUrl: (url: string) => url }));
vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "algebra" }));
vi.mock("@/context/AppShellContext", () => ({
  useAppShell: () => ({ codeBlockTheme: "github", codeBlockShowLineNumbers: false, codeBlockWrapLongLines: false }),
}));
vi.mock("@/leornian/SettingsEnvironment", () => ({ EnvironmentSettings: () => null }));
vi.mock("@/leornian/Programming", () => ({ LocationSettings: () => null, Frame: () => null }));
vi.mock("@/lib/workspaces-api", async original => ({
  ...(await original<object>()),
  getWorkspaceCatalog: async () => ({
    root: "/workspaces",
    workspaces: [{ kind: "workspace", workspace_id: "algebra", display_name: "Algebra", path: "/workspaces/algebra",
      status: "ready", archived: false, instructions: "Examples first" }],
  }),
  saveWorkspace: fixture.save,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), useSearchParams: () => new URLSearchParams() }));
vi.mock("react-i18next", () => {
  const translation = { t: (key: string) => key, i18n: { language: "en" } };
  return { useTranslation: () => translation };
});

beforeEach(() => {
  fixture.save.mockReset();
  fixture.request.mockReset().mockImplementation(async (path: string) =>
    Response.json(path === "/api/settings" ? { catalog: defaultCatalog(), ui: { language: "en", theme: "snow" } } : {}));
});
afterEach(() => { browserStorage.removeRaw("local", "leornian.starters.algebra"); });

it.each([true, false])("corrects only the selected memory and preserves its sources (legacy=%s)", legacy => {
  const id = "m_01ARZ3NDEKTSV4RRFFQ69G5FAV";
  const marker = legacy ? `[^${id}]` : `[^1] <!--${id}-->`;
  const content = `# Notes\n## Preferences\n- Examples first ${marker}\n\n---\n\n[^${legacy ? id : 1}]: chat:lesson\n`;
  const entry = parseDoc(content).entries[0];
  expect(entry.refs).toEqual(["chat:lesson"]);
  const current = content + "\n## Another section\n";
  expect(correctMemory(current, entry, "Use $& examples")).toBe(current.replace("Examples first", () => "Use $& examples"));
  expect(correctMemory(current.replace("Examples first", "Changed"), entry, "Edit")).toBeNull();
  expect(correctMemory(current, entry, "Two\nlines")).toBeNull();
});

function WorkspaceFixture() {
  const settings = useSettings();
  return <>
    {settings.settingsSaveError && <button onClick={() => void settings.retrySettingsSave()}>Retry edit</button>}
    {!settings.settingsLoading && <SettingsWorkspace actions={null} />}
  </>;
}

it("autosaves only edited workspace fields, retaining failed edits through retry", async () => {
  fixture.save.mockRejectedValueOnce(new Error("Offline")).mockResolvedValue({});
  render(<SettingsProvider><WorkspaceFixture /></SettingsProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Workspace instructions" }));
  const editor = screen.getByRole("textbox", { name: "Workspace instructions" });
  fireEvent.change(editor, { target: { value: "One example at a time" } });
  expect(fixture.save).not.toHaveBeenCalled();
  fireEvent.blur(editor);
  const retry = await screen.findByRole("button", { name: "Retry edit" }, { timeout: 3000 });
  expect(editor).toHaveValue("One example at a time");
  fireEvent.click(retry);
  await waitFor(() => expect(fixture.save).toHaveBeenCalledTimes(2));
  expect(fixture.save.mock.calls.map(([payload, id]) => [JSON.parse(JSON.stringify(payload)), id])).toEqual([
    [{ instructions: "One example at a time" }, "algebra"],
    [{ instructions: "One example at a time" }, "algebra"],
  ]);
  await waitFor(() => expect(screen.queryByText("Retry edit")).toBeNull());
});

it("suppresses personal suggestion requests when recent activity is off and hides starter controls immediately", async () => {
  browserStorage.writeRaw("local", "leornian.starters.algebra", "no-recent");
  function Preferences() {
    const visibility = useStarterVisibility();
    return <button onClick={() => visibility.change(false, false)}>Hide</button>;
  }
  const view = render(<><Preferences /><StarterSuggestions onPick={vi.fn()} workspaceId="algebra" /></>);
  expect(view.container.querySelector(".dt-starter-menu")).not.toBeNull();
  expect(view.container.querySelector(".dt-starter-advice")).toBeNull();
  await act(async () => { fireEvent.click(screen.getByText("Hide")); });
  expect(view.container.querySelector(".dt-starter-menu")).toBeNull();
  expect(fixture.request).not.toHaveBeenCalled();
});
