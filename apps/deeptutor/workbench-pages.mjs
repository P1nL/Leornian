const utilityPages = [
  "notebooks", "notebooks/[notebookId]", "knowledge-bases", "knowledge-bases/[kbName]",
  "agents", "personalization", "profile", "avatar-preview", "session-handoff", "settings/progress",
  "memory", "memory/graph", "memory/l1", "memory/l2", "memory/l2/[surface]", "memory/l3",
  "memory/l3/[slot]", "memory/resolve", "space", "space/chat-history", "space/cli-apps",
  "space/journal", "space/mcp", "space/personas", "space/questions", "space/skills",
];

export const workbenchEntries = new Map([
  ...utilityPages.map(page => `${page}/page.tsx`),
  "agents/layout.tsx", "memory/layout.tsx", "space/layout.tsx",
].map(path => [`app/(utility)/${path}`, `app/(workspace)/${path}`]));

export const sharedShellPatches = {
  "tests/practice-entrypoints.spec.tsx": [
    ["@/app/(utility)/space/questions/page", "@/app/(workspace)/space/questions/page"],
  ],
  "app/(workspace)/layout.tsx": [
    ["import { PagePending }", "import { RoutePending }"],
    ["<PagePending />", "<RoutePending />"],
  ],
};

const localPending = ['import { usePageOpening } from "@/leornian/PageStage";',
  'import { usePageOpening, WorkbenchPending } from "@/leornian/PageStage";'];
const slidingPane = [/^(['"]use client['"];?)/, '$1\nimport { SlidingPane } from "@/leornian/SlidingPane";'];

export const workbenchPagePatches = {
  "app/(utility)/notebooks/page.tsx": [
    ['from "./NotebooksRoute"', 'from "@/app/(utility)/notebooks/NotebooksRoute"'],
  ],
  "components/access/CapabilityGate.tsx": [
    ["if (!modules) return <PagePending />;", "if (!modules) return <PagePending blocking />;"],
  ],
  "features/calendar/components/CalendarPage.tsx": [
    slidingPane,
    ['import { usePageOpening } from "@/leornian/PageStage";', 'import { WorkbenchPending } from "@/leornian/PageStage";'],
    ["  usePageOpening((!calendars || !occurrences.occurrences) && !calendarError && !occurrences.error, workspaceId);",
      `  const opening = (!calendars || !occurrences.occurrences) && !calendarError && !occurrences.error
  const views = ['day', 'week', 'month', 'agenda'] as const`],
    ["{(['day', 'week', 'month', 'agenda'] as const).map(v => (", "{views.map(v => ("],
    [`        <main ref={calendarSurface} className="dt-cal-main">
          {query.trim() ? (`, `        <main ref={calendarSurface} className="dt-cal-main" aria-busy={opening}>
          <SlidingPane paneKey={query.trim() ? 'search' : view} order={views.indexOf(view)}>
          {query.trim() ? (`],
    ["          ) : view === 'month' ? (", "          ) : opening ? <WorkbenchPending /> : view === 'month' ? ("],
    ["        </main>", "          </SlidingPane>\n        </main>"],
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    ['import { PagePending } from "@/leornian/PageStage";', 'import { WorkbenchPending } from "@/leornian/PageStage";'],
    [`        {!board && !error && !loadError && (
          <PagePending label={t('kanban.loading')} />
        )}
`, ""],
    ['        <div aria-busy={busy || !board} className={pageGridClass(\'board\')}>',
      `        {!board && !error && !loadError && <WorkbenchPending label={t('kanban.loading')} />}
        <div hidden={!board} aria-busy={busy || !board} className={pageGridClass('board')}>`],
  ],
  "components/notebook/NotebookConsole.tsx": [
    localPending,
    ["  if (library.loading) {", "  if (library.loading && initialNotebookId) {"],
    [`      <nav aria-label={t("Notebooks")}>`, `      {library.loading ? <WorkbenchPending /> : <nav aria-label={t("Notebooks")}>`],
    ["      </nav>\n      {creating && (", "      </nav>}\n      {creating && ("],
  ],
  "components/knowledge/KnowledgePage.tsx": [
    ["      {loading ? (", '      {loading && view !== "home" ? ('],
    [/<KnowledgeHome\n/g, "<KnowledgeHome\n              loading={loading}\n", 2],
  ],
  "components/knowledge/KnowledgeHome.tsx": [
    slidingPane,
    ["import { FeaturePage,", 'import { WorkbenchPending } from "@/leornian/PageStage";\nimport { FeaturePage,'],
    ["interface KnowledgeHomeProps {", "interface KnowledgeHomeProps {\n  loading?: boolean;"],
    ["  activeSection,\n", "  activeSection,\n  loading = false,\n"],
    ["                    {item.count}", '                    {loading ? "–" : item.count}'],
    ['        {activeSection === "knowledge-bases" ? (', `        <div className="leornian-knowledge-tabs">
        <SlidingPane paneKey={activeSection} order={activeSection === "knowledge-bases" ? 0 : 1}>
        {loading ? <WorkbenchPending /> : activeSection === "knowledge-bases" ? (`],
    ["    </FeaturePage>", "        </SlidingPane>\n        </div>\n    </FeaturePage>"],
  ],
};

const revealImport = ['WorkbenchPending } from "@/leornian/PageStage";', 'WorkbenchPending, useWorkbenchReveal } from "@/leornian/PageStage";'];
const readingResults = [
  ['  LearningSkeleton,\n', ''],
  [/^(['"]use client['"];?)/, '$1\nimport { WorkbenchPending, useWorkbenchReveal } from "@/leornian/PageStage";'],
  ['  const [loading, setLoading] = useState(true);', '$&\n  const results = useWorkbenchReveal<HTMLUListElement>(loading);'],
  ['<LearningSkeleton />', '<WorkbenchPending />'],
  ['        <ul className=', '        <ul ref={results} className='],
];

export const workbenchContentPatches = {
  "app/(utility)/notebooks/[notebookId]/page.tsx": [
    ['from "../NotebooksRoute"', 'from "@/app/(utility)/notebooks/NotebooksRoute"'],
  ],
  "components/sidebar/page-sections.ts": [
    [/\/\*\*\n \* Views whose working toolbar[\s\S]*?const OWN_HEADER = \[\n  \/\^\\\/co-writer[^\n]+\n/, 'const OWN_HEADER = [\n'],
  ],
  "tests/page-sections.spec.ts": [
    ["    expect(locatePage('/co-writer/doc', sections())).toBeNull()", ""],
    ["  it('places workspace detail views under their index page', () => {", `$&
    expect(locatePage('/co-writer/doc', sections())).toMatchObject({ page: { href: '/co-writer' }, exact: false })`],
  ],
  "features/notes/components/NoteTopBar.tsx": [
    ["import { useShelfFeature }", `import { PageBarSlot, usePageBarOffers } from '@/components/layout/PageChrome'
import { useShelfFeature }`],
    ["  const feature = useShelfFeature('/co-writer')", "$&\n  const offered = usePageBarOffers('instance') && !embedded"],
    ['  return (\n    <header className="dt-note-topbar">', '  const toolbar = (\n    <header className="dt-note-topbar">'],
    ["{!embedded && feature && (", "{!embedded && !offered && feature && ("],
    ["    </header>\n  )", `    </header>
  )
  return offered ? <PageBarSlot name="instance">{toolbar}</PageBarSlot> : toolbar`],
  ],
  "features/notes/components/NoteWorkspace.tsx": [
    ["  usePageOpening(!embedded && !page && !error && (auth.loading || Boolean(owner)), docId);",
      `  const [editorReady, setEditorReady] = useState(false)
  usePageOpening(!embedded && !editorReady && !error && (auth.loading || Boolean(owner)), docId)`],
    ["                    editor.current = handle", "$&\n                    setEditorReady(true)"],
  ],
  "app/(workspace)/co-writer/page.tsx": [
    ['import { usePageOpening }', 'import { usePageOpening, WorkbenchPending, useWorkbenchReveal }'],
    ['  usePageOpening(loading);', '$&\n  const results = useWorkbenchReveal(loading);'],
    [/      \{loading \? \(\n        <div className="dt-notes-skeleton"[\s\S]*?      \) : (pages.length === 0 \? \([\s\S]*?      \) : \(\n        <>\n)(          <div className="dt-notes-toolbar">[\s\S]*?          <\/div>\n)/,
      `      {(loading || pages.length > 0) && (
$2      )}
      {loading ? <WorkbenchPending label={t("Loading pages…")} /> : (
        <div ref={results}>
        {$1`],
    ['{t("{{count}} pages",', '{!loading && t("{{count}} pages",'],
    ["        </>\n      )}\n    </FeaturePage>", "        </>\n        )}\n        </div>\n      )}\n    </FeaturePage>"],
  ],
  "components/reading/library/MaterialLibrary.tsx": readingResults,
  "components/reading/library/ReadingLibrary.tsx": readingResults,
  "features/calendar/components/CalendarPage.tsx": [
    revealImport,
    [/  const calendarSurface = useCalendarMotion[^\n]+/, "$&\n  useWorkbenchReveal(opening, calendarSurface)"],
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    revealImport,
    ["  const { board, error: loadError } = useTaskBoard()", "$&\n  const grid = useWorkbenchReveal(!board)"],
    ["<div hidden={!board}", "<div ref={grid} hidden={!board}"],
  ],
  "components/notebook/NotebookConsole.tsx": [
    revealImport,
    ["  const { notebooks } = library;", "$&\n  const results = useWorkbenchReveal<HTMLElement>(library.loading);"],
    ['<nav aria-label={t("Notebooks")}>', '<nav ref={results} aria-label={t("Notebooks")}>'],
  ],
  "components/knowledge/KnowledgeHome.tsx": [
    revealImport,
    ["}: KnowledgeHomeProps) {", "$&\n  const results = useWorkbenchReveal(loading);"],
    ['<div className="leornian-knowledge-tabs">', '<div ref={results} className="leornian-knowledge-tabs">'],
  ],
};
