import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Tooltip from "@/shared/ui/Tooltip";

const hints = () => document.querySelectorAll('[role="tooltip"][data-side]');

afterEach(() => { vi.useRealTimers(); });

it("tracks a moving trigger without a window resize and dismisses when the pointer leaves", async () => {
  render(<Tooltip label="Collapse sidebar" side="top"><button>Toggle</button></Tooltip>);
  const button = screen.getByText("Toggle");
  const anchor = button.parentElement!;
  let left = 80;
  vi.spyOn(anchor, "getBoundingClientRect").mockImplementation(() => new DOMRect(left, 100, 28, 28));
  fireEvent.focus(button);
  await waitFor(() => expect(hints()[0]).toHaveStyle({ left: "94px" }));
  left = 210;
  await waitFor(() => expect(hints()[0]).toHaveStyle({ left: "224px" }));
  fireEvent.pointerEnter(button, { pointerType: "mouse" });
  fireEvent.pointerLeave(button, { pointerType: "mouse" });
  expect(hints()).toHaveLength(0);
});

it("skips a quick pass or press and dismisses a hovered hint without requiring focus", async () => {
  await import("@/shared/ui/TooltipLayer");
  vi.useFakeTimers();
  render(<Tooltip label="Reference this page"><button>Quote</button></Tooltip>);
  const button = screen.getByRole("button");
  const enter = () => fireEvent.pointerEnter(button, { pointerType: "mouse" });
  const leave = () => fireEvent.pointerLeave(button, { pointerType: "mouse" });
  const advance = async (delay: number) => act(async () => { vi.advanceTimersByTime(delay); });
  enter();
  await advance(300);
  expect(hints()).toHaveLength(0);
  fireEvent.pointerDown(button, { pointerType: "mouse" });
  fireEvent.pointerUp(button, { pointerType: "mouse" });
  await advance(400);
  expect(hints()).toHaveLength(0);
  leave();
  enter();
  await advance(350);
  expect(hints()).toHaveLength(1);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(hints()).toHaveLength(0);
});

it("keeps only one visual hint and clears it on scroll", async () => {
  render(<>
    <Tooltip label="Reference this page"><button>Quote</button></Tooltip>
    <Tooltip label="Save to Notebook" delay={0}><button>Save</button></Tooltip>
  </>);
  fireEvent.focus(screen.getByText("Quote"));
  await waitFor(() => expect(hints()[0]).toHaveTextContent("Reference this page"));
  fireEvent.pointerEnter(screen.getByText("Save"), { pointerType: "mouse" });
  await waitFor(() => expect(hints()[0]).toHaveTextContent("Save to Notebook"));
  expect(hints()).toHaveLength(1);
  fireEvent.scroll(window);
  expect(hints()).toHaveLength(0);
});
