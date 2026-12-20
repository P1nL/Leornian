import { useContext, useLayoutEffect, useRef } from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ChatStateAdapterProvider, useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import { ThreadPanel } from "@/features/notes/components/NoteCompanion";
import { useNoteThreads } from "@/features/notes/components/useNoteThreads";
import { initI18n } from "@/i18n/init";
import { NoteSession } from "@/leornian/InlineNoteThread";
import { NoteSubpages } from "@/leornian/NoteSubpages";
import { deleteCoWriterDocument } from "@/lib/co-writer-api";
import { ComposerSlot, NoteAnswerHost, NoteDock } from "@/leornian/NoteDock";
import { currentNoteSuggestions, previousReplacements } from "@/leornian/note-replacements";
import type { NoteSuggestion } from "@/lib/notes-api";
import { notify } from "@/lib/notifications";

initI18n("en");
const transport = vi.hoisted(() => ({
  send: vi.fn(), cancel: vi.fn().mockResolvedValue(true), anchor: vi.fn().mockResolvedValue({}),
  create: vi.fn().mockResolvedValue({ id: "child", title: "Research notes" }), refresh: vi.fn(),
  emit: undefined as undefined | ((event: Record<string, unknown>) => void),
}));
vi.mock("@/lib/notifications", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/notifications")>(), notify: vi.fn(),
}));
vi.mock("@/features/chat/transport/UnifiedTurnClient", () => ({
  UnifiedTurnClient: class {
    connected = true;
    constructor(emit: typeof transport.emit) { transport.emit = emit; }
    connect() {}
    disconnect() {}
    send = transport.send;
    cancelCurrentTurn = transport.cancel;
    setResumeState() {}
  },
}));
vi.mock("@/lib/co-writer-api", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/co-writer-api")>(),
  deleteCoWriterDocument: vi.fn().mockResolvedValue(undefined),
}));
vi.mock("@/lib/notes-api", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/notes-api")>(),
  listThreads: async () => ({ threads: [] }), anchorThread: transport.anchor, createNote: transport.create,
}));
vi.mock("@/lib/llm-options", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/llm-options")>(),
  listLLMOptions: async () => ({ options: [], active: null }),
}));

it("deletes the clicked subpage immediately without leaving the conversation", async () => {
  const page = { id: "one", title: "Research notes", preview: "Example", parent_id: "page",
    created_at: 1, updated_at: 1, icon: "", pinned: false, revision: 1 };
  const refresh = vi.fn();
  render(<NoteSubpages parentId="page" embedded navigate={vi.fn()} onDeleted={refresh} pages={[
    page, { ...page, id: "two", updated_at: 2 }, { ...page, id: "nested", parent_id: "one" },
  ]} />);
  fireEvent.click(screen.getByText("Subpages (2)"));
  const links = screen.getAllByRole("link");
  expect(links.map(link => link.getAttribute("href"))).toEqual(["/co-writer/two", "/co-writer/one"]);
  expect(links[0]).toHaveAttribute("target", "_blank");
  const buttons = screen.getAllByRole("button", { name: /Delete page: Research notes/ });
  fireEvent.click(buttons[1]);
  expect(deleteCoWriterDocument).toHaveBeenCalledTimes(1);
  expect(buttons[1]).toBeDisabled();
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(deleteCoWriterDocument).toHaveBeenCalledWith("one");
});

function Notes() {
  const host = useContext(NoteAnswerHost);
  const block = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { if (host) block.current?.append(host); }, [host]);
  const threads = useNoteThreads({ owner: "local", embedded: true, pageId: "page",
    flush: async () => {}, onSuggestions: vi.fn(), onError: vi.fn() });
  return <>
    <button onClick={() => threads.startThread({ blockId: "line", quote: "selected passage" })}>Ask</button>
    <div ref={block} data-testid="line" />
    {threads.open && <ThreadPanel pageId="page" thread={threads.open} bound={threads.bound}
      threads={threads.threads} blockText={() => "original"} blockKind={() => "paragraph"}
      focus={null} onAskFocus={vi.fn()} onDismissFocus={vi.fn()} prefill={threads.prefill}
      onSend={threads.send} onMake={vi.fn()} onRegenerate={threads.regenerate} onSelect={threads.openThread}
      onNewHere={vi.fn()} onJump={vi.fn()} onSuggestions={vi.fn()} onSubpageSaved={transport.refresh} onClose={threads.close} />}
  </>;
}

function Main({ visible }: { visible: boolean }) {
  const { state } = useChatStateAdapter();
  return <NoteDock visible={visible}>
    <output data-testid="main">{state.sessionKey}:{state.messages.length}</output>
    <div style={{ pointerEvents: "none" }}>
      <ComposerSlot><textarea aria-label="Main draft" defaultValue="not sent" /></ComposerSlot>
    </div>
    <NoteSession docId="page"><Notes /></NoteSession>
  </NoteDock>;
}

it("keeps an expanded demonstration and its unsent follow-up inside the note thread", async () => {
  const user = userEvent.setup();
  const view = render(<ChatStateAdapterProvider><Main visible /></ChatStateAdapterProvider>);
  const main = screen.getByLabelText("Main draft");
  await user.click(screen.getByText("Ask"));
  const input = screen.getByRole("textbox");
  await user.type(input, "Explain a slice");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(transport.send).toHaveBeenCalledTimes(1));
  const demo = "```leornian-ui\n" + JSON.stringify({
    v: 1, id: "demo", title: "List slice", kind: "slice", items: [10, 20, 30],
  }) + "\n```";
  await act(async () => {
    transport.emit?.({ type: "session", session_id: "note-demo", turn_id: "demo-turn", metadata: {} });
    transport.emit?.({ type: "content", source: "chat", stage: "responding", content: demo,
      turn_id: "demo-turn", seq: 1, timestamp: Date.now() / 1000, metadata: {} });
    transport.emit?.({ type: "done", source: "chat", stage: "responding", turn_id: "demo-turn", seq: 2,
      timestamp: Date.now() / 1000, content: "", metadata: { status: "completed", user_message_id: 1, assistant_message_id: 2 } });
  });
  await user.type(input, "My draft");
  await user.click(await screen.findByLabelText("在工作区展开"));
  fireEvent.change(await screen.findByLabelText("start"), { target: { value: "1" } });
  await user.click(screen.getByText("接着问"));
  expect((input as HTMLTextAreaElement).value).toContain("My draft\n关于「List slice」");
  expect((input as HTMLTextAreaElement).value).toContain('"start":"1"');
  expect(transport.send).toHaveBeenCalledTimes(1);
  expect(main).toHaveValue("not sent");
  await user.click(screen.getByLabelText("返回消息"));
  await waitFor(() => expect(within(screen.getByTestId("line")).getByLabelText("start")).toHaveValue(1));
  view.unmount();
  vi.clearAllMocks();
});

it("sends the selection in a separate note thread and restores the untouched main draft", async () => {
  const view = (visible: boolean) => <ChatStateAdapterProvider><Main visible={visible} /></ChatStateAdapterProvider>;
  const { rerender } = render(view(true));
  const main = screen.getByTestId("main").textContent;
  const draft = screen.getByLabelText("Main draft");
  fireEvent.click(screen.getByText("Ask"));
  expect(draft).not.toBeVisible();
  expect(screen.getByText("selected passage")).toBeVisible();
  const user = userEvent.setup();
  const input = screen.getByRole("textbox");
  await user.click(input);
  expect(input).toHaveFocus();
  await user.keyboard("Explain");
  expect(input).toHaveValue("Explain");
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(transport.send).toHaveBeenCalledTimes(1));
  expect(JSON.stringify(transport.send.mock.calls)).toContain("selected passage");
  await act(async () => {
    transport.emit?.({ type: "session", session_id: "note-session", turn_id: "turn", metadata: {} });
    transport.emit?.({ type: "content", source: "chat", stage: "responding", content: "Inline answer",
      turn_id: "turn", seq: 1, timestamp: Date.now() / 1000, metadata: {} });
  });
  expect(transport.anchor).toHaveBeenCalledWith("page", expect.objectContaining({ session_id: "note-session", block_id: "line" }));
  expect(await within(screen.getByTestId("line")).findByText(/Inline answer/)).toBeVisible();
  await act(async () => {
    transport.emit?.({ type: "done", source: "chat", stage: "responding", turn_id: "turn", seq: 2,
      timestamp: Date.now() / 1000, content: "", metadata: { status: "completed", user_message_id: 1, assistant_message_id: 2 } });
  });
  await user.click(await screen.findByRole("button", { name: "Save as subpage" }));
  expect(transport.create).toHaveBeenCalledWith("Research notes", "page", "Inline answer");
  expect(transport.refresh).toHaveBeenCalledTimes(1);
  expect(await screen.findByRole("link", { name: /Open saved subpage/ })).toHaveAttribute("href", "/co-writer/child");
  await user.type(input, "Try again");
  await user.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(transport.send).toHaveBeenCalledTimes(2));
  await act(async () => {
    transport.emit?.({ type: "session", session_id: "note-session", turn_id: "followup", metadata: {} });
    transport.emit?.({ type: "content", source: "chat", stage: "responding", content: "Revised answer",
      turn_id: "followup", seq: 1, timestamp: Date.now() / 1000, metadata: {} });
  });
  const line = within(screen.getByTestId("line"));
  expect(await line.findByText(/Revised answer/)).toBeVisible();
  expect(line.getByText(/Inline answer/)).toBeVisible();
  expect(line.getByText(/Try again/)).toBeVisible();
  rerender(view(false));
  expect(draft).toBeVisible();
  expect(screen.queryByText("selected passage")).toBeNull();
  rerender(view(true));
  expect(draft).not.toBeVisible();
  expect(transport.send).toHaveBeenCalledTimes(2);
  expect(line.getByText(/Inline answer/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Stop" }));
  expect(transport.cancel).toHaveBeenCalledOnce();
  expect(notify).not.toHaveBeenCalledWith("Cancelling…", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "Exit note question" }));
  expect(draft).toBeVisible();
  expect(draft).toHaveValue("not sent");
  expect(screen.getByTestId("main").textContent).toBe(main);
});

it("revises only replacements of the same original block", () => {
  const first: NoteSuggestion = { id: "one", block_id: "line", operation: "replace",
    original: { id: "line", type: "paragraph", props: {}, content: "draft" },
    blocks: null, markdown: "first", explanation: "", status: "pending" };
  const insert = { ...first, id: "insert", operation: "insert" as const };
  const other = { ...first, id: "other", block_id: "other" };
  const revised = { ...first, id: "two", markdown: "second" };
  const edited = { ...first, id: "three", original: { ...first.original!, content: "changed" } };
  const pending = [first, insert, other, revised, edited];
  expect(currentNoteSuggestions(pending)).toEqual([revised, insert, other, edited]);
  expect(previousReplacements(pending, revised)).toEqual([first]);
  expect(previousReplacements(pending, edited)).toEqual([]);
});
