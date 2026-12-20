import { act, render } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { LoadProgress, useProgressCompletion } from "@/leornian/LoadProgress";

function Surface() {
  useProgressCompletion();
  return <section className="leornian-page-sheet">
    {["First", "Second", "Third"].map(label => <LoadProgress key={label} label={label} />)}
  </section>;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(Element.prototype, "getAnimations");
  Reflect.deleteProperty(document, "timeline");
});

it("slides the sidebar list once after the visible progress line finishes", async () => {
  vi.stubGlobal("IntersectionObserver", undefined);
  Object.defineProperty(document, "timeline", { configurable: true, value: { currentTime: 460 } });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 280, 32));
  let cancelRun!: () => void, finishTail!: () => void;
  const run = new Promise<void>((_, reject) => { cancelRun = () => reject(); });
  const tail = new Promise<void>(resolve => { finishTail = resolve; });
  Object.defineProperty(Element.prototype, "getAnimations", { configurable: true, value(this: Element) {
    return this.classList.contains("dt-load-finish") ? [{ finished: tail }] : [{
      animationName: "dt-load-run", startTime: 0, effect: { getComputedTiming: () => ({ delay: 300, duration: 1500 }) }, finished: run,
    }];
  } });
  function Sidebar({ result }: { result?: string }) {
    useProgressCompletion();
    return <aside><header>Home</header><div data-sidebar-load="">
      {result ?? <LoadProgress label="Study" />}
    </div></aside>;
  }
  const { getByRole, rerender, container } = render(<Sidebar />);
  const list = container.querySelector<HTMLElement>("[data-sidebar-load]")!;
  const animate = vi.fn(() => ({ finished: Promise.resolve() }));
  Object.defineProperty(list, "animate", { value: animate });
  getByRole("status").dispatchEvent(Object.assign(new Event("animationstart", { bubbles: true }), { animationName: "dt-load-run" }));
  rerender(<Sidebar result="Courses" />);
  await act(async () => cancelRun());
  expect(list).toHaveAttribute("data-sidebar-pending");
  expect(list.querySelector(".dt-load-finish")).toHaveAttribute("data-load-visible");
  expect(animate).not.toHaveBeenCalled();
  await act(async () => finishTail());
  expect(list).not.toHaveAttribute("data-sidebar-pending");
  expect(animate).toHaveBeenCalledWith([{ transform: "translateX(100%)" }, { transform: "translateX(0)" }],
    expect.objectContaining({ duration: 300 }));
  rerender(<Sidebar result="Sorted courses" />);
  rerender(<Sidebar />);
  rerender(<Sidebar result="Cached courses" />);
  expect(animate).toHaveBeenCalledOnce();
});

it.each(["dt-load-run", "dt-load-static"])("limits %s to one line including the finishing cycle", async animationName => {
  vi.stubGlobal("IntersectionObserver", undefined);
  Object.defineProperty(document, "timeline", { configurable: true, value: { currentTime: 480 } });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 500, 32));
  let finishTail!: () => void;
  const tail = new Promise<void>(resolve => { finishTail = resolve; });
  const cancel: Array<() => void> = [];
  Object.defineProperty(Element.prototype, "getAnimations", { configurable: true, value(this: Element) {
    if (this.classList.contains("dt-load-finish")) return [{ finished: tail }];
    const finished = new Promise<void>((_, reject) => { cancel.push(() => reject()); });
    return [{ animationName, startTime: 0, effect: { getComputedTiming: () => ({ delay: 300, duration: 1500 }) }, finished }];
  } });
  const { container, getAllByRole } = render(<Surface />);
  const lines = getAllByRole("status");
  const visible = () => container.querySelectorAll("[data-load-visible]");
  expect(visible()).toHaveLength(0);
  for (const line of lines) {
    line.dispatchEvent(Object.assign(new Event("animationstart", { bubbles: true }), { animationName }));
  }
  expect(visible()).toHaveLength(1);
  expect(lines[0]).toHaveAttribute("data-load-visible");
  await act(async () => cancel[0]());
  expect(visible()).toHaveLength(1);
  if (animationName === "dt-load-run") {
    expect(container.querySelector(".dt-load-finish")).toHaveAttribute("data-load-visible");
    expect(lines[1]).not.toHaveAttribute("data-load-visible");
    await act(async () => finishTail());
  }
  expect(container.querySelector(".dt-load-finish")).toBeNull();
  expect(lines[1]).toHaveAttribute("data-load-visible");
  expect(visible()).toHaveLength(1);
  await act(async () => cancel[1]());
  expect(lines[2]).toHaveAttribute("data-load-visible");
  expect(visible()).toHaveLength(1);
});
