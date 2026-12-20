import { fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import SessionViewerPanel from "@/components/chat/home/SessionViewerPanel";
import { AssistantActivity } from "@/features/chat/trace/TracePresentation";
import { initI18n } from "@/i18n/init";
import { NoteAnswerHost } from "@/leornian/NoteDock";
import { NoteHistoryTitle, notePanelTitle, NotePreviewScope, NoteSelection, NotePreviewTitle, useBubbleExpansion } from "@/leornian/NoteQuestion";
import { UserMessage } from "@/features/chat/messages/ChatMessageList";
import { getSession } from "@/lib/session-api";
import { buildSessionActivity } from "@/lib/session-activity";

vi.mock("@/components/tasks/TaskPanelSection", () => ({ default: () => null }));
vi.mock("@/lib/session-api", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/session-api")>(), getSession: vi.fn(),
}));
initI18n("en");

it("shrinks the editor back to the measured message bubble", () => {
  const { result, rerender } = renderHook((editing: boolean) => useBubbleExpansion(editing), { initialProps: true });
  const row = document.createElement("div");
  const editor = document.createElement("div");
  editor.dataset.messageEdit = "";
  editor.getBoundingClientRect = () => new DOMRect(0, 0, 420, 160);
  row.append(editor);
  result.current.row.current = row;
  result.current.measure();
  const bubble = document.createElement("div");
  bubble.dataset.turnBubble = "true";
  bubble.getBoundingClientRect = () => new DOMRect(0, 0, 120, 40);
  bubble.animate = vi.fn().mockReturnValue({ cancel: vi.fn() });
  editor.replaceWith(bubble);
  rerender(false);
  expect(bubble.animate).toHaveBeenCalledWith([
    expect.objectContaining({ width: "420px", height: "160px" }),
    expect.objectContaining({ width: "120px", height: "40px" }),
  ], expect.anything());
});

it("keeps the resize grip captured and applies both directions even before the next frame", async () => {
  render(<SessionViewerPanel open sessionId="panel" activity={buildSessionActivity([])}
    onClose={vi.fn()} onAutoOpen={vi.fn()} />);
  const grip = await screen.findByRole("separator", { name: "Resize viewer" });
  const root = document.documentElement;
  const capture = vi.fn();
  grip.setPointerCapture = capture;
  vi.spyOn(grip.parentElement!, "getBoundingClientRect").mockImplementation(() =>
    new DOMRect(0, 0, parseFloat(root.style.getPropertyValue("--viewer-width")), 600));
  const drag = (from: number, to: number) => {
    fireEvent.pointerDown(grip, { pointerId: 7, clientX: from });
    expect(capture).toHaveBeenCalledWith(7);
    fireEvent.pointerMove(grip, { pointerId: 7, clientX: to });
    fireEvent.pointerUp(grip, { pointerId: 7, clientX: to });
    expect(root.dataset.viewerResizing).toBeUndefined();
  };
  root.style.setProperty("--viewer-width", "520px");
  drag(500, 400);
  expect(root.style.getPropertyValue("--viewer-width")).toBe("620px");
  drag(400, 540);
  expect(root.style.getPropertyValue("--viewer-width")).toBe("480px");
});

it("uses the animated fold for inline activity without replacing its toggle", () => {
  const load = vi.fn();
  render(<NoteAnswerHost.Provider value={document.createElement("div")}>
    <AssistantActivity events={[]} content="Done" hasStoredTrace onTraceToggle={load}
      processContent={<span>Details</span>} />
  </NoteAnswerHost.Provider>);
  const toggle = screen.getByRole("button");
  fireEvent.pointerEnter(toggle);
  expect(load).toHaveBeenCalledWith(true);
  fireEvent.click(toggle);
  expect(screen.getByText("Details").closest("[data-expand-state]")).toHaveAttribute("data-expand-state", "open");
  expect(screen.getByRole("button")).toBe(toggle);
  fireEvent.click(toggle);
  expect(screen.queryByText("Details")).toBeNull();
  fireEvent.click(toggle);
  expect(screen.getByText("Details")).toBeVisible();
});

it("edits just the note question and resends the original passage once", async () => {
  const edit = vi.fn();
  const quote = "First line\n\nSecond line";
  const prefix = "> First line\n> Second line\n\n";
  render(<NoteSelection.Provider value={quote}>
    <UserMessage index={0} msg={{ id: 7, role: "user", content: prefix + "Explain" }} onEdit={edit} />
  </NoteSelection.Provider>);
  expect(screen.getByText("Explain")).toBeVisible();
  expect(screen.queryByText(/First line/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(screen.getByRole("textbox")).toHaveValue("Explain");
  expect(screen.getByText(/First line/).closest("blockquote")).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Translate" } });
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  await waitFor(() => expect(edit).toHaveBeenCalledWith(7, prefix + "Translate"));
});

it("removes only the linked selection from panel titles", () => {
  expect(notePanelTitle("萨达萨达 翻译选中的内容", "萨达萨达")).toBe("翻译选中的内容");
  expect(notePanelTitle("> First > Second Explain", "First\nSecond", "> First\n> Second\n\nExplain")).toBe("Explain");
  expect(notePanelTitle("Custom title", "Passage", "> Passage\n\nExplain")).toBe("Custom title");
});

it("shows the question without repeating the selected passage in note history", () => {
  render(<NoteHistoryTitle thread={{ session_id: "one", title: "萨达萨达 翻译选中的内容",
    label: "萨达萨达 翻译选中的内容", state: "idle", block_id: "line", quote: "萨达萨达",
    created_at: 1, updated_at: 2, status: "completed", origin: "ask", last_message: "Answer", message_count: 2 }} />);
  expect(screen.getByText("翻译选中的内容")).toBeVisible();
  expect(screen.queryByText(/萨达萨达/)).toBeNull();
});

it("reuses the question on hover even when the selection filled the entire title", async () => {
  const quote = "Long selection ".repeat(32).trim();
  const title = `> ${quote.slice(0, 40)}`;
  vi.mocked(getSession).mockResolvedValueOnce({
    id: "one", session_id: "one", title, created_at: 1, updated_at: 2, status: "completed",
    messages: [{ id: 1, session_id: "one", role: "user", content: `> ${quote}\n\nExplain this`,
      events: [], attachments: [], created_at: 1 }],
  });
  const preview = <NotePreviewTitle thread={{ session_id: "one", title, label: title, state: "idle",
    block_id: "line", quote, created_at: 1, updated_at: 2, status: "completed", origin: "ask",
    last_message: "Answer", message_count: 2 }} />;
  const view = render(<NotePreviewScope>{preview}</NotePreviewScope>);
  expect(await screen.findByText("Explain this")).toBeVisible();
  expect(screen.queryByText(/Long selection/)).toBeNull();
  view.rerender(<NotePreviewScope>{null}</NotePreviewScope>);
  view.rerender(<NotePreviewScope>{preview}</NotePreviewScope>);
  expect(screen.getByText("Explain this")).toBeVisible();
  expect(getSession).toHaveBeenCalledOnce();
});
