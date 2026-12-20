import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import StudyWorkspace from "@/leornian/StudyWorkspace";
import { studyEvent, type StudyFrame } from "@/leornian/study-contract";

vi.mock("@/components/tasks/TaskPanelSection", () => ({ default: () => null }));
vi.mock("@/components/chat/home/LazySessionViewerPanel", () => import("@/components/chat/home/SessionViewerPanel"));
vi.mock("@/leornian/CourseReplyPortals", () => ({ default: () => null }));
vi.mock("@/hooks/useLLMOptions", () => ({ useLLMOptions: () => ({ options: [] }) }));
vi.mock("@/components/chat/home/StandaloneComposer", () => ({ default: () => <textarea aria-label="Study input" /> }));
vi.mock("@/components/chat/home/StarterSuggestions", () => ({ default: () => null }));
initI18n("en");

function workspace() {
  const host: StudyFrame = document.createElement("iframe");
  const select = (conversation: string, confirmed = false, actorId = "student") => act(() => {
    delete host.courseStudy;
    host.dispatchEvent(new Event(studyEvent));
    host.courseStudy = {
      key: conversation, conversation, courses: ["first", "second"].map(id => ({ id, title: id })),
      session: { actorId, tools: [], canSave: false, observeMaterial: vi.fn(), readTranscript: vi.fn() },
      found: conversation === "new", openConversation: vi.fn(), followupHint: "", placeholder: "", hasLocalMessage: false,
      editor: { value: "", disabled: false, sendDisabled: false, maxLength: 100, change: vi.fn(), submit: vi.fn(), upload: vi.fn() },
      status: "", notices: [], attachments: [], attachmentError: "", pacing: null,
      finishLabel: "", finishDisabled: false, finish: vi.fn(), ended: false,
      outline: conversation === "empty" || conversation === "new" ? null : {
        revisionId: "shared-revision", revision: 1, confirmed, points: [], currentNode: null,
        document: { title: `Route ${conversation}`, summary: "", nodes: [], assumptions: [] },
      },
    };
    host.dispatchEvent(new Event(studyEvent));
  });
  render(<StudyWorkspace frame={{ current: host }} view="study"><div /></StudyWorkspace>);
  select("first");
  return { host, select };
}

it("moves the welcome and study input in the same pane when returning to a new session", () => {
  const { select } = workspace();
  select("new");
  const pane = screen.getByText("Leornian").closest('[data-sliding-pane="welcome"]');
  expect(pane).toContainElement(screen.getByRole("textbox", { name: "Study input" }));
  expect(pane).not.toHaveAttribute("inert");
});

it("keeps the open viewer and route tab while sliding between conversations", async () => {
  const { host, select } = workspace();
  const panel = await screen.findByRole("dialog");
  const tab = panel.querySelector('button[aria-pressed="true"]');
  const slot = host.routeConfirmationSlot?.element;
  expect(slot).toBeInTheDocument();
  select("second");
  expect(screen.getByRole("dialog")).toBe(panel);
  expect(panel.querySelector('button[aria-pressed="true"]')).toBe(tab);
  expect(within(panel).getByText("Route second")).toBeVisible();
  expect(host.routeConfirmationSlot?.element).toBe(slot);
  expect(host.routeConfirmationSlot?.conversationId).toBe("second");
  select("first", true);
  expect(screen.getByRole("dialog")).toBe(panel);
  expect(within(panel).getByText("Route first")).toBeVisible();
  expect(host.routeConfirmationSlot?.conversationId).toBe("first");
  select("empty");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(host.routeConfirmationSlot).toBeUndefined();
});

it("respects a dismissed revision and never reuses the panel across actors", async () => {
  const { select } = workspace();
  const first = await screen.findByRole("dialog");
  fireEvent.click(within(first).getByRole("button", { name: "Close viewer" }));
  select("second");
  const second = await screen.findByRole("dialog");
  expect(second).not.toBe(first);
  select("first");
  expect(screen.queryByRole("dialog")).toBeNull();
  select("first", false, "another");
  const another = await screen.findByRole("dialog");
  select("second", true);
  expect(another).not.toBeInTheDocument();
  expect(screen.queryByRole("dialog")).toBeNull();
});
