import { fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import NoteInsertMenu, { type NoteMenuItem } from "@/features/notes/components/NoteInsertMenu";
import NoteLearningContent from "@/features/notes/components/NoteLearningContent";
import { GENERATABLE_LEARNING_KINDS, learningKind } from "@/features/notes/model/learning-kinds";
import { NoteGenerationStatus, noteGenerationIssue, useNoteGenerationStatus } from "@/leornian/note-generation";
import { apiFetch } from "@/lib/api";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/lib/api", () => ({ apiUrl: (path: string) => path, apiFetch: vi.fn() }));
vi.mock("@blocknote/react", () => ({ useExtension: () => ({ closeMenu: vi.fn() }) }));
vi.mock("@/features/notes/components/NoteBlockPreview", () => ({ default: () => null }));

it("only offers the supported note generation kinds and preserves old labels", () => {
  expect(GENERATABLE_LEARNING_KINDS.map(({ kind }) => kind)).toEqual([
    "mermaid", "timeline", "concept_map", "flashcards", "image", "geogebra",
  ]);
  expect(learningKind("quiz").label).toBe("Quiz me");
  expect(learningKind("audio").label).toBe("Podcast");
});

it("checks the chosen language model rather than reusing the previous model's result", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json({ chat: true, imagegen: "ready" }));
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json({ chat: false, imagegen: "ready" }));
  const { result, rerender } = renderHook(
    ({ selection }) => useNoteGenerationStatus(selection, true),
    { initialProps: { selection: { profile_id: "chat", model_id: "available" } } },
  );

  expect(result.current).toBe("loading");
  await waitFor(() => expect(noteGenerationIssue("geogebra", result.current)).toBeNull());
  rerender({ selection: { profile_id: "chat", model_id: "missing" } });
  expect(result.current).toBe("loading");
  await waitFor(() => expect(noteGenerationIssue("image", result.current)).toBe(
    "Choose a language model to generate content.",
  ));
  expect(apiFetch).toHaveBeenLastCalledWith(
    "/api/documents/generation-availability?profile_id=chat&model_id=missing",
    expect.objectContaining({ cache: "no-store" }),
  );
});

it("keeps image generation disabled in the insert menu until its model is ready", async () => {
  const scrollIntoView = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
  try {
    const items: NoteMenuItem[] = [
      { title: "Image", preview: "image", onItemClick: vi.fn() },
      { title: "Generate image", preview: "generated_image", generationKind: "image", onItemClick: vi.fn() },
    ];
    const onItemClick = vi.fn();
    const renderMenu = (imagegen: "model_missing" | "ready") => (
      <NoteGenerationStatus.Provider value={{ chat: true, imagegen }}>
        <NoteInsertMenu items={items} selectedIndex={1} loadingState="loaded" onItemClick={onItemClick} />
      </NoteGenerationStatus.Provider>
    );
    const { rerender } = render(renderMenu("model_missing"));
    const generated = screen.getByRole("option", { name: "Generate image" });
    expect(generated).toHaveAttribute("aria-disabled", "true");
    expect(fireEvent.keyDown(document.body, { key: "Enter" })).toBe(false);
    fireEvent.click(generated);
    expect(onItemClick).not.toHaveBeenCalled();

    const visibleTooltip = () => document.querySelector('[role="tooltip"].fixed');
    expect(visibleTooltip()).toBeNull();
    fireEvent.pointerEnter(generated.parentElement!, { pointerType: "mouse" });
    await waitFor(() => expect(visibleTooltip()).toHaveTextContent(
      "Select an image model in Media Generation settings.",
    ));
    fireEvent.pointerLeave(generated.parentElement!, { pointerType: "mouse" });
    expect(visibleTooltip()).toBeNull();

    fireEvent.click(screen.getByRole("option", { name: "Image" }));
    expect(onItemClick).toHaveBeenLastCalledWith(items[0]);
    rerender(renderMenu("ready"));
    const enabled = screen.getByRole("option", { name: "Generate image" });
    expect(enabled).not.toHaveAttribute("aria-disabled");
    fireEvent.click(enabled);
    expect(onItemClick).toHaveBeenLastCalledWith(items[1]);
  } finally {
    if (scrollIntoView) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", scrollIntoView);
    else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  }
});

it("blocks note block generation by click or shortcut until its model is configured", () => {
  class Observer {
    observe() {}
    disconnect() {}
  }
  vi.stubGlobal("IntersectionObserver", Observer);
  try {
    const onGenerate = vi.fn();
    const renderBlock = (imagegen: "model_missing" | "ready") => (
      <NoteGenerationStatus.Provider value={{ chat: true, imagegen }}>
        <NoteLearningContent id="example" kind="image" prompt="A triangle" markdown="" sourceUrl="" data="{}" onChange={vi.fn()} />
      </NoteGenerationStatus.Provider>
    );
    const { container, rerender, unmount } = render(renderBlock("model_missing"));
    container.addEventListener("note-generate", onGenerate);

    const button = screen.getByRole("button", { name: "Generate" });
    expect(button).toBeDisabled();
    expect(screen.getByText("Select an image model in Media Generation settings.")).toBeVisible();
    fireEvent.click(button);
    fireEvent.keyDown(screen.getByRole("textbox"), { key: "Enter", ctrlKey: true });
    expect(onGenerate).not.toHaveBeenCalled();

    rerender(renderBlock("ready"));
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(onGenerate).toHaveBeenCalledOnce();
    unmount();
  } finally {
    vi.unstubAllGlobals();
  }
});
