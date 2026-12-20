import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import SessionViewerPanel from "@/components/chat/home/SessionViewerPanel";
import { initI18n } from "@/i18n/init";
import { buildSessionActivity } from "@/lib/session-activity";

vi.mock("@/components/tasks/TaskPanelSection", () => ({
  default: () => null,
}));

initI18n("en");

it("closes Activity from the viewer header without a second return button", async () => {
  const onClose = vi.fn();

  render(
    <SessionViewerPanel
      open
      sessionId="session-a"
      activity={buildSessionActivity([])}
      onClose={onClose}
      onAutoOpen={() => {}}
    />,
  );

  const close = await screen.findByRole("button", { name: "Close viewer" });
  expect(screen.queryByRole("button", { name: "Back to conversation" })).toBeNull();
  fireEvent.click(close);
  expect(onClose).toHaveBeenCalledTimes(1);
});
