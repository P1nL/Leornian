export const readingSelectionPatches = {
  "components/reading/ReaderPane.tsx": [
    ['import { passagePrompts }', 'import { findSelectionMark } from "@/leornian/reading-selection-marks";\nimport { passagePrompts }'],
    ["  const [selection, setSelection] = useState<SelectionPayload | null>(null);", `  const [selection, setSelection] = useState<SelectionPayload | null>(null);
  const [createdMarks, setCreatedMarks] = useState<Partial<Record<"highlight" | "underline", string>>>({});`],
    ["    setSelection(payload);", "    setCreatedMarks({});\n    setSelection(payload);"],
    ["  const clearSelection = useCallback(() => {\n    setSelection(null);", "  const clearSelection = useCallback(() => {\n    setCreatedMarks({});\n    setSelection(null);"],
    ["  // -- viewport reporting", `  useEffect(() => {
    clearSelection();
  }, [clearSelection, material?.material_id, material?.revision, currentLocator]);

  // -- viewport reporting`],
    ['  const commitSelection = useCallback(', `  const revision = material?.revision ?? 1;
  const selectedHighlight = selection && findSelectionMark(
    annotations, selection, revision, "highlight", createdMarks.highlight,
  );
  const selectedUnderline = selection && findSelectionMark(
    annotations, selection, revision, "underline", createdMarks.underline,
  );

  const commitSelection = useCallback(`],
    [`      const temporaryId = \`pending-\${Date.now()}-\${Math.round(Math.random() * 1e6)}\`;`, `      const toggle = kind === "highlight" || kind === "underline";
      const existing = kind === "highlight" ? selectedHighlight : kind === "underline" ? selectedUnderline : null;
      if (existing) {
        void removeMark(existing);
        return;
      }
      const annotationId = crypto.randomUUID();
      if (toggle) setCreatedMarks((current) => ({ ...current, [kind]: annotationId }));`],
    ["        {\n          locator: selection.locator,\n          kind:", "        {\n          annotation_id: annotationId,\n          locator: selection.locator,\n          kind:"],
    ["          annotation_id: temporaryId,", "          annotation_id: annotationId,"],
    [`      clearSelection();
      window.getSelection()?.removeAllRanges();
    },
    [selection, material, saveMark, clearSelection],`, `      if (!toggle) {
        clearSelection();
        window.getSelection()?.removeAllRanges();
      }
    },
    [selection, material, saveMark, removeMark, clearSelection, selectedHighlight, selectedUnderline],`],
    ["    const prompts = passagePrompts(selectionText, i18n.language, t).map(", `    const prompts = passagePrompts(selectionText, i18n.language, t)
      .filter((prompt) => prompt.key !== "guide")
      .map(`],
    ['          onHighlight={(color) => commitSelection("highlight", color)}', `          highlighted={Boolean(selectedHighlight)}
          underlined={Boolean(selectedUnderline)}
          onHighlight={(color) => commitSelection("highlight", color)}`],
  ],
  "components/reading/AnnotationPopover.tsx": [
    ["  onHighlight: (color: AnnotationColor) => void", "  highlighted?: boolean\n  underlined?: boolean\n  onHighlight: (color: AnnotationColor) => void"],
    ["  onHighlight,\n  onUnderline,", "  highlighted = false,\n  underlined = false,\n  onHighlight,\n  onUnderline,"],
    ["        <IconButton icon={Highlighter} label={t('Highlight')} onClick={() => onHighlight(color)} />", "        <IconButton icon={Highlighter} label={t(highlighted ? 'Remove highlight' : 'Highlight')} active={highlighted} onClick={() => onHighlight(color)} />"],
    ["        <IconButton icon={Underline} label={t('Underline')} onClick={() => onUnderline(color)} />", "        <IconButton icon={Underline} label={t(underlined ? 'Remove underline' : 'Underline')} active={underlined} onClick={() => onUnderline(color)} />"],
    ["          sourceId={noteSource.id}", "          sourceId={noteSource.id}\n          showTarget"],
    ["        aria-label={label}\n        onClick={onClick}", "        aria-label={label}\n        aria-pressed={active}\n        onClick={onClick}"],
  ],
  "features/notes/components/AddToNote.tsx": [
    ["import { useState } from 'react'", "import { useEffect, useState } from 'react'"],
    ["  favorite,\n  className", "  favorite,\n  showTarget = false,\n  className"],
    ["  favorite?: FavoriteSnapshot", "  favorite?: FavoriteSnapshot\n  showTarget?: boolean"],
    ["  const save = async () => {", `  useEffect(() => {
    if (!showTarget) return
    let active = true
    void listNotes()
      .then(result => {
        if (active) setPages(result.documents)
      })
      .catch(caught => {
        if (active) setError(String(caught))
      })
    return () => { active = false }
  }, [showTarget])
  const save = async () => {`],
    ["      {pages === null ? (", "      {!showTarget && pages === null ? ("],
    ['          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 hover:bg-[var(--secondary)]"', '          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 transition-colors hover:bg-[var(--secondary)]"'],
    ['            className="max-w-64 rounded bg-[var(--secondary)] p-2"', '            className="min-w-0 max-w-40 truncate rounded-md bg-[var(--secondary)] px-2 py-1.5 transition-colors hover:bg-[var(--muted)]"'],
    ["            {pages.map(p => (", "            {pages?.map(p => ("],
    ['            className="rounded px-2 py-1.5 hover:bg-[var(--secondary)]"', '            className="rounded-md px-2 py-1.5 transition-colors hover:bg-[var(--secondary)] disabled:opacity-50"'],
  ],
  "tests/reading-toolbar-selection.spec.tsx": [
    ["  progress: null as null | ((percentage: number | null) => void),", `  progress: null as null | ((percentage: number | null) => void),
  removeMark: vi.fn(),`],
    ['vi.mock("@/context/ReadingContext", () => ({', `vi.mock("@/lib/notes-api", async (original) => ({
  ...(await original<typeof import("@/lib/notes-api")>()),
  listNotes: vi.fn(async () => ({ documents: [{ id: "note-1", title: "My note" }] })),
}));

const geometry = [[0.1, 0.2, 0.3, 0.24]];
const visibleMark = {
  annotation_id: "my-underline", locator: 4, kind: "underline", author: "user",
  material_revision: 1, color: "green", rects: geometry, note: "", quote: "the slope of the line",
};

vi.mock("@/context/ReadingContext", () => ({`],
    ["    annotations: [],", `    annotations: [
      { ...visibleMark, annotation_id: "note", note: "Keep this note" },
      { ...visibleMark, annotation_id: "previous-revision", material_revision: 2 },
      { ...visibleMark, annotation_id: "other-location", rects: [[0.1, 0.5, 0.3, 0.54]] },
      visibleMark,
    ],`],
    ["    removeMark: vi.fn(),", "    removeMark: view.removeMark,"],
    ['  it("keeps secondary reading tools behind the more menu",', `  it("can remove the exact text mark, and shows notebook targets without a separate click", async () => {
    const user = userEvent.setup();
    render(<ReaderPane onClose={() => undefined} />);
    await waitFor(() => expect(view.select).not.toBeNull());
    act(() => view.select?.({
      locator: 4, quote: visibleMark.quote, rects: geometry, anchor: { x: 100, y: 200 },
    }));
    expect(await screen.findByRole("combobox", { name: "Target page" })).toBeVisible();
    expect(await screen.findByRole("option", { name: "My note" })).toBeInTheDocument();
    const remove = screen.getByRole("button", { name: "Remove underline" });
    expect(remove).toHaveAttribute("aria-pressed", "true");
    await user.click(remove);
    expect(view.removeMark).toHaveBeenCalledWith(visibleMark);
    expect(screen.getByRole("dialog", { name: "Annotate selection" })).toBeVisible();
  });

  it("keeps secondary reading tools behind the more menu",`],
  ],
  "locales/zh/app.json": [
    ['  "Underline": "下划线",', '  "Underline": "下划线",\n  "Remove underline": "取消下划线",\n  "Remove highlight": "取消高光",'],
  ],
  "locales/en/app.json": [
    ['  "Underline": "Underline",', '  "Underline": "Underline",\n  "Remove underline": "Remove underline",\n  "Remove highlight": "Remove highlight",'],
  ],
};
