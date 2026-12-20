import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import ToolsSettingsPage from "@/features/settings/sections/ToolsSettingsSection";

const { setDraft, courseRead } = vi.hoisted(() => ({ setDraft: vi.fn(), courseRead: vi.fn() }));
vi.mock("@/leornian/useCourseRead", () => ({ useCourseRead: courseRead }));
vi.mock("@/features/settings/store/SettingsStore", () => ({ useSettings: () => ({ language: "zh", draftRevision: 0 }) }));
vi.mock("@/features/settings/store/useStagedSettings", () => ({ useStagedSettings: (_key: string, value: unknown) => [value, setDraft] }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/components/settings/shared", () => ({ SettingsPageHeader: () => null }));
vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: async () => ({ ok: true, json: async () => ({ tools: [{
    name: "chat_search", description: "Search public sources", parameters: [], aliases: [], toggleable: true,
    hints: { en: { short_description: "Look up a source", when_to_use: "", input_format: "", guideline: "", note: "", aliases: [] } },
  }], enabled_optional_tools: [] }) }),
}));

it("searches both registries, but only chat tools enter the chat preference draft", async () => {
  courseRead.mockReturnValue({ data: [{ name: "lookup_public_teaching_fact", description: "Search public sources", effect: "read" }] });
  render(<ToolsSettingsPage />);
  expect(await screen.findByText("chat_search")).toBeVisible();
  expect(courseRead).toHaveBeenCalledWith("/v1/course-tools");
  const search = screen.getByRole("textbox", { name: "Search tools" });
  fireEvent.change(search, { target: { value: "public sources" } });
  expect(screen.getByText("lookup_public_teaching_fact")).toBeVisible();
  fireEvent.change(search, { target: { value: "核对" } });
  expect(screen.queryByText("chat_search")).toBeNull();
  expect(screen.queryByText(/No tools match/)).toBeNull();
  fireEvent.change(search, { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "课程可用" }));
  const course = within(screen.getByRole("region", { name: "课程可用" }));
  fireEvent.click(course.getByText("lookup_public_teaching_fact"));
  expect(course.getByText("Search public sources")).toBeVisible();
  expect(screen.queryByRole("switch")).toBeNull();
  expect(setDraft).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "聊天可用" }));
  fireEvent.click(screen.getByRole("switch"));
  expect(setDraft.mock.calls[0][0]({ enabled_tools: [] })).toEqual({ enabled_tools: ["chat_search"] });
  expect(screen.queryByText("lookup_public_teaching_fact")).toBeNull();
});
