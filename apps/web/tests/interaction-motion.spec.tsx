import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import Modal from "@/components/common/Modal";
import { ChatMessageList } from "@/features/chat/messages";
import { initI18n } from "@/i18n/init";

initI18n("en");

it("reverses a dismissing modal without a stale exit removing the reopened dialog", async () => {
  const modal = (open: boolean) => <Modal isOpen={open} title="Example" onClose={vi.fn()}>Body</Modal>;
  const { rerender } = render(modal(true));
  const dialog = screen.getByRole("dialog");
  const layer = dialog.parentElement!;
  let finish!: () => void;
  const finished = new Promise<void>(resolve => { finish = resolve; });
  Object.defineProperty(layer, "getAnimations", { value: () => [{ transitionProperty: "opacity", finished }] });
  rerender(modal(false));
  expect(layer).toHaveAttribute("inert");
  rerender(modal(true));
  await act(async () => finish());
  expect(screen.getByRole("dialog")).toBe(dialog);
  expect(layer).not.toHaveAttribute("inert");
  await act(async () => rerender(modal(false)));
  expect(layer).not.toBeInTheDocument();
});

it("keeps the live row mounted across chunks and does not replay history", () => {
  const chat = (answer: string, streaming: boolean) => <ChatMessageList
    messages={[
      { id: 1, role: "user", content: "Previous", parentMessageId: null },
      { id: 2, role: "assistant", content: "History", parentMessageId: 1 },
      { id: 3, role: "user", content: "Next", parentMessageId: 2 },
      { id: 4, role: "assistant", content: answer, parentMessageId: 3 },
    ]}
    isStreaming={streaming} onCopyAssistantMessage={vi.fn()} onRegenerateMessage={vi.fn()} />;
  const { container, rerender } = render(chat("Part", true));
  const active = () => Array.from(container.querySelectorAll("[data-chat-arrival]"));
  const rows = active();
  expect(rows.map(row => row.getAttribute("data-chat-message-id"))).toEqual(["3", "4"]);
  rerender(chat("Partial response", true));
  expect(active()[1]).toBe(rows[1]);
  rerender(chat("Complete response", false));
  expect(active()).toHaveLength(0);
});
