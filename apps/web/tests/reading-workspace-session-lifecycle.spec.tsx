import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useReadingWorkspace } from "@/components/reading/workspace/useReadingWorkspace";

const mocks = vi.hoisted(() => ({
  state: { sessionId: "chat-old" as string | null },
  newSession: vi.fn(), loadSession: vi.fn().mockResolvedValue(undefined),
  configureSession: vi.fn(), getWorkspace: vi.fn(),
  listConversations: vi.fn(), activateMaterial: vi.fn(),
  reading: { material: null, annotations: [], openMaterial: vi.fn(), closeMaterial: vi.fn(), reportViewport: vi.fn() },
  router: { push: vi.fn() }, t: (key: string) => key,
}));
vi.mock("next/navigation", () => ({useRouter: () => mocks.router}));
vi.mock("react-i18next", () => ({useTranslation: () => ({t: mocks.t})}));
vi.mock("@/context/ReadingContext", () => ({useReading: () => mocks.reading}));
vi.mock("@/features/chat/ChatStateAdapter", () => ({useChatStateAdapter: () => mocks}));
vi.mock("@/lib/reading-turn-state", () => ({setReadingWorkspace: vi.fn()}));
vi.mock("@/lib/reading-workspace-api", async (original) => ({
  ...await original<typeof import("@/lib/reading-workspace-api")>(),
  getReadingWorkspace: mocks.getWorkspace,
  listReadingConversations: mocks.listConversations,
  activateReadingMaterial: mocks.activateMaterial,
}));
const workspace = {workspace_id: "collection", title: "Book", active_material_id: null, tabs: []};
beforeEach(() => {
  vi.clearAllMocks();
  mocks.state.sessionId = "chat-old";
  mocks.listConversations.mockResolvedValue([]);
  window.history.replaceState(null, "", "/learning/reading/collection");
});
it("does not adopt an inherited chat before or after asynchronous collection hydration", async () => {
  let resolve!: (value: unknown) => void;
  mocks.getWorkspace.mockReturnValue(new Promise(r => {resolve = r;}));
  const {rerender} = renderHook(() => useReadingWorkspace("collection", null));
  expect(window.location.pathname).toBe("/learning/reading/collection");
  expect(mocks.newSession).not.toHaveBeenCalled();
  await act(async () => {resolve({workspace});});
  await waitFor(() => expect(mocks.newSession).toHaveBeenCalledTimes(1));
  // The shared adapter can still expose the old id until its update renders.
  rerender();
  expect(window.location.pathname).toBe("/learning/reading/collection");
  mocks.state.sessionId = null;
  rerender();
  mocks.state.sessionId = "reading-new";
  rerender();
  expect(window.location.pathname).toBe("/learning/reading/collection/sessions/reading-new");
  expect(mocks.loadSession).not.toHaveBeenCalled();
});
it("loads an explicitly linked reading session instead of starting a draft", async () => {
  mocks.getWorkspace.mockResolvedValue({workspace});
  renderHook(() => useReadingWorkspace("collection", "reading-existing"));
  await waitFor(() => expect(mocks.loadSession).toHaveBeenCalledWith("reading-existing", { signal: expect.any(AbortSignal) }));
  expect(mocks.newSession).not.toHaveBeenCalled();
  expect(mocks.configureSession).toHaveBeenCalledWith(expect.anything(), "reading-existing");
});

it("switches to a saved conversation's material without leaving the collection", async () => {
  const first = { material_id: "first-document", status: "ready" };
  const second = { material_id: "second-document", status: "ready" };
  const collection = {
    ...workspace,
    active_material_id: first.material_id,
    tabs: [{ material: first }, { material: second }],
  };
  const conversation = {
    workspace_id: "collection", session_id: "reading-existing",
    title: "Saved conversation", active_material_id: second.material_id,
    created_at: 1, updated_at: 1,
  };
  mocks.getWorkspace.mockResolvedValue({ workspace: collection });
  mocks.listConversations.mockResolvedValue([conversation]);
  mocks.activateMaterial.mockResolvedValue({ ...collection, active_material_id: second.material_id });
  const { result, rerender } = renderHook(
    ({ sessionId }: { sessionId: string | null }) => useReadingWorkspace("collection", sessionId),
    { initialProps: { sessionId: null as string | null } },
  );
  await waitFor(() => expect(result.current.activeTab?.material.material_id).toBe(first.material_id));

  act(() => result.current.openConversation(conversation));
  expect(window.location.pathname).toBe("/learning/reading/collection/sessions/reading-existing");
  expect(mocks.router.push).not.toHaveBeenCalled();
  rerender({ sessionId: conversation.session_id });

  await waitFor(() => expect(result.current.activeTab?.material.material_id).toBe(second.material_id));
  expect(mocks.activateMaterial).toHaveBeenCalledWith("collection", second.material_id, expect.any(AbortSignal));
  expect(mocks.reading.openMaterial).toHaveBeenLastCalledWith(second.material_id);
  expect(mocks.loadSession).toHaveBeenCalledWith(conversation.session_id, { signal: expect.any(AbortSignal) });
});

it("retains the transcript when a conversation's material no longer belongs to the collection", async () => {
  mocks.getWorkspace.mockResolvedValue({ workspace });
  mocks.listConversations.mockResolvedValue([
    { session_id: "reading-existing", active_material_id: "removed-document" },
  ]);
  renderHook(() => useReadingWorkspace("collection", "reading-existing"));
  await waitFor(() => expect(mocks.configureSession).toHaveBeenCalledWith(expect.anything(), "reading-existing"));
  expect(mocks.activateMaterial).not.toHaveBeenCalled();
});
