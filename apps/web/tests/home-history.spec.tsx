import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import OrganizedSessionList from "@/components/sessions/OrganizedSessionList";
import type { SessionSummary } from "@/lib/session-api";
import { HomeHistory } from "@/leornian/HomeHistory";
import { historyPeriod, type HistoryKind } from "@/leornian/HistoryGroups";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "en" } }),
}));

function row(title: string, updated: number): SessionSummary {
  return { id: title, session_id: title, title, created_at: 1, updated_at: updated,
    preferences: {}, last_message: "", message_count: 1 };
}

const study = [row("Draft", 12), row("Outline", 16)];
const chats = [row("Conversation A", 14)];
const kinds = new Map<string, HistoryKind>([["Draft", "planning"], ["Outline", "planned"], ["Conversation A", "chat"]]);
const open = vi.fn();
function History({ records = study }: { records?: SessionSummary[] }) {
  return <HomeHistory study={records} chats={chats} enabled>
    {(rows, view, filter) => <OrganizedSessionList sessions={rows} timeline={view}
      historyDisplay={{ kinds, all: filter === "all" }} activeSessionId={null}
      onSelect={open} onDelete={vi.fn()} onRename={vi.fn()} onOrganize={vi.fn()} />}
  </HomeHistory>;
}

afterEach(() => {
  localStorage.removeItem("leornian.history.filter");
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  Reflect.deleteProperty(Element.prototype, "animate");
});

it("mixes records by activity, preserves planning under Study and remembers the chosen filter", () => {
  const { container, unmount } = render(<History />);
  const order = () => Array.from(container.querySelectorAll<HTMLElement>("[data-history-kind]"), node => node.dataset.historyKind);
  expect(order()).toEqual(["planned", "chat", "planning"]);
  expect(container.querySelector("time")).toBeNull();
  expect(screen.getByText("Draft").closest('[role="button"]')).toHaveAttribute("aria-description");
  fireEvent.click(screen.getByRole("tab", { name: "Study" }));
  expect(order()).toEqual(["planned", "planning"]);
  fireEvent.click(screen.getByText("Draft"));
  expect(open).toHaveBeenCalledWith("Draft");
  fireEvent.keyDown(screen.getByRole("tab", { name: "Study" }), { key: "ArrowRight" });
  expect(order()).toEqual(["chat"]);
  unmount();
  render(<History />);
  expect(screen.getByRole("tab", { name: "Chat" })).toHaveAttribute("aria-selected", "true");
  expect(screen.queryByText("Draft")).toBeNull();
});

it("fades the old search results out before revealing only the latest match", async () => {
  render(<History />);
  const plays: { finish: () => void; cancel: ReturnType<typeof vi.fn> }[] = [];
  const animate = vi.fn(() => {
    let finish!: () => void;
    const finished = new Promise<void>(resolve => { finish = resolve; });
    const cancel = vi.fn();
    plays.push({ finish, cancel });
    return { finished, cancel };
  });
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
  fireEvent.click(screen.getByRole("button", { name: "Search history" }));
  const field = screen.getByRole("searchbox");
  fireEvent.change(field, { target: { value: "Draft" } });
  fireEvent.change(field, { target: { value: "Outline" } });
  expect(plays[0].cancel).toHaveBeenCalled();
  expect(screen.getByText("Conversation A")).toBeInTheDocument();
  expect(animate).toHaveBeenLastCalledWith([expect.anything(), { opacity: 0 }], expect.anything());
  await act(async () => { plays[0].finish(); plays[1].finish(); });
  expect(screen.queryByText("Draft")).toBeNull();
  expect(screen.getByText("Outline")).toBeVisible();
  expect(animate).toHaveBeenLastCalledWith([{ opacity: 0 }, { opacity: 1 }], expect.anything());
  await act(async () => plays[2].finish());
  expect(field).toHaveFocus();
});

it("keeps the search surface mounted for a reversible close and restores focus", () => {
  render(<History />);
  const trigger = screen.getByRole("button", { name: "Search history" });
  fireEvent.click(trigger);
  const field = screen.getByRole("searchbox");
  expect(field).toHaveFocus();
  fireEvent.change(field, { target: { value: "Draft" } });
  fireEvent.keyDown(field, { key: "Escape" });
  expect(field).toBeInTheDocument();
  expect(field.closest("label")).toHaveAttribute("inert");
  expect(field).toHaveValue("");
  expect(trigger).toHaveFocus();
  fireEvent.click(trigger);
  expect(screen.getByRole("searchbox")).toBe(field);
  fireEvent.click(screen.getByRole("button", { name: "navigation.clearSearch" }));
  expect(trigger).toHaveFocus();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
});

it("extends the indicator towards the selected filter in either direction", () => {
  render(<History />);
  const tabs = screen.getByRole("tablist", { name: "Filter history" });
  expect(tabs).toHaveAttribute("data-moving", "false");
  fireEvent.click(screen.getByRole("tab", { name: "Chat" }));
  expect(tabs).toHaveAttribute("data-filter", "chat");
  expect(tabs).toHaveAttribute("data-backward", "false");
  fireEvent.keyDown(screen.getByRole("tab", { name: "Chat" }), { key: "ArrowLeft" });
  expect(tabs).toHaveAttribute("data-filter", "study");
  expect(tabs).toHaveAttribute("data-backward", "true");
});

it("opens a compact history menu without selecting the conversation", () => {
  open.mockClear();
  render(<History />);
  const trigger = screen.getAllByRole("button", { name: "Conversation actions" })[0];
  fireEvent.click(trigger);
  expect(open).not.toHaveBeenCalled();
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByRole("menu")).toHaveStyle({ width: "192px" });
});

it("appends the next page near the end of the list without a Show more row", () => {
  let reveal!: () => void;
  vi.stubGlobal("IntersectionObserver", class {
    constructor(callback: (entries: { isIntersecting: boolean }[]) => void) {
      reveal = () => callback([{ isIntersecting: true }]);
    }
    observe() {}
    disconnect() {}
  });
  const records = Array.from({ length: 42 }, (_, index) => row(`Topic ${index}`, index + 100));
  const { container } = render(<History records={records} />);
  expect(container.querySelectorAll(".dt-session-row")).toHaveLength(30);
  expect(screen.queryByText("Show more")).toBeNull();
  act(() => reveal());
  expect(container.querySelectorAll(".dt-session-row")).toHaveLength(43);
});

it("uses local calendar days rather than elapsed hours", () => {
  const today = new Date(2026, 0, 1, 0, 1);
  expect([0, 1, 2, 7, 8, 30, 31].map(days =>
    historyPeriod(new Date(2026, 0, 1 - days, 23, 59).getTime() / 1000, today),
  )).toEqual([0, 1, 2, 2, 3, 3, 4]);
});
