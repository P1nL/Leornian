import { act, fireEvent, render, screen } from "@testing-library/react";
import { useDeferredValue, useLayoutEffect, useRef } from "react";
import { afterEach, expect, it, vi } from "vitest";
import SessionLoadingView from "@/components/chat/home/SessionLoadingView";
import ChatWelcome from "@/components/chat/home/ChatWelcome";
import { SlidingPane } from "@/leornian/SlidingPane";
import { PagePending, PageStage, StartupOwl, usePageOpening, useStartupCheck, useStartupSidebar, useWorkbenchReveal, WorkbenchPending } from "@/leornian/PageStage";
import { workbenchRoutes } from "@/leornian/workbench-routes";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));

function watchSlides() {
  const plays: { resolve: () => void; cancel: ReturnType<typeof vi.fn> }[] = [];
  const animate = vi.fn(() => {
    let resolve!: () => void;
    const finished = new Promise<void>(done => { resolve = done; });
    const cancel = vi.fn();
    plays.push({ resolve, cancel });
    return { finished, cancel, finish: resolve, effect: { getComputedTiming: () => ({ progress: .4 }) } };
  });
  Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
  return { animate, plays };
}

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(Element.prototype, "animate");
});

function DocumentPage({ loading, identity = "first" }: { loading: boolean; identity?: string }) {
  usePageOpening(loading, identity);
  return <article>Document</article>;
}

it("uses the same descent for every workbench entry without waiting for data or replaying on completion", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const route = (path: string, loading: boolean) => <PageStage pageKey={path} pageBar={<nav>{path}</nav>}>
    <DocumentPage loading={loading} identity={path} />
    {loading && <PagePending label="Fetching rows" />}
  </PageStage>;
  const { container, rerender } = render(route("/chat", false));
  const stage = container.querySelector("[data-page-phase]");
  await act(async () => plays[0].resolve());
  for (const path of Object.values(workbenchRoutes)) {
    animate.mockClear();
    rerender(route(path, true));
    expect(stage).toHaveAttribute("data-page-phase", "descending");
    const frame = screen.getByRole("navigation").parentElement;
    expect(animate.mock.instances[0]).toBe(frame);
    expect(frame).toContainElement(screen.getByRole("article"));
    expect(animate).toHaveBeenCalledWith([{ transform: "translateY(-100%)" }, { transform: "translateY(0%)" }],
      expect.objectContaining({ duration: 320, delay: 0 }));
    expect(screen.getByRole("status", { name: "Fetching rows" }).closest(".leornian-page-sheet")).not.toHaveAttribute("inert");
    await act(async () => plays.at(-1)!.resolve());
    act(() => vi.advanceTimersByTime(1500));
    expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
    expect(stage).toHaveAttribute("data-page-phase", "ready");
    rerender(route(path, false));
    expect(screen.queryByRole("status", { name: "Fetching rows" })).toBeNull();
    expect(animate).toHaveBeenCalledOnce();
  }
});

it("keeps the scrolled bank node under the descending page after releasing its live frame", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage } as unknown as CanvasRenderingContext2D);
  const { plays } = watchSlides();
  function Bank() {
    const slot = useRef<HTMLDivElement>(null);
    useLayoutEffect(() => {
      const frame = document.createElement("iframe");
      slot.current!.append(frame);
      frame.contentDocument!.body.innerHTML = `<div class="course-slide"><div>
        <section class="dt-bank"><h2>Node 2</h2><canvas id="mesh"></canvas><input autofocus><script></script></section>
      </div></div>`;
      return () => frame.remove();
    }, []);
    return <div data-feature-page><div ref={slot} /></div>;
  }
  const { container, rerender } = render(<PageStage pageKey="/programming/bank" pageBar={<nav>Bank</nav>}><Bank /></PageStage>);
  await act(async () => plays[0].resolve());
  const scroller = container.querySelector("[data-feature-page]")!;
  const original = container.querySelector("iframe")!.contentDocument!.querySelector("canvas");
  scroller.scrollTop = 120;
  fireEvent.scroll(scroller);
  rerender(<PageStage pageKey="/programming/study" pageBar={<nav>Study</nav>}>Study</PageStage>);
  const still = container.querySelector(".leornian-page-still")!;
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "descending");
  expect(still).toHaveAttribute("inert");
  expect(still.querySelector("iframe")).toBeNull();
  expect(still.querySelector("[data-feature-page]")?.scrollTop).toBe(120);
  expect(still.querySelector("[data-feature-page]")).not.toBe(scroller);
  expect(scroller.querySelector("[data-bank-still]")).toBeNull();
  const preview = still.querySelector("[data-bank-still]")!.shadowRoot!;
  expect(preview.querySelector("h2")?.textContent).toBe("Node 2");
  expect(preview.querySelector("#mesh")).not.toBeNull();
  expect(drawImage.mock.calls[0]?.[0] === original).toBe(true);
  expect(preview.querySelector("script, [autofocus]")).toBeNull();
  await act(async () => plays.at(-1)!.resolve());
  expect(still).toBeEmptyDOMElement();
  rerender(<PageStage pageKey="/programming/bank" pageBar={<nav>Bank</nav>}><Bank /></PageStage>);
  await act(async () => plays.at(-1)!.resolve());
  const live = container.querySelector("iframe")!;
  expect(live.closest("[inert]")).toBeNull();
  expect(live.contentDocument!.querySelector("input")?.disabled).toBe(false);
  expect(container.querySelector("[data-bank-still]")).toBeNull();
});

it("interrupts a workbench descent even while the next route is suspended", async () => {
  const { animate, plays } = watchSlides();
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  function Delayed(): never { throw pending; }
  const { container, rerender } = render(<PageStage pageKey="/calendar">Calendar</PageStage>);
  rerender(<PageStage pageKey="/notebooks"><Delayed /></PageStage>);
  expect(container.querySelector(".leornian-workbench-pending")).toBeInTheDocument();
  rerender(<PageStage pageKey="/knowledge-bases">Knowledge</PageStage>);
  expect(plays[0].cancel).toHaveBeenCalledOnce();
  expect(plays[1].cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(-36%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 55 }));
  await act(async () => { release(); plays[0].resolve(); plays[1].resolve(); });
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "descending");
  await act(async () => plays[2].resolve());
  expect(screen.getByText("Knowledge")).toBeVisible();
  expect(container.querySelector(".leornian-workbench-pending")).toBeNull();
  expect(animate).toHaveBeenCalledTimes(3);
});

it("still blocks workbench access checks and unrelated detail-page loading", () => {
  const { container, rerender } = render(<PageStage pageKey="/notebooks"><PagePending blocking /></PageStage>);
  expect(container.querySelector(".leornian-page-back")).not.toHaveAttribute("hidden");
  expect(container.querySelector(".leornian-page-sheet")).toHaveAttribute("inert");
  rerender(<PageStage pageKey="/unrelated/example"><DocumentPage loading /></PageStage>);
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "waiting");
});

it("holds the shared shell across a delayed module switch and keeps subsequent data waits local", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { plays, animate } = watchSlides();
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  function Delayed(): never { throw pending; }
  const page = (path: string, body: React.ReactNode) =>
    <PageStage pageKey={path} pageBar={<nav className="dt-page-bar">{path}</nav>}>{body}</PageStage>;
  const { container, rerender } = render(page("/calendar", <article>Calendar</article>));
  const bar = screen.getByRole("navigation");
  await act(async () => plays[0].resolve());
  rerender(page("/space/skills", <Delayed />));
  act(() => vi.advanceTimersByTime(2000));
  expect(container.querySelector(".leornian-page-still")).toHaveTextContent("Calendar");
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  expect(container.querySelector(".dt-load-overlay")).toBeInTheDocument();
  await act(async () => {
    rerender(page("/space/skills", <><article>Skills</article><PagePending label="Loading skills" /></>));
    release();
  });
  expect(screen.getByRole("navigation")).toBe(bar);
  expect(animate.mock.instances[1]).toBe(bar.parentElement);
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(-100%)" }, { transform: "translateY(0%)" }], expect.anything());
  await act(async () => plays[1].resolve());
  expect(screen.getByRole("status", { name: "Loading skills" })).toBeVisible();
  expect(screen.getByText("Skills").closest("[inert]")).toBeNull();
  rerender(page("/space/skills", <PagePending blocking />));
  expect(container.querySelector(".leornian-page-sheet")).toHaveAttribute("inert");
  expect(container.querySelector(".leornian-page-back")).not.toHaveAttribute("hidden");
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(100%)" }, { transform: "translateY(0)" }], expect.anything());
  rerender(page("/space/skills", <article>Allowed</article>));
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "covering");
  await act(async () => plays[2].resolve());
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }], expect.anything());
  await act(async () => plays[3].resolve());
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  expect(screen.getByText("Allowed")).toBeVisible();
});

it("holds the collection list through route and data waits, then slides between folders without an owl", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { plays } = watchSlides();
  const { container, rerender } = render(<PageStage pageKey="/notebooks">Collections</PageStage>);
  const stage = container.querySelector("[data-page-phase]");
  const folder = (path: string, loading: boolean) =>
    <PageStage pageKey={path}><DocumentPage identity={path} loading={loading} /></PageStage>;
  await act(async () => plays[0].resolve());
  rerender(<PageStage pageKey="/notebooks/one"><PagePending /></PageStage>);
  expect(stage).toHaveAttribute("data-page-phase", "preparing");
  for (const path of ["/notebooks/one", "/notebooks/two"]) {
    rerender(folder(path, true));
    act(() => vi.advanceTimersByTime(1200));
    expect(stage).toHaveAttribute("data-page-phase", "preparing");
    expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
    expect(container.querySelector(".leornian-page-still")).toHaveTextContent(path.endsWith("one") ? "Collections" : "Document");
    rerender(folder(path, false));
    expect(stage).toHaveAttribute("data-page-phase", "sliding");
    await act(async () => plays.at(-2)!.resolve());
    expect(stage).toHaveAttribute("data-page-phase", "ready");
  }
  rerender(<PageStage pageKey="/notebooks/locked"><PagePending blocking /></PageStage>);
  expect(stage).toHaveAttribute("data-page-phase", "waiting");
});

it("reveals late workbench results in place just once, without a placeholder grid", async () => {
  const { animate, plays } = watchSlides();
  function Results({ loading }: { loading: boolean }) {
    const results = useWorkbenchReveal(loading);
    return loading ? <PagePending label="Fetching rows" /> : <div ref={results}>Real rows</div>;
  }
  const tree = (loading: boolean) => <PageStage pageKey="/kanban">
    <Results loading={loading} />
  </PageStage>;
  const { rerender } = render(tree(true));
  expect(screen.getByRole("status", { name: "Fetching rows" }).childElementCount).toBe(0);
  await act(async () => plays[0].resolve());
  animate.mockClear();
  rerender(tree(false));
  expect(animate).toHaveBeenCalledWith([{ clipPath: "inset(0 0 100% 0)" }, { clipPath: "inset(0)" }], expect.anything());
  rerender(tree(false));
  expect(animate).toHaveBeenCalledOnce();
});

it("keeps the notebook until the editor is ready and freezes its contents before teardown", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { plays, animate } = watchSlides();
  function Editor({ loading }: { loading: boolean }) {
    usePageOpening(loading, "one");
    const editor = useRef<HTMLDivElement>(null);
    useLayoutEffect(() => {
      const host = editor.current!;
      return () => host.replaceChildren();
    }, []);
    return <div className="dt-note-workspace"><div className="dt-note-main">
      <div className="dt-note-editor" ref={editor}>{!loading && <p id="block">Note text</p>}</div>
    </div></div>;
  }
  const page = (loading: boolean) => <PageStage pageKey="/co-writer/one"><Editor loading={loading} /></PageStage>;
  const { container, rerender } = render(<PageStage pageKey="/co-writer">Library</PageStage>);
  const stage = container.querySelector("[data-page-phase]");
  await act(async () => plays[0].resolve());
  rerender(page(true));
  act(() => vi.advanceTimersByTime(1000));
  expect(stage).toHaveAttribute("data-page-phase", "preparing");
  expect(screen.getByText("Library").closest("[inert]")).not.toBeNull();
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  rerender(page(false));
  expect(stage).toHaveAttribute("data-page-phase", "sliding");
  expect(animate).toHaveBeenCalledTimes(3);
  await act(async () => plays[1].resolve());
  const main = container.querySelector(".dt-note-main")!;
  main.scrollTop = 73;
  rerender(<PageStage pageKey="/calendar">Calendar</PageStage>);
  expect(stage).toHaveAttribute("data-page-phase", "descending");
  const note = screen.getByText("Note text");
  expect(note.closest("[inert]")).toHaveAttribute("aria-hidden", "true");
  expect(note).not.toHaveAttribute("id");
  expect(note.closest(".dt-note-main")?.scrollTop).toBe(73);
  await act(async () => plays.at(-1)!.resolve());
  expect(screen.queryByText("Note text")).toBeNull();
});

it.each(["/co-writer", "/notebooks", "/knowledge-bases", "/learning/reading", "/memory"])("waits for the actual list before sliding back to %s", async path => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width: 640 } as DOMRect);
  const { animate, plays } = watchSlides();
  const detail = path === "/memory" ? "/memory/l2/one" : `${path}/one`;
  const { container, rerender } = render(<PageStage pageKey={detail}>Body</PageStage>);
  const list = (loading: boolean) => <PageStage pageKey={path}>
    <DocumentPage loading={loading} />
  </PageStage>;
  await act(async () => plays[0].resolve());
  rerender(list(true));
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "preparing");
  expect(screen.getByText("Body").closest("[inert]")).not.toBeNull();
  expect(animate).toHaveBeenCalledOnce();
  rerender(list(false));
  expect(animate).toHaveBeenNthCalledWith(2, [{ transform: "translateX(-640px)" }, { transform: "translateX(0px)" }], expect.anything());
  await act(async () => plays[1].resolve());
  expect(screen.queryByText("Body")).toBeNull();
});

it("keeps a slow chat cancellable without obscuring the previous messages or replaying stale navigation", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const cancel = vi.fn();
  const { plays } = watchSlides();
  const { container, rerender } = render(<PageStage pageKey="/chat/one"><div data-chat-scroll-root="">First</div></PageStage>);
  await act(async () => plays[0].resolve());
  rerender(<PageStage pageKey="/chat/two"><SessionLoadingView onCancel={cancel} /></PageStage>);
  act(() => vi.advanceTimersByTime(1600));
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  expect(container.querySelector(".leornian-page-still")).toHaveTextContent("First");
  expect(container.querySelector(".dt-load-overlay")).toHaveAttribute("role", "status");
  const button = screen.getByRole("button", { name: "Cancel" });
  expect(button.closest("[inert]")).toBeNull();
  fireEvent.click(button);
  expect(cancel).toHaveBeenCalledOnce();
  rerender(<PageStage pageKey="/chat/three"><div data-chat-scroll-root="">Third</div></PageStage>);
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "sliding");
  expect(container.querySelector(".dt-load-overlay")).toBeNull();
  await act(async () => plays[1].resolve());
  expect(screen.getByText("Third")).toBeVisible();
  expect(container.querySelector(".leornian-page-still")).toBeEmptyDOMElement();
});

it("retains a readable old chat with reduced motion and replaces it immediately once ready", () => {
  const { animate } = watchSlides();
  const normal = window.matchMedia("(prefers-reduced-motion: reduce)");
  vi.stubGlobal("matchMedia", () => ({ ...normal, matches: true }));
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { container, rerender } = render(<PageStage pageKey="/chat/one">First</PageStage>);
  rerender(<PageStage pageKey="/chat/two"><SessionLoadingView /></PageStage>);
  expect(container.querySelector(".leornian-page-still")).toHaveTextContent("First");
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  rerender(<PageStage pageKey="/chat/two">Second</PageStage>);
  expect(screen.queryByText("First")).toBeNull();
  expect(screen.getByText("Second")).toBeVisible();
  expect(animate).not.toHaveBeenCalled();
});

it.each(["/programming/study", "/programming/bank", "/programming/toolkit", "/learning", "/learning/practice", "/agents"])(
  "keeps the frame visible on %s while a local region is fetching", async path => {
    const { plays } = watchSlides();
    const { container } = render(<PageStage pageKey={path}><DocumentPage loading /><PagePending /></PageStage>);
    await act(async () => plays[0].resolve());
    expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
    expect(container.querySelector(".dt-load-line")).toBeInTheDocument();
    expect(screen.getByText("Document").closest("[inert]")).toBeNull();
  },
);

it("moves only the page frame and keeps all sections at their final offsets", () => {
  const { animate, plays } = watchSlides();
  const view = (name: string) => <PageStage pageKey="/library">
    <section data-feature-page=""><div data-page-container="">
      <header data-page-header=""><h1>Library</h1></header>
      <nav>Tabs</nav>
      <form><input aria-label="query" /></form>
      <div className="dt-page-grid"><div>{name}</div><button>Open</button></div>
    </div></section>
  </PageStage>;
  const { container, rerender } = render(view("First"));
  expect(animate.mock.instances[0]).toBe(container.querySelector(".leornian-page-sheet"));
  expect(animate).toHaveBeenCalledWith([{ transform: "translateY(-100%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 0, duration: 320, easing: "cubic-bezier(.32, .08, .24, 1)" }));
  rerender(view("Updated"));
  fireEvent.keyDown(screen.getByLabelText("query"), { key: "a" });
  expect(animate).toHaveBeenCalledOnce();
  expect(plays[0].cancel).not.toHaveBeenCalled();
});

it("resumes the remaining frame travel without nudging controls on consecutive clicks", async () => {
  const { animate, plays } = watchSlides();
  const route = (key: string) => <PageStage pageKey={key}><form>{key}</form></PageStage>;
  const { rerender } = render(route("/one"));
  rerender(route("/two"));
  expect(plays[0].cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenNthCalledWith(2, [{ transform: "translateY(-60%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 55, duration: 192 }));
  await act(async () => plays[0].resolve());
  fireEvent.wheel(screen.getByText("/two"));
  expect(plays[1].cancel).not.toHaveBeenCalled();
  expect(animate).toHaveBeenCalledTimes(2);
});

it("keeps the composer still behind both the startup and slow-page curtains", async () => {
  const { animate, plays } = watchSlides();
  const tree = (pending: boolean) => <StartupOwl label="Starting" pending={false}>
    <PageStage pageKey="/chat">
      {pending && <PagePending />}
      <div className="dt-composer-surface">Composer</div>
    </PageStage>
  </StartupOwl>;
  const { rerender } = render(tree(true));
  expect(animate).not.toHaveBeenCalled();
  rerender(tree(false));
  expect(animate.mock.instances[0]).toBe(screen.getByText("Composer").closest("[data-starting]")?.nextElementSibling);
  await act(async () => plays[0].resolve());
  rerender(tree(true));
  expect(animate).toHaveBeenCalledOnce();
  rerender(tree(false));
  expect(animate.mock.instances[1]).toBe(screen.getByText("Composer").closest(".leornian-page-stage")?.querySelector(".leornian-page-back"));
  await act(async () => plays[1].resolve());
  expect(animate).toHaveBeenCalledTimes(2);
});

it("keeps a local horizontal navigation free of vertical section travel", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const route = (id: number) => <PageStage pageKey={`/chat/${id}`}>
    <div data-chat-scroll-root="true">Messages</div><div className="dt-composer-surface">Composer</div>
  </PageStage>;
  const { rerender } = render(route(1));
  await act(async () => plays[0].resolve());
  animate.mockClear();
  rerender(route(2));
  expect(animate).toHaveBeenCalledTimes(2);
  expect(animate.mock.instances.every(node => (node as unknown as HTMLElement).hasAttribute("data-chat-scroll-root"))).toBe(true);
});

function StartupCheck({ state, children }: { state: "checking" | "guide" | "done"; children?: React.ReactNode }) {
  useStartupCheck(state === "checking", state === "guide");
  return state === "guide" ? <button>Welcome</button> : state === "done" ? children : null;
}

function Sidebar({ loading }: { loading: boolean }) {
  return <aside {...useStartupSidebar(loading, false)}>Navigation</aside>;
}

it.each([true, false])("waits for both sidebar entry and initial content (page first: %s)", async pageFirst => {
  const { animate, plays } = watchSlides();
  const tree = (sidebar: boolean, content: boolean) => <StartupOwl label="Opening" pending={false}>
    <Sidebar loading={sidebar} />
    <PageStage pageKey="/calendar">{content ? <WorkbenchPending /> : <article>Calendar</article>}</PageStage>
  </StartupOwl>;
  const { rerender } = render(tree(true, true));
  const owl = screen.getByRole("status", { name: "Opening" });
  const sidebar = screen.getByText("Navigation");
  expect(sidebar).toHaveAttribute("data-startup-sidebar", "waiting");
  expect(animate).not.toHaveBeenCalled();
  if (pageFirst) rerender(tree(true, false));
  rerender(tree(false, !pageFirst));
  expect(animate.mock.instances[0]).toBe(sidebar);
  expect(animate).toHaveBeenCalledWith([{ transform: "translateX(-100%)" }, { transform: "translateX(0)" }], expect.anything());
  expect(animate).toHaveBeenCalledOnce();
  await act(async () => plays[0].resolve());
  if (!pageFirst) {
    expect(animate).toHaveBeenCalledOnce();
    rerender(tree(false, false));
  }
  expect(animate.mock.instances[1]).toBe(owl);
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }], expect.anything());
  await act(async () => plays[1].resolve());
  expect(owl).not.toBeInTheDocument();
  expect(sidebar).not.toHaveAttribute("data-startup-sidebar");
  rerender(tree(true, false));
  rerender(tree(false, false));
  expect(animate).toHaveBeenCalledTimes(2);
});

it("keeps one startup owl until language, setup and the first page are ready, then slides only the cover", async () => {
  const { animate, plays } = watchSlides();
  const cancel = vi.fn();
  const tree = (language: boolean, setup: boolean, pending: boolean, page = "/chat") =>
    <StartupOwl label="Opening" pending={!language}>
      <StartupCheck state={setup ? "done" : "checking"}>
        <PageStage pageKey={page}>
          <DocumentPage loading={pending} />
          {pending && <PagePending onCancel={cancel} />}
        </PageStage>
      </StartupCheck>
    </StartupOwl>;
  const { container, rerender } = render(tree(false, false, true));
  const owl = screen.getByRole("status", { name: "Opening" });
  expect(screen.queryByText("Document")).toBeNull();
  rerender(tree(true, false, true));
  rerender(tree(true, true, true));
  expect(container.querySelectorAll("[data-owl-animated='loading']")).toHaveLength(1);
  expect(screen.getByText("Document").closest("[inert]")).not.toBeNull();
  expect(animate).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(cancel).toHaveBeenCalledOnce();
  rerender(tree(true, true, false));
  expect(animate.mock.instances[0]).toBe(owl);
  expect(animate).toHaveBeenCalledWith([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }], expect.anything());
  await act(async () => plays[0].resolve());
  expect(owl).not.toBeInTheDocument();
  expect(animate).toHaveBeenCalledOnce();
  expect(screen.getByText("Document").closest("[inert]")).toBeNull();
  rerender(tree(true, true, false, "/learning"));
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "descending");
});

it("hands the startup position to the welcome guide without a second animation", () => {
  const { animate } = watchSlides();
  const { rerender } = render(<StartupOwl label="Opening" />);
  rerender(<StartupOwl label="Opening" pending={false}><StartupCheck state="guide" /></StartupOwl>);
  expect(screen.getByRole("button", { name: "Welcome" })).toBeVisible();
  expect(screen.queryByRole("status", { name: "Opening" })).toBeNull();
  expect(animate).not.toHaveBeenCalled();
});

it("drops the startup cover immediately with reduced motion, without remounting the page", () => {
  const { animate } = watchSlides();
  const normal = window.matchMedia("(prefers-reduced-motion: reduce)");
  vi.stubGlobal("matchMedia", () => ({ ...normal, matches: true }));
  const tree = (loading: boolean) => <StartupOwl label="Opening" pending={false}>
    <PageStage pageKey="/chat"><DocumentPage loading={loading} /></PageStage>
  </StartupOwl>;
  const { rerender } = render(tree(true));
  const article = screen.getByText("Document");
  expect(screen.getByRole("status", { name: "Opening" })).toBeVisible();
  rerender(tree(false));
  expect(screen.getByText("Document")).toBe(article);
  expect(screen.queryByRole("status", { name: "Opening" })).toBeNull();
  expect(animate).not.toHaveBeenCalled();
});

it("slides the owl down only when the last dependency settles", async () => {
  const { animate, plays } = watchSlides();
  const tree = (loading: boolean, pending: boolean) => <PageStage>
    <DocumentPage loading={loading} />
    {pending && <PagePending label="Opening session" />}
  </PageStage>;
  const { container, rerender } = render(tree(true, true));
  const phase = container.querySelector("[data-page-phase]");
  const sheet = screen.getByText("Document").closest(".leornian-page-sheet");
  const back = container.querySelector(".leornian-page-back");
  expect(sheet).toHaveAttribute("inert");
  expect(back?.querySelector("[data-owl-animated='loading']")).toBeInTheDocument();
  expect(screen.getByText("Opening session")).toHaveClass("sr-only");
  rerender(tree(false, true));
  expect(phase).toHaveAttribute("data-page-phase", "waiting");
  expect(animate).not.toHaveBeenCalled();
  rerender(tree(false, false));
  expect(phase).toHaveAttribute("data-page-phase", "revealing");
  expect(animate.mock.instances[0]).toBe(back);
  expect(animate).toHaveBeenCalledWith([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }], expect.anything());
  expect(back).not.toHaveAttribute("hidden");
  plays[0].cancel.mockImplementation(() => expect(back).toHaveAttribute("hidden"));
  await act(async () => plays[0].resolve());
  expect(plays[0].cancel).toHaveBeenCalledOnce();
  expect(phase).toHaveAttribute("data-page-phase", "ready");
  expect(back).toHaveAttribute("hidden");
  expect(sheet).not.toHaveAttribute("inert");
});

it("keeps the owl as the only visible control during a cold or slow session and exposes retry on failure", () => {
  const cancel = vi.fn(), retry = vi.fn();
  const tree = (failed: boolean) => <PageStage>
    <SessionLoadingView failed={failed} onCancel={cancel} onRetry={retry} />
  </PageStage>;
  const { rerender } = render(tree(false));
  const close = screen.getByRole("button", { name: "Cancel" });
  expect(close.closest(".leornian-page-back")).not.toHaveAttribute("inert");
  expect(close.closest(".leornian-loading-mark")?.querySelector("[data-owl-animated='loading']")).toBeInTheDocument();
  expect(close).toBeEmptyDOMElement();
  expect(screen.getByText("Loading conversation")).toHaveClass("sr-only");
  fireEvent.click(close);
  expect(cancel).toHaveBeenCalledOnce();
  rerender(tree(true));
  expect(screen.getByText("Failed to load session")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(retry).toHaveBeenCalledOnce();
  rerender(tree(false));
  expect(screen.getByText("Loading conversation").closest(".leornian-page-stage")).toHaveAttribute("data-page-phase", "waiting");
});

it("uses the same loading owl for startup, standalone and slow session loading", () => {
  vi.useFakeTimers();
  try {
    const { container, rerender } = render(<StartupOwl label="Loading..." />);
    expect(container.querySelectorAll("[data-owl-animated='loading']")).toHaveLength(1);
    rerender(<PagePending />);
    expect(container.querySelectorAll("[data-owl-animated='loading']")).toHaveLength(1);
    expect(screen.getByText("Loading...")).toHaveClass("sr-only");
    rerender(<SessionLoadingView />);
    act(() => vi.advanceTimersByTime(8000));
    expect(screen.getByText("Still loading…")).toHaveClass("sr-only");
    expect(container.querySelectorAll("[data-owl-animated='loading']")).toHaveLength(1);
  } finally {
    vi.useRealTimers();
  }
});

it("ignores an interrupted slide and leaves a cached document in place during revalidation", async () => {
  const { animate, plays } = watchSlides();
  const tree = (identity: string, loading: boolean) => <PageStage pageKey={identity}>
    <DocumentPage identity={identity} loading={loading} />
  </PageStage>;
  const { container, rerender } = render(tree("first", false));
  const phase = container.querySelector("[data-page-phase]");
  rerender(tree("second", true));
  expect(plays[0].cancel).toHaveBeenCalledOnce();
  await act(async () => plays[0].resolve());
  expect(phase).toHaveAttribute("data-page-phase", "waiting");
  rerender(tree("second", false));
  await act(async () => plays[1].resolve());
  rerender(tree("second", true));
  expect(phase).toHaveAttribute("data-page-phase", "ready");
  expect(animate).toHaveBeenCalledTimes(2);
});

it("switches directly to the ready page with reduced motion", () => {
  const { animate } = watchSlides();
  const normal = window.matchMedia("(prefers-reduced-motion: reduce)");
  vi.stubGlobal("matchMedia", () => ({ ...normal, matches: true }));
  const { container, rerender } = render(<PageStage><DocumentPage loading /></PageStage>);
  rerender(<PageStage><DocumentPage loading={false} /></PageStage>);
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "ready");
  expect(animate).not.toHaveBeenCalled();
});

it("never raises the previous page while the destination is suspended or superseded", async () => {
  const { animate, plays } = watchSlides();
  let resolveSlow!: () => void;
  const slow = new Promise<void>(resolve => { resolveSlow = resolve; });
  let loaded = false;
  function Destination({ name }: { name: string }) {
    const visible = useDeferredValue(name);
    if (visible === "slow" && !loaded) throw slow;
    return <article>{visible}</article>;
  }
  const route = (name: string) => <PageStage pageKey={name}><Destination name={name} /></PageStage>;
  const { rerender, container } = render(route("first"));
  await act(async () => plays[0].resolve());
  rerender(route("slow"));
  expect(screen.queryByText("first")).toBeNull();
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "waiting");
  expect(animate).toHaveBeenCalledTimes(1);
  rerender(route("last"));
  expect(screen.getByText("last")).toBeVisible();
  expect(animate).toHaveBeenCalledTimes(2);
  await act(async () => { loaded = true; resolveSlow(); plays[1].resolve(); });
  expect(screen.queryByText("slow")).toBeNull();
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "ready");
  expect(animate).toHaveBeenCalledTimes(2);
});

it("retargets a full-height descent without showing the owl or accepting stale completions", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const route = (name: string) => <PageStage pageKey={name}><button>{name}</button></PageStage>;
  const { container, rerender } = render(route("/first"));
  await act(async () => plays[0].resolve());
  rerender(route("/second"));
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(-100%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 0 }));
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  expect(screen.getByText("/first").closest("[inert]")).toHaveAttribute("aria-hidden", "true");
  rerender(route("/third"));
  expect(plays[1].cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(-60%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 55 }));
  await act(async () => plays[1].resolve());
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "descending");
  await act(async () => plays[2].resolve());
  expect(container.querySelector(".leornian-page-still")).toBeEmptyDOMElement();
  expect(screen.getByRole("button")).toHaveTextContent("/third");
});

it("keeps the old header through a detail load and slides both complete frames", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const page = (path: string, pending = false) => <PageStage pageKey={path}
    pageBar={<nav className="dt-page-bar"><button>{path}</button></nav>}>
    {pending ? <PagePending /> : <article>{path} body</article>}
  </PageStage>;
  const { rerender, container } = render(page("/notebooks"));
  await act(async () => plays[0].resolve());
  rerender(page("/notebooks/one", true));
  const previous = container.querySelector(".leornian-page-still");
  expect(previous).toHaveAttribute("inert");
  expect(previous).toContainElement(screen.getByText("/notebooks"));
  rerender(page("/notebooks/one"));
  expect(animate.mock.instances[1]).toBe(screen.getByText("/notebooks/one").closest(".leornian-page-frame"));
  expect(animate.mock.instances[2]).toBe(screen.getByText("/notebooks").closest(".leornian-page-frame"));
  await act(async () => plays[1].resolve());
  expect(previous).toBeEmptyDOMElement();
});

it.each(["/chat", "/programming/study"])("positions the welcome in the moving frame before %s settles", async path => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { plays, animate } = watchSlides();
  const { rerender } = render(<PageStage pageKey="/calendar" pageBar={<nav>Calendar</nav>}>Calendar</PageStage>);
  await act(async () => plays[0].resolve());
  rerender(<PageStage pageKey={path} pageBar={<nav>New</nav>}><ChatWelcome /><textarea /></PageStage>);
  const mark = screen.getByText("Leornian");
  const layer = mark.closest(".leornian-welcome-layer");
  expect(layer?.parentElement).toBe(animate.mock.instances[1]);
  expect(layer?.parentElement).toContainElement(screen.getByRole("textbox"));
  expect(mark.closest("[data-chat-welcome]")).toBeNull();
  await act(async () => plays[1].resolve());
  expect(screen.getByText("Leornian")).toBe(mark);
  expect(mark.closest(".leornian-welcome-layer")?.parentElement).toHaveAttribute("data-page-phase", "ready");
});

it("uses a single stationary welcome while changing the top bar and composer", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { plays, animate } = watchSlides();
  const page = (path: string, pending = false) => <PageStage pageKey={path}
    pageBar={<nav className="dt-page-bar">{path}</nav>}>
    {pending ? <PagePending /> : <><ChatWelcome /><textarea aria-label={path} />
      {path === "/chat" && <div className="fixed translate-x-full" role="dialog" aria-hidden="true">Preview drawer</div>}
    </>}
  </PageStage>;
  const { rerender } = render(page("/chat"));
  await act(async () => plays[0].resolve());
  const mark = screen.getByText("Leornian");
  const layer = mark.closest(".leornian-welcome-layer");
  expect(layer).toBeInTheDocument();
  rerender(page("/programming/study", true));
  expect(layer).toContainElement(mark);
  expect(screen.queryByText("Preview drawer")).toBeNull();
  rerender(page("/programming/study"));
  expect(mark.closest(".leornian-welcome-layer")).toBeInTheDocument();
  expect(animate.mock.instances[1]).toBe(screen.getByText("/programming/study").closest(".leornian-page-frame"));
  await act(async () => plays[1].resolve());
  expect(screen.getByText("Leornian")).toBe(mark);
  expect(layer).toContainElement(mark);
  rerender(page("/chat"));
  expect(layer).toContainElement(mark);
  await act(async () => plays[3].resolve());
  expect(screen.getByText("Leornian")).toBe(mark);
});

it.each([["/chat", "/chat/existing"], ["/programming/study", "/chat/existing"], ["/chat", "/programming/study"]])(
  "carries the welcome away with the old frame from %s to %s", async (from, to) => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 640, 400));
  const { plays, animate } = watchSlides();
  const page = (key: string, content: React.ReactNode) => <PageStage pageKey={key}
    pageBar={<nav className="dt-page-bar">{key}</nav>}>{content}</PageStage>;
  const { rerender, container } = render(page(from, <ChatWelcome />));
  await act(async () => plays[0].resolve());
  const mark = screen.getByText("Leornian");
  rerender(page(to, <PagePending />));
  expect(container.querySelector("[data-page-phase]")).toHaveAttribute("data-page-phase", "preparing");
  if (to !== "/programming/study") expect(container.querySelector(".leornian-page-still")).toContainElement(mark);
  rerender(page(to, <div data-chat-scroll-root="">History</div>));
  expect(animate).toHaveBeenNthCalledWith(2, [{ transform: "translateX(640px)" }, { transform: "translateX(0px)" }], expect.anything());
  expect(animate.mock.instances[1]).toBe(screen.getByText("History").closest(".leornian-page-frame"));
  expect(animate.mock.instances[2]).toBe(mark.closest(".leornian-page-frame"));
  expect(mark.closest("[inert]")).not.toBeNull();
  await act(async () => plays[1].resolve());
  expect(mark).not.toBeInTheDocument();
});

it.each([["/chat", "/chat/existing"], ["/programming/study", "/chat/existing"], ["/chat", "/programming/study"]])(
  "slides the welcome and transcript separately from the docking composer from %s to %s", async (from, to) => {
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      return new DOMRect(0, this.closest(".leornian-page-still") ? 200 : 600, 640, 96);
    });
    const { plays, animate } = watchSlides();
    const page = (key: string, landing: boolean) => <PageStage pageKey={key}
      pageBar={<nav className="dt-page-bar">{key}</nav>}>
      {landing ? <ChatWelcome /> : to === "/programming/study"
        ? <div data-study-transcript="">Messages</div> : <div data-chat-scroll-root="">Messages</div>}
      <div data-conversation-composer=""><textarea aria-label="Input" /></div>
    </PageStage>;
    const { rerender, container } = render(page(from, true));
    await act(async () => plays[0].resolve());
    rerender(page(to, false));
    const input = screen.getByRole("textbox");
    const sheet = input.closest<HTMLElement>(".leornian-page-sheet")!;
    expect(sheet.style.getPropertyValue("--composer-start-y")).toBe("-400px");
    expect(screen.getByText("Leornian").closest("[data-welcome-exit]")).toBe(animate.mock.instances[2]);
    expect(animate.mock.instances[1]).toBe(screen.getByText("Messages"));
    expect(animate.mock.instances[3]).toBe(screen.getByRole("navigation"));
    expect(animate.mock.instances.slice(1).some(node => (node as unknown as Element).contains(input))).toBe(false);
    await act(async () => plays[1].resolve());
    expect(container.querySelector("[data-conversation-entry], [data-welcome-exit]")).toBeNull();
    expect(screen.getByRole("textbox")).toBe(input);
  });

it("slides out only the welcome when the first message appears without navigation", async () => {
  const { plays, animate } = watchSlides();
  const page = (fresh: boolean) => <PageStage pageKey="/chat">
    {fresh ? <ChatWelcome /> : <div data-chat-scroll-root="">Messages</div>}
    <textarea />
  </PageStage>;
  const { rerender } = render(page(true));
  await act(async () => plays[0].resolve());
  const mark = screen.getByText("Leornian");
  const input = screen.getByRole("textbox");
  rerender(page(false));
  expect(animate.mock.instances[1]).toBe(mark.closest(".leornian-welcome-layer"));
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateX(0)" }, { transform: "translateX(-100%)" }], expect.anything());
  await act(async () => plays[1].resolve());
  expect(mark).not.toBeInTheDocument();
  expect(screen.getByRole("textbox")).toBe(input);
});

it("releases the welcome into the leaving study pane even without a pathname change", async () => {
  const { plays, animate } = watchSlides();
  const page = (fresh: boolean) => <PageStage pageKey="/programming/study">
    <SlidingPane paneKey={fresh ? "welcome" : "messages"} order={fresh ? 0 : 1}>
      {fresh ? <ChatWelcome /> : "History"}
    </SlidingPane>
  </PageStage>;
  const { rerender } = render(page(true));
  await act(async () => plays[0].resolve());
  const mark = screen.getByText("Leornian");
  rerender(page(false));
  expect(mark.closest('[data-pane-current="false"]')).toBe(animate.mock.instances[2]);
  expect(mark.closest(".leornian-welcome-layer")).toBeNull();
  await act(async () => plays[1].resolve());
  expect(mark).not.toBeInTheDocument();
});

it("slides only the reading list across its full width and reverses a quick return", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 640, 400));
  const { animate, plays } = watchSlides();
  const route = (name: string) => <PageStage pageKey={name} pageBar={<nav>Tabs</nav>}><div data-reading-enter="view">{name}</div></PageStage>;
  const { container, rerender } = render(route("/learning/reading"));
  const bar = screen.getByRole("navigation");
  await act(async () => plays[0].resolve());
  rerender(route("/learning/reading/topics"));
  expect(screen.getByRole("navigation")).toBe(bar);
  expect(animate.mock.instances[1]).toBe(screen.getByText("/learning/reading/topics"));
  expect(animate).toHaveBeenNthCalledWith(2, [{ transform: "translateX(640px)" }, { transform: "translateX(0px)" }], expect.anything());
  expect(animate).toHaveBeenNthCalledWith(3, [{ transform: "translateX(0px)" }, { transform: "translateX(-640px)" }], expect.anything());
  rerender(route("/learning/reading"));
  expect(plays[1].cancel).toHaveBeenCalledOnce();
  expect(plays[2].cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenNthCalledWith(4, [{ transform: "translateX(-256px)" }, { transform: "translateX(0px)" }], expect.anything());
  await act(async () => plays[3].resolve());
  expect(container.querySelector(".leornian-page-still")).toBeEmptyDOMElement();
});

it("keeps the old view inert during short waits and completes a single curtain for slow navigation", async () => {
  vi.useFakeTimers();
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const route = (name: string, pending: boolean) =>
    <PageStage pageKey={name}>{pending ? <PagePending /> : <button>{name}</button>}</PageStage>;
  const { container, rerender } = render(route("/first", false));
  await act(async () => plays[0].resolve());
  rerender(route("/slow", true));
  act(() => vi.advanceTimersByTime(199));
  expect(screen.getByText("/first").closest("[inert]")).not.toBeNull();
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  act(() => vi.advanceTimersByTime(1));
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(100%)" }, { transform: "translateY(0)" }], expect.anything());
  rerender(route("/last", false));
  expect(animate).toHaveBeenCalledTimes(2);
  await act(async () => plays[1].resolve());
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }], expect.anything());
  await act(async () => plays[2].resolve());
  expect(screen.getByRole("button")).toHaveTextContent("/last");
  expect(container.querySelector(".leornian-page-still")).toBeEmptyDOMElement();
});

it("resumes an interrupted descent after a short async handoff without replaying the pending page", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(640);
  const { animate, plays } = watchSlides();
  const route = (name: string, pending = false) =>
    <PageStage pageKey={name}>{pending ? <PagePending /> : <button>{name}</button>}</PageStage>;
  const { container, rerender } = render(route("/one"));
  await act(async () => plays[0].resolve());
  rerender(route("/two"));
  rerender(route("/three", true));
  rerender(route("/four", true));
  expect(plays[1].cancel).toHaveBeenCalledOnce();
  expect(container.querySelector(".leornian-page-back")).toHaveAttribute("hidden");
  rerender(route("/four"));
  expect(animate).toHaveBeenCalledTimes(3);
  expect(animate).toHaveBeenLastCalledWith([{ transform: "translateY(-60%)" }, { transform: "translateY(0%)" }],
    expect.objectContaining({ delay: 55 }));
  await act(async () => { plays[1].resolve(); plays[2].resolve(); });
  expect(screen.getByRole("button")).toHaveTextContent("/four");
  expect(container.querySelector(".leornian-page-still")).toBeEmptyDOMElement();
});
