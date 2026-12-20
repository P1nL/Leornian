import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { AssistantActivity } from "@/features/chat/trace";
import { initI18n } from "@/i18n/init";
import CourseReplyPortals from "@/leornian/CourseReplyPortals";
import type { StudyFrame } from "@/leornian/study-contract";

initI18n("en");

it("keeps the activity icon and disclosure with only elapsed time as visible text", () => {
  const startedAt = Date.now() / 1000 - 2;
  const props = {
    events: [],
    traceBounds: { started_at: startedAt, ended_at: startedAt + 3 },
    processContent: <p>Trace detail</p>,
    processSummary: "2 tool calls",
  };
  const { rerender } = render(<AssistantActivity {...props} isStreaming />);
  const header = screen.getByRole("button", { name: /^Activity/ });
  expect(header.textContent).toMatch(/^\d+s$/);
  expect(header.querySelector("canvas")).toBeInTheDocument();

  rerender(<AssistantActivity {...props} content="Final answer" />);
  expect(header.textContent).toBe("3s");
  expect(header.querySelector("canvas")).toBeInTheDocument();
  expect(header.querySelector("svg")).toBeInTheDocument();
  expect(header).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(header);
  expect(header).toHaveAttribute("aria-expanded", "true");
});

it("keeps the original activity icon on a completed course reply", () => {
  const frame: StudyFrame = document.createElement("iframe");
  vi.spyOn(frame, "contentDocument", "get").mockReturnValue(document);
  render(<div role="region" aria-label="Course reply" />);
  const target = screen.getByRole("region", { name: "Course reply" });
  frame.courseReplies = new Map([[target, {
    scope: "course-reply",
    text: "Course answer",
    generating: false,
    startedAt: "2026-01-01T00:00:00Z",
    endedAt: "2026-01-01T00:00:03Z",
  }]]);

  render(<CourseReplyPortals frame={{ current: frame }} />);
  const header = within(target).getByRole("status");
  expect(header.textContent).toBe("3s");
  expect(header.querySelector("canvas")).toBeInTheDocument();
});
