import { afterEach, expect, it, vi } from "vitest";
import { createElement } from "react";
import { act, fireEvent, render } from "@testing-library/react";
import { NoteDrawer } from "@/leornian/NoteDrawer";
import { updateNoteTable } from "@/leornian/note-transitions";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(Element.prototype, "animate");
  document.body.replaceChildren();
});

it("slides the original panel out without a fold or spark, and allows immediate reopening", async () => {
  const drawer = (open: boolean) => createElement(NoteDrawer, {
    open, enabled: true, inline: false,
    children: open ? createElement("aside", { className: "dt-note-companion" }, "Question") : null,
  });
  const { container, rerender } = render(drawer(true));
  const track = container.querySelector<HTMLElement>(".dt-note-companion-track")!;
  const panel = track.querySelector("aside");
  let finish!: () => void;
  track.getAnimations = () => [{ finished: new Promise<void>(resolve => { finish = resolve; }) } as unknown as Animation];
  rerender(drawer(false));
  expect(track).toHaveAttribute("inert");
  expect(track).toHaveAttribute("data-companion-open", "false");
  expect(track.querySelector("aside")).toBe(panel);
  expect(document.querySelector(".dt-note-fold-ghost, .dt-note-fold-spark")).toBeNull();
  rerender(drawer(true));
  await act(async () => finish());
  expect(track.querySelector("aside")).toBe(panel);
  expect(track).not.toHaveAttribute("inert");
  rerender(drawer(false));
  await act(async () => finish());
  expect(track).toBeEmptyDOMElement();
});

it("resizes the drawer from its left edge and restores automatic sizing on double click", () => {
  const { getByRole } = render(createElement(NoteDrawer, {
    open: true, enabled: true, inline: false, children: createElement("aside", { className: "dt-note-companion" }),
  }));
  const grip = getByRole("separator");
  const panel = grip.parentElement!;
  grip.setPointerCapture = vi.fn();
  vi.spyOn(panel, "getBoundingClientRect").mockReturnValue(new DOMRect(800, 0, 400, 700));
  fireEvent.pointerDown(grip, { pointerId: 4, button: 0, clientX: 800 });
  expect(grip.setPointerCapture).toHaveBeenCalledWith(4);
  fireEvent.pointerMove(grip, { pointerId: 4, clientX: 610 });
  expect(panel.style.getPropertyValue("--note-user-width")).toBe("590px");
  fireEvent.pointerUp(grip, { pointerId: 4, clientX: 850 });
  fireEvent.pointerMove(grip, { pointerId: 4, clientX: 900 });
  expect(panel.style.getPropertyValue("--note-user-width")).toBe("350px");
  fireEvent.doubleClick(grip);
  expect(panel.style.getPropertyValue("--note-user-width")).toBe("");
});

it("commits new table rows and columns immediately and only animates their layout", () => {
  vi.stubGlobal("CSS", { escape: (value: string) => value });
  const root = document.createElement("div");
  root.innerHTML = `<div class="bn-block-outer" data-id="table"><table><colgroup><col></colgroup><tbody><tr><td>Text</td></tr></tbody></table></div>`;
  const block = root.firstElementChild as HTMLElement;
  const table = root.querySelector("table")!;
  const animate = vi.fn();
  block.animate = animate;
  vi.spyOn(block, "getBoundingClientRect").mockImplementation(() => new DOMRect(0, 0, 320, table.rows.length * 40));
  updateNoteTable(root, "table", "Add row", () => table.insertRow().insertCell());
  expect(animate).toHaveBeenCalledWith([{ height: "40px", overflow: "clip" }, { height: "80px", overflow: "clip" }], expect.anything());
  updateNoteTable(root, "table", "Add column", () => {
    table.querySelector("colgroup")!.append(document.createElement("col"));
    for (const column of table.querySelectorAll("col")) column.animate = animate;
    for (const row of table.rows) row.insertCell().animate = animate;
  });
  expect(animate).toHaveBeenCalledWith([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0)" }], expect.anything());
  expect(table.rows[0].cells).toHaveLength(2);
  expect(table.rows[0].cells[0].textContent).toBe("Text");
});
