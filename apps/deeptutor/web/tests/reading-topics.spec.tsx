import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";
import { ReadingLibraryPage } from "@/components/reading/library/ReadingLibrary";
import { AddMaterialsDialog } from "@/components/reading/library/AddMaterialsDialog";
import type { ReadingLibraryMaterial } from "@/lib/reading-workspace-api";

const controls = vi.hoisted(() => ({
  router: { push: vi.fn(), replace: vi.fn() },
  open: vi.fn(), add: vi.fn(), create: vi.fn(), list: vi.fn(), links: vi.fn(),
  translate: (key: string) => key,
}));
vi.mock("next/navigation", () => ({
  useRouter: () => controls.router, usePathname: () => "/learning/reading", useSearchParams: () => new URLSearchParams(),
}));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: controls.translate, i18n: { language: "en" } }) }));
vi.mock("@/components/learning/create-request", () => ({ requestedLearningCreation: () => false, useCreateRequest: () => {} }));
vi.mock("@/components/watching/WatchingBrowser", () => ({ WatchingBrowser: () => null }));
vi.mock("@/lib/learning-library", async original => ({ ...await original<object>(), learningLibrary: controls.list }));
vi.mock("@/lib/reading-workspace-api", async original => ({
  ...await original<object>(), openReadingDocument: controls.open, addReadingWorkspaceMaterial: controls.add,
  createReadingWorkspace: controls.create, importLibraryLinks: controls.links,
  checkReadingDuplicates: async () => [], listReadingLibraryMaterials: async () => ({ materials: [] }),
}));

const reader = { workspace_id: "rd_internal", title: "Private reader" };
const topic = { workspace_id: "rw_topic", title: "Research", content_workspace_id: "mine" };
const paper: ReadingLibraryMaterial = {
  material_id: "one", title: "Paper A", filename: "paper.pdf", content_workspace_id: "mine",
  status: "ready", source_kind: "file", render_mode: "pdf", created_at: 100,
  content_id: "one", source_url: "", mime: "application/pdf", cover_url: "", duration_seconds: 0,
  progress: 100, error_code: "", error_detail: "", updated_at: 100, last_opened_at: 0,
  collections: [reader, topic],
};
const notes = { ...paper, material_id: "two", title: "Notes B", collections: [reader] };

beforeEach(() => {
  vi.clearAllMocks();
  controls.open.mockResolvedValue("rd_internal");
  controls.list.mockImplementation(async kind => ({ items: kind === "materials" ? [paper, notes] : [
    { ...reader, tabs: [{ material: notes }] },
    { ...topic, tabs: [{ material: paper }], updated_at: 100 },
  ] }));
});

it("opens the clicked material instead of its first topic and treats a private reader as unassigned", async () => {
  render(<MaterialLibraryPage />);
  fireEvent.click(await screen.findByText("Paper A"));
  await waitFor(() => expect(controls.router.push).toHaveBeenCalledWith("/learning/reading/rd_internal?dt_workspace=mine"));
  expect(controls.open).toHaveBeenCalledWith("one", "mine");
  expect(screen.queryByText("Private reader")).toBeNull();
  fireEvent.click(screen.getByText("Not in a collection"));
  expect(screen.queryByText("Paper A")).toBeNull();
  expect(screen.getByText("Notes B")).toBeVisible();
});

it("selects across rows and adds only missing materials to a topic", async () => {
  render(<MaterialLibraryPage />);
  fireEvent.click(await screen.findByText("reading.selectForTopic"));
  fireEvent.click(screen.getByText("Paper A"));
  fireEvent.click(screen.getByText("Notes B"));
  expect(controls.open).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "reading.addSelection" }));
  fireEvent.click(screen.getByRole("button", { name: /^Research/ }));
  await waitFor(() => expect(controls.add).toHaveBeenCalledWith("rw_topic", "two", false, "mine"));
  expect(controls.add).toHaveBeenCalledTimes(1);
});

it("creates a topic from the selected originals without re-uploading them", async () => {
  controls.create.mockResolvedValue(topic);
  render(<AddMaterialsDialog mode="create" initialMaterials={[paper, notes]} onClose={vi.fn()} onDone={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Create and start reading" }));
  await waitFor(() => expect(controls.create).toHaveBeenCalledWith({ title: "Paper A", material_ids: ["one", "two"] }));
  expect(controls.add).not.toHaveBeenCalled();
});

it("opens a single link upload without creating a topic", async () => {
  controls.links.mockResolvedValue(["web"]);
  render(<MaterialLibraryPage />);
  await screen.findByText("Paper A");
  fireEvent.click(screen.getByRole("button", { name: "Upload material" }));
  const link = screen.getByPlaceholderText(/or paste a link/);
  fireEvent.change(link, { target: { value: "https://example.org/article" } });
  fireEvent.keyDown(link, { key: "Enter" });
  fireEvent.click(screen.getByRole("button", { name: "reading.uploadAndOpen" }));
  await waitFor(() => expect(controls.open).toHaveBeenCalledWith("web", undefined));
  expect(controls.create).not.toHaveBeenCalled();
});

it("keeps old one-item topics visible but never displays single-document readers as topics", async () => {
  render(<ReadingLibraryPage />);
  expect(await screen.findByText("Research")).toBeVisible();
  expect(screen.queryByText("Private reader")).toBeNull();
});
