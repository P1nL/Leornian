const useStage = (names) => [/^(?:["']use client["'];?[^\S\n]*\n+)?/,
  prefix => `${prefix}import { ${names} } from "@/leornian/PageStage";\n`];
const suspenseSpinner = [/<Suspense\s+fallback=\{\s*<div className="[^"]*">\s*<Loader2 [^>]*\/>(?: <BookLoadingText \/>)?\s*<\/div>\s*\}\s*>/, "<Suspense fallback={<PagePending />}>"];
const nakedSuspense = [useStage("PagePending"), ["<Suspense fallback={null}>", "<Suspense fallback={<PagePending />}>"]];
const resourceSuspense = [useStage("PagePending"), ['import { Loader2 } from "lucide-react";\n', ""], suspenseSpinner];
const checkedPage = (anchor, check) => [useStage("usePageOpening"), [anchor, `${anchor}\n  usePageOpening(${check});`]];
const noChildrenFallback = ['<Suspense>', '<Suspense fallback={<PagePending />}>'];

export const pageLoadingPatches = {
  "components/layout/AppShell.tsx": [
    useStage("PageStage"),
    ["  Suspense,\n", ""],
    [/<Suspense fallback=\{<div aria-busy="true" className="h-full bg-\[var\(--background\)\]" \/>\}>\s*\{children\}\s*<\/Suspense>/,
      "<PageStage pageKey={pathname}>{children}</PageStage>"],
  ],
  "app/(workspace)/layout.tsx": [useStage("PagePending"), noChildrenFallback],
  "app/(utility)/layout.tsx": [useStage("PagePending"), noChildrenFallback],
  "app/(settings)/layout.tsx": [
    useStage("PageStage"), ["<CapabilityGate>{children}</CapabilityGate>", "<PageStage standalone><CapabilityGate>{children}</CapabilityGate></PageStage>"],
  ],
  "app/(auth)/layout.tsx": [
    useStage("PageStage"), ['<div className="min-h-screen flex', '<PageStage standalone><div className="min-h-screen flex'], ["</div>", "</div></PageStage>"],
  ],
  "app/(admin)/layout.tsx": [
    useStage("PageStage"), ['<div className="min-h-screen bg-[var(--background)]">{children}</div>', "<PageStage standalone>{children}</PageStage>"],
  ],
  "app/(admin)/admin/users/page.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "i18n/I18nProvider.tsx": [
    useStage("StartupOwl"),
    [/<div\s+aria-busy="true"\s+aria-hidden="true"\s+className="min-h-dvh bg-\[var\(--background\)\]"\s*\/>/,
      '<StartupOwl label={nextLang === "zh" ? "正在加载…" : "Loading…"} />'],
  ],
  "components/access/CapabilityGate.tsx": [
    useStage("PagePending"), ['<div aria-busy="true">{t("Loading...")}</div>', "<PagePending />"],
  ],
  "components/chat/home/SessionLoadingView.tsx": [
    useStage("PagePending"),
    ["Loader2, RotateCw", "RotateCw"],
    [/  return \(\n    <div className="animate-fade-in relative[\s\S]*?(?=      \{\/\* Primary message)/, `  const cancel = onCancel && (
    <button type="button" aria-label={t("Cancel")} onClick={onCancel}
      className="absolute end-3 top-3 inline-flex h-8 w-8 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted">
      <X className="h-4 w-4" />
    </button>
  );
  if (!failed) return <PagePending label={t("Loading conversation")}>
    {cancel}
    {showHint && <p className="mt-2 text-xs">{t("Still loading…")}</p>}
  </PagePending>;

  return (
    <div className="relative flex h-full flex-col items-center justify-center gap-4 px-6">
      {cancel}
      <div className="flex items-center gap-3">
        <LeornianLogo alt="" width={32} height={32} />
        <TriangleAlert className="h-5 w-5 text-[var(--destructive)]" />
      </div>
`],
    ['{failed ? t("Failed to load session") : t("Loading conversation")}', '{t("Failed to load session")}'],
    ["{failed && onRetry ? (", "{onRetry ? ("],
    [/\n      \{\/\* Slow-load hint \*\/\}[\s\S]*?\) : null\}\n/, "\n"],
  ],
  "features/chat/components/ChatWorkspace.tsx": [
    ["{sessionLoading || sessionLoadFailed ? (", "{sessionLoading || sessionLoadFailed || (sessionIdParam && sessionIdParam !== state.sessionId) ? ("],
  ],
  "components/reading/workspace/ReadingWorkspace.tsx": [
    useStage("PagePending"),
    [/  if \(loading\) \{\n    return \([\s\S]*?\n  \}\n/, '  if (loading) return <PagePending label={t("Opening collection…")} />;\n'],
  ],
  "components/reading/workspace/useReadingWorkspace.ts": checkedPage(
    '  const [error, setError] = useState("");',
    "Boolean(sessionIdParam && sessionIdParam !== state.sessionId && !error), `${workspaceId}:${sessionIdParam ?? ''}`"),
  "features/tasks/components/KanbanBoard.tsx": [
    useStage("PagePending"),
    [/<p role="status" data-workbench-arrive="" className="mb-5 text-sm text-muted-foreground">\s*\{t\('kanban.loading'\)\}\s*<\/p>/, "<PagePending label={t('kanban.loading')} />"],
  ],
  "features/calendar/components/CalendarPage.tsx": checkedPage("  const occurrences = useOccurrences(range)",
    "(!calendars || !occurrences.occurrences) && !calendarError && !occurrences.error, workspaceId"),
  "app/(utility)/notebooks/NotebooksRoute.tsx": resourceSuspense,
  "components/notebook/NotebookConsole.tsx": [
    ...checkedPage("  const library = useNotebookLibrary(initialNotebookId);",
      "library.loading || Boolean(initialNotebookId && library.selected?.id !== initialNotebookId && !library.detailError && !library.error), initialNotebookId ?? ''"),
  ],
  "app/(utility)/knowledge-bases/page.tsx": resourceSuspense,
  "app/(utility)/knowledge-bases/[kbName]/page.tsx": resourceSuspense,
  "components/knowledge/KnowledgePage.tsx": [
    useStage("usePageOpening"), ["  const [createOpen, setCreateOpen]", "  usePageOpening(loading && !error);\n  const [createOpen, setCreateOpen]"],
  ],
  "app/(workspace)/learning/reading/page.tsx": nakedSuspense,
  "app/(utility)/memory/l3/[slot]/page.tsx": nakedSuspense,
  "app/(utility)/memory/l2/[surface]/page.tsx": nakedSuspense,
  "components/reading/library/ReadingLibrary.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "components/reading/library/ReadingFolder.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "components/reading/library/MaterialLibrary.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "components/learning/LearningDashboard.tsx": checkedPage("  const { sources, failed, loading, retry } = useLearningIndex()", "loading"),
  "components/learning/NewLearningPage.tsx": checkedPage("  const loading = auth.loading || preferences.loading || (!inventory.modules && !inventory.error)", "loading"),
  "features/ui-layout/classic/ClassicLearningDashboard.tsx": checkedPage("  const [loading, setLoading] = useState(true)", "loading"),
  "app/(workspace)/learning/mastery/page.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "app/(workspace)/learning/mastery/[pathId]/page.tsx": [
    useStage("PagePending"),
    [/  if \(loading && !topic\) \{\n    return \([\s\S]*?\n  \}\n/, "  if (loading && !topic) return <PagePending />;\n"],
  ],
  "components/space/learning/MasteryStudy.tsx": [
    useStage("PagePending"),
    [/  if \(!topic && !topicError\) \{\n    return \([\s\S]*?\n  \}\n/, "  if (!topic && !topicError) return <PagePending />;\n"],
    [/<div className="flex min-h-\[45vh\] flex-col items-center justify-center text-sm text-\[var\(--muted-foreground\)\]">\s*<Loader2 [^>]*\/>\s*\{t\("Reopening this session…"\)\}\s*<\/div>/,
      '<PagePending label={t("Reopening this session…")} />'],
  ],
  "app/(workspace)/learning/books/BooksRoute.tsx": [
    useStage("PagePending, usePageOpening"), suspenseSpinner,
    ["  const openBook = detail?.book || pendingBook || null",
      "  usePageOpening(displayView === 'opening' || (displayView === 'list' && loadingBooks && !booksError), requestedBookId ?? '');\n  const openBook = detail?.book || pendingBook || null"],
  ],
  "app/(utility)/profile/page.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "app/(workspace)/co-writer/page.tsx": checkedPage("  const [loading, setLoading] = useState(true);", "loading"),
  "features/notes/components/NoteWorkspace.tsx": checkedPage("  const [error, setError] = useState('')",
    "!embedded && !page && !error && (auth.loading || Boolean(owner)), docId"),
};

export const owlOnlyLoadingPatches = {
  "components/chat/home/SessionLoadingView.tsx": [
    [/  if \(!failed\) return <PagePending label=\{t\("Loading conversation"\)\}>[\s\S]*?<\/PagePending>;/,
      '  if (!failed) return <PagePending onCancel={onCancel} label={showHint ? t("Still loading…") : t("Loading conversation")} />;'],
  ],
};
