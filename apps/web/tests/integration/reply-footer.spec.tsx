import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ChatMessageList } from "@/features/chat/messages";
import { initI18n } from "@/i18n/init";

initI18n("en");

it("keeps chat copy, token usage and turn deletion without speech controls", async () => {
  const user = userEvent.setup();
  const copy = vi.fn(async () => undefined);
  const remove = vi.fn();
  const { container } = render(
    <ChatMessageList
      messages={[
        { id: 1, parentMessageId: null, role: "user", content: "Explain the example." },
        {
          id: 2, parentMessageId: 1, role: "assistant", content: "Here is the example.",
          events: [{
            type: "done", content: "", source: "chat", stage: "complete", seq: 1, timestamp: 0, session_id: "chat", turn_id: "turn",
            metadata: { usage_summary: { total_tokens: 125, cache_reported_calls: 1,
              cache_input_tokens: 100, cache_read_input_tokens: 40 } },
          }],
        },
      ]}
      isStreaming={false}
      onCopyAssistantMessage={copy}
      onDeleteTurn={remove}
      onRegenerateMessage={vi.fn()}
    />,
  );
  const footer = within(container.querySelector<HTMLElement>("[data-reply-footer]")!);
  expect(footer.queryByRole("button", { name: "Read aloud" })).toBeNull();
  expect(footer.queryByRole("combobox", { name: "Playback speed" })).toBeNull();
  await user.click(footer.getByRole("button", { name: "Copy" }));
  expect(copy).toHaveBeenCalledWith("Here is the example.");
  await user.click(footer.getByRole("button", { name: /125 tokens.*40\.0%/ }));
  const usagePanel = screen.getByRole("dialog", { name: "Token usage and performance" });
  expect(usagePanel).toBeVisible();
  expect(usagePanel).toHaveAttribute("data-popup-state", "open");
  await user.keyboard("{Escape}");
  expect(usagePanel).not.toBeInTheDocument();
  await user.click(footer.getByRole("button", { name: "Delete" }));
  expect(footer.getByText("Delete this turn?")).toBeVisible();
  await user.click(footer.getByRole("button", { name: "Delete" }));
  expect(remove).toHaveBeenCalledWith(1);
});
