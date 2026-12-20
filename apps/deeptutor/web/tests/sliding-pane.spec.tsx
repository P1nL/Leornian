import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { SlidingPane } from "@/leornian/SlidingPane";
import { LoadProgress } from "@/leornian/LoadProgress";
import { useSlideSurface } from "@/leornian/useSlideSurface";

afterEach(() => {
  vi.restoreAllMocks();
  Reflect.deleteProperty(Element.prototype, "animate");
});

it("holds the last visible document until the newest selection is ready", async () => {
  const animate = vi.fn(() => ({ finished: Promise.resolve(), cancel: vi.fn() }));
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
  const page = (name: string, pending = false) => <SlidingPane paneKey={name} waitLabel="Reading">
    {pending ? <LoadProgress label={name} /> : name}
  </SlidingPane>;
  const { rerender } = render(page("old"));
  rerender(page("second", true));
  rerender(page("third", true));
  expect(screen.getByText("old")).toBeVisible();
  expect(screen.getByText("old")).toHaveAttribute("inert");
  expect(screen.getAllByRole("status")).toHaveLength(1);
  expect(animate).not.toHaveBeenCalled();
  await act(async () => rerender(page("third")));
  expect(animate).toHaveBeenCalledTimes(2);
  expect(screen.getByText("third")).toBeVisible();
  expect(screen.queryByText("old")).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
});

it("removes Activity when the outline is selected before the viewer becomes visible", async () => {
  const { rerender } = render(
    <SlidingPane paneKey="activity" enabled={false}>Activity</SlidingPane>,
  );
  expect(screen.getByText("Activity")).toBeInTheDocument();

  rerender(<SlidingPane paneKey="study-outline" enabled={false}>Route and nodes</SlidingPane>);
  rerender(<SlidingPane paneKey="study-outline">Route and nodes</SlidingPane>);

  expect(screen.getByText("Route and nodes")).toBeVisible();
  await waitFor(() => expect(screen.queryByText("Activity")).not.toBeInTheDocument());
});

it("keeps two panes at most, merges repeated clicks and reverses from the current offset", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 400, 200));
  const plays: { resolve: () => void; cancel: ReturnType<typeof vi.fn> }[] = [];
  const animate = vi.fn(() => {
    let resolve!: () => void;
    const finished = new Promise<void>(done => { resolve = done; });
    const cancel = vi.fn();
    plays.push({ resolve, cancel });
    return { finished, cancel, effect: { getComputedTiming: () => ({ progress: .5 }) } };
  });
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
  const pane = (order: number) => <SlidingPane paneKey={String(order)} order={order}>{order}</SlidingPane>;
  const { rerender, container } = render(pane(0));
  rerender(pane(1));
  expect(animate).toHaveBeenNthCalledWith(1, [{ transform: "translateX(400px)" }, { transform: "translateX(0px)" }],
    expect.objectContaining({ delay: 0, duration: 300, easing: "cubic-bezier(.32, .08, .24, 1)" }));
  expect(animate).toHaveBeenNthCalledWith(2, [{ transform: "translateX(0px)" }, { transform: "translateX(-400px)" }], expect.anything());
  rerender(pane(2));
  rerender(pane(2));
  expect(animate).toHaveBeenCalledTimes(4);
  expect(animate).toHaveBeenNthCalledWith(3, [{ transform: "translateX(200px)" }, { transform: "translateX(0px)" }],
    expect.objectContaining({ delay: 55 }));
  expect(plays[0].cancel).toHaveBeenCalledOnce();
  expect(plays[1].cancel).toHaveBeenCalledOnce();
  expect(screen.queryByText("1")).toBeNull();
  expect(screen.getByText("0")).toHaveAttribute("inert");
  rerender(pane(0));
  expect(animate).toHaveBeenNthCalledWith(5, [{ transform: "translateX(-300px)" }, { transform: "translateX(0px)" }],
    expect.objectContaining({ delay: 0 }));
  await act(async () => { plays[0].resolve(); plays[2].resolve(); });
  expect(container.querySelectorAll("[data-sliding-pane]")).toHaveLength(2);
  await act(async () => plays[4].resolve());
  expect(plays[5].cancel).not.toHaveBeenCalled();
  expect(container.querySelectorAll("[data-sliding-pane]")).toHaveLength(1);
  expect(screen.getByText("0")).not.toHaveAttribute("inert");
});

it("keeps the departing transcript at its latest offset even if the scroll event is still queued", () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(600);
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: vi.fn() });
  function Transcript({ name }: { name: string }) {
    const { capture, tray, showPrevious, trackScroll } = useSlideSurface(name);
    return <>
      <div ref={tray} data-testid="still" inert />
      <div key={name} ref={capture} onScrollCapture={trackScroll}>
        <div data-chat-scroll-root="" data-testid={name}>
          <p>{name} question</p><div data-course-reply-slot="">{name} reply</div>
        </div>
      </div>
      <button onClick={() => showPrevious()}>Show previous</button>
    </>;
  }
  const { rerender } = render(<Transcript name="first" />);
  const scroller = screen.getByTestId("first");
  const portal = screen.getByText("first reply");
  scroller.scrollTop = 900;
  fireEvent.scroll(scroller);
  scroller.scrollTop = 375;
  rerender(<Transcript name="next" />);
  scroller.scrollTop = 0;
  fireEvent.click(screen.getByRole("button"));
  portal.replaceChildren();
  expect(screen.getByTestId("still")).toHaveTextContent("first questionfirst reply");
  expect(scroller.scrollTop).toBe(375);
  expect(screen.getByTestId("next").scrollTop).toBe(0);
});
