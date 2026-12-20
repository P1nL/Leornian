export const conversationHistoryPatches = {
  "components/reading/workspace/ReadingWorkspace.tsx": [
    ["    setConversations,\n", ""],
    ["    newConversation,\n", "    newConversation,\n    openConversation,\n"],
    ["  const [showSessions, setShowSessions] = useState(false);\n", ""],
    ["  useEffect(() => {\n    // On narrower screens", `  const opensSavedConversation = useRef(Boolean(sessionIdParam));
  useEffect(() => {
    // On narrower screens`],
    [`      if (!window.matchMedia("(min-width: 1280px)").matches) {
        setCompanionOpen(false);
      }`, `      if (opensSavedConversation.current) setCompanionOpen(true);
      else if (!window.matchMedia("(min-width: 1280px)").matches) setCompanionOpen(false);`],
    ["            activeConversation={activeConversation}\n", `            activeConversation={activeConversation}
            history={{
              conversations,
              tabs: workspace.tabs,
              onRefresh: refreshConversations,
              onSelect: (conversation) => {
                if (conversation.session_id !== state.sessionId) {
                  setSelection(null);
                  setPageReferences([]);
                  setReadingViewport({ selection: "" });
                }
                openConversation(conversation);
              },
            }}
`],
  ],
  "components/reading/workspace/ReadingCompanion.tsx": [
    ['import { Popup } from "@/leornian/Expand";', `import { Popup } from "@/leornian/Expand";
import { ReadingHistory } from "@/leornian/ReadingHistory";
import type { ComponentProps } from "react";`],
    ["  activeConversation,\n", "  activeConversation,\n  history,\n"],
    ["  activeConversation: ReadingConversation | null;\n", `  activeConversation: ReadingConversation | null;
  history: Omit<ComponentProps<typeof ReadingHistory>, "currentId">;
`],
    ['        <BarButton label={t("New conversation")}', `        <ReadingHistory {...history} currentId={state.sessionId} />
        <BarButton label={t("New conversation")}`],
  ],
  "lib/reading-workspace-api.ts": [
    [`export async function activateReadingMaterial(
  workspaceId: string,
  materialId: string,
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    \`/workspaces/\${workspaceId}/materials/\${materialId}/active\`,
    { method: "PUT" },`, `export async function activateReadingMaterial(
  workspaceId: string,
  materialId: string,
  signal?: AbortSignal,
): Promise<ReadingWorkspace> {
  const result = await json<{ workspace: ReadingWorkspace }>(
    \`/workspaces/\${workspaceId}/materials/\${materialId}/active\`,
    { method: "PUT", signal },`],
  ],
  "components/reading/workspace/useReadingWorkspace.ts": [
    ['  const sessionBootRef = useRef("");', `  const sessionBootRef = useRef("");
  const sessionRequestRef = useRef<AbortController | null>(null);
  useEffect(() => () => {
    if (!sessionRequestRef.current) return;
    sessionRequestRef.current.abort();
    sessionRequestRef.current = null;
    sessionBootRef.current = "";
  }, [workspaceId, sessionIdParam]);`],
    [/  const switchMaterial = useCallback\([\s\S]*?\n  \);\n\n(?=  useEffect\(\(\) => \{\n    const onReaderAction)/, ""],
    [`  useEffect(() => {
    if (!workspace || loading) return;`, `  const switchMaterial = useCallback(
    async (candidate: ReadingLibraryMaterial, signal?: AbortSignal) => {
      if (!workspace || candidate.material_id === workspace.active_material_id) return;
      try {
        const updated = await activateReadingMaterial(workspace.workspace_id, candidate.material_id, signal);
        if (signal?.aborted) return;
        setWorkspace(updated);
        setActiveLocator(1);
        reportViewport({ locator: 1, selection: "" });
      } catch (caught) {
        if (signal?.aborted) return;
        setNotice(caught instanceof Error ? caught.message : t("This material could not be opened."));
      }
    },
    [reportViewport, t, workspace],
  );

  const conversationMaterial = useCallback((id: string | null | undefined) =>
    id ? workspace?.tabs.find(tab => tab.material.material_id === id)?.material : undefined,
  [workspace?.tabs]);

  const openConversation = (conversation: ReadingConversation) => {
    if (conversation.session_id === sessionIdParam) {
      const target = conversationMaterial(conversation.active_material_id);
      if (target) void switchMaterial(target);
      return;
    }
    window.history.pushState(null, "", readingSessionRoute(workspaceId, conversation.session_id));
  };

  useEffect(() => {
    if (!workspace || loading) return;`],
    ["    if (sessionBootRef.current === bootKey) return;\n    sessionBootRef.current = bootKey;", `    if (sessionBootRef.current === bootKey) return;
    const bindingDraft = sessionBootRef.current === \`\${workspaceId}:new\` && sessionIdParam === state.sessionId;
    sessionBootRef.current = bootKey;`],
    [`    if (sessionIdParam && sessionIdParam === state.sessionId) return;

    void (async () => {`, `    if (sessionIdParam && bindingDraft) return;
    if (!sessionIdParam) {
      inheritedSessionRef.current = state.sessionId;
      newSession({ ...sessionConfiguration, capability: null });
      return;
    }

    const request = new AbortController();
    sessionRequestRef.current = request;
    void (async () => {`],
    [/        \/\/ The URL is the truth[\s\S]*?      \} catch \(caught\) \{(?=\n        setError)/, `        const conversation = conversations.find(row => row.session_id === sessionIdParam);
        const target = conversationMaterial(conversation?.active_material_id);
        if (target) await switchMaterial(target, request.signal);
        if (request.signal.aborted) return;
        if (sessionIdParam !== state.sessionId) await loadSession(sessionIdParam, { signal: request.signal });
        if (!request.signal.aborted) configureSession(sessionConfiguration, sessionIdParam);
      } catch (caught) {
        if (request.signal.aborted) return;`],
    [`        setError(
          caught instanceof Error
            ? caught.message
            : t("The reading conversation could not be loaded."),
        );
      }
    })();`, `        const message = caught instanceof Error
          ? caught.message
          : t("The reading conversation could not be loaded.");
        setError(message);
        setNotice(message);
      } finally {
        if (sessionRequestRef.current === request) sessionRequestRef.current = null;
      }
    })();`],
    [`    configureSession,
    loadSession,
    loading,`, `    configureSession,
    conversationMaterial,
    conversations,
    loadSession,
    loading,`],
    [`    state.sessionId,
    t,
    workspace,`, `    state.sessionId,
    switchMaterial,
    t,
    workspace,`],
    ["    newConversation,\n", "    newConversation,\n    openConversation,\n"],
  ],
  "tests/reading-workspace-session-lifecycle.spec.tsx": [
    ["  configureSession: vi.fn(), getWorkspace: vi.fn(),", `  configureSession: vi.fn(), getWorkspace: vi.fn(),
  listConversations: vi.fn(), activateMaterial: vi.fn(),`],
    ["  listReadingConversations: vi.fn().mockResolvedValue([]),", `  listReadingConversations: mocks.listConversations,
  activateReadingMaterial: mocks.activateMaterial,`],
    ['  mocks.state.sessionId = "chat-old";', `  mocks.state.sessionId = "chat-old";
  mocks.listConversations.mockResolvedValue([]);`],
    ['expect(mocks.loadSession).toHaveBeenCalledWith("reading-existing")', 'expect(mocks.loadSession).toHaveBeenCalledWith("reading-existing", { signal: expect.any(AbortSignal) })'],
    [`  expect(mocks.configureSession).toHaveBeenCalledWith(expect.anything(), "reading-existing");
});`, `  expect(mocks.configureSession).toHaveBeenCalledWith(expect.anything(), "reading-existing");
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
    { initialProps: { sessionId: null } },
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
});`],
  ],
};

export const conversationHistoryRefinements = {
  "components/reading/workspace/ReadingWorkspace.tsx": [
    ["  if (error && !workspace) {", "  if (error) {"],
  ],
  "components/reading/workspace/useReadingWorkspace.ts": [
    [`  usePageOpening(Boolean(sessionIdParam && sessionIdParam !== state.sessionId && !error), \`\${workspaceId}:\${sessionIdParam ?? ''}\`);`, `  const [sessionFailure, setSessionFailure] = useState<{ id: string; message: string } | null>(null);
  const sessionError = sessionFailure?.id === sessionIdParam ? sessionFailure.message : "";
  usePageOpening(Boolean(sessionIdParam && sessionIdParam !== state.sessionId && !error && !sessionError), \`\${workspaceId}:\${sessionIdParam ?? ''}\`);`],
    ["        if (!request.signal.aborted) configureSession(sessionConfiguration, sessionIdParam);", `        if (request.signal.aborted) return;
        configureSession(sessionConfiguration, sessionIdParam);
        setSessionFailure(null);`],
    ["        setError(message);\n        setNotice(message);", "        setSessionFailure({ id: sessionIdParam, message });"],
    ["    error,\n    notice,", "    error: error || sessionError,\n    notice,"],
  ],
  "tests/reading-workspace-session-lifecycle.spec.tsx": [
    ["    { initialProps: { sessionId: null } },", "    { initialProps: { sessionId: null as string | null } },"],
  ],
};
