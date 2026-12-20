import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ReadingConversation, ReadingWorkspaceTab } from "@/lib/reading-workspace-api";
import type { SessionPreferences, SessionSummary } from "@/lib/session-api";
import { homeConversationGroup } from "@/leornian/conversation-history";
import { ReadingHistory } from "@/leornian/ReadingHistory";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

function session(preferences: SessionPreferences): SessionSummary {
  return {
    id: "session", session_id: "session", title: "A document discussion",
    created_at: 1, updated_at: 1, message_count: 1, last_message: "PDF excerpt", preferences,
  };
}

it("files sessions by their owner and separates study plans from planning chats", () => {
  const collections = new Set(["collection"]);
  const reading = { workspace_mode: "immersive_reading", reading_workspace_id: "collection" } as const;
  expect(homeConversationGroup(session(reading), collections)).toBeNull();
  expect(homeConversationGroup(session(reading), new Set())).toBe("chat");
  expect(homeConversationGroup(session({ workspace_mode: "immersive_reading" }), collections)).toBe("chat");
  expect(homeConversationGroup(session({ reading_material_id: "pdf" }), collections)).toBe("chat");
  expect(homeConversationGroup(session({ note_document_id: "note" }), collections)).toBeNull();
  expect(homeConversationGroup(session({ parent_session_id: "parent" }), collections)).toBeNull();
  expect(homeConversationGroup(session({ archived: true }), collections)).toBeNull();
  expect(homeConversationGroup(session({ workspace_mode: "mastery_path" }), collections)).toBe("planning");
  expect(homeConversationGroup(session({ workspace_mode: "mastery_path", mastery_path_id: "path" }), collections)).toBe("planned");
});

it("shows each reading chat with its document when available and opens the selected record", async () => {
  const conversation: ReadingConversation = {
    workspace_id: "collection", session_id: "saved", title: "Saved chat",
    active_material_id: "one", created_at: 1, updated_at: 2,
  };
  const old = { ...conversation, session_id: "old", title: "Old chat", active_material_id: null };
  const conversations = [conversation, old];
  const onSelect = vi.fn();
  const onRefresh = vi.fn().mockResolvedValue(conversations);
  render(<ReadingHistory conversations={conversations} currentId="old"
    tabs={[{ material: { material_id: "one", title: "Reference PDF" } } as ReadingWorkspaceTab]}
    onSelect={onSelect} onRefresh={onRefresh} />);

  const trigger = screen.getByRole("button", { name: "navigation.chatRecords" });
  await act(async () => fireEvent.click(trigger));
  const menu = screen.getByRole("menu");
  expect(onRefresh).toHaveBeenCalledOnce();
  expect(within(menu).getByRole("menuitem", { name: "Old chat" })).toHaveAttribute("aria-current", "page");
  const saved = within(menu).getByRole("menuitem", { name: "Saved chat" });
  expect(saved).toHaveAccessibleDescription("Reference PDF");
  expect(within(saved).getByText("Reference PDF")).toBeVisible();
  fireEvent.click(saved);
  expect(onSelect).toHaveBeenCalledWith(conversation);
  expect(trigger).toHaveFocus();
  expect(trigger).toHaveAttribute("aria-expanded", "false");
});
