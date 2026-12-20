const progress = [/^(?:["']use client["'];?\n)?/, '$&import { LoadProgress } from "@/leornian/LoadProgress";\n'];
const sliding = [/^(?:["']use client["'];?\n)?/, '$&import { SlidingPane } from "@/leornian/SlidingPane";\n'];
const loadingText = [/<(?:div|span|p) className="[^"\n]+">\s*(?:<Loader2 [^>]+\/>\s*)?\{(t\(["'](?:Loading(?: image| model catalog| settings| MinerU settings| web fetch settings)?|Opening document)(?:…|\.\.\.)["']\))\}\s*<\/(?:div|span|p)>/,
  '<LoadProgress label={$1} />'];
const catalogRoute = `  const navigateKb = useCallback((name: string | null) => {
    const params = new URLSearchParams(searchParams.toString());
    for (const key of ["kb", "engine", "section"]) params.delete(key);
    const query = params.toString();
    router.replace(knowledgeBaseRoute(name) + (query ? "?" + query : ""), { scroll: false });
  }, [router, searchParams]);`;

const dashboard = [
  ['import { usePageOpening }', 'import { usePageOpening, useWorkbenchReveal }'],
  ["  usePageOpening(loading);", "$&\n  const results = useWorkbenchReveal(loading)"],
  ['        <>\n          {(todos.reviews', '        <div ref={results}>\n          {(todos.reviews'],
  ['        </>\n      )}', '        </div>\n      )}'],
];

const agentSection = [
  ['"use client";', '$&\nimport { WorkbenchPending, useWorkbenchReveal } from "@/leornian/PageStage";'],
  ["  const [loading, setLoading] = useState(true);", "$&\n  const results = useWorkbenchReveal(loading);"],
  ["    setLoading(true);\n", ""],
];

export const sectionLoadingPatches = {
  "components/agents/ConnectedAgents.tsx": [
    ...agentSection,
    [/      \{loading \? \(\n        <div [^\n]+>\n          <Loader2 [^\n]+>\n          \{(tr\([^\n]+\))\}\n        <\/div>\n      \) : !canConnect \? \(/,
      `      {loading ? <WorkbenchPending label={$1} /> : (
        <div ref={results}>
        {!canConnect ? (`],
    ["      )}\n\n      {modalOpen && (", "        )}\n        </div>\n      )}\n\n      {modalOpen && ("],
  ],
  "components/space/MyAgentsSection.tsx": [
    ...agentSection,
    ["  const isEmpty = !loading && cards.length === 0;", "  const isEmpty = cards.length === 0;"],
    ["      {isEmpty ? (", `      {loading ? <WorkbenchPending label={t("Loading...")} /> : (
        <div ref={results} className="space-y-6">
        {isEmpty ? (`],
    ["                loading={loading}\n", ""],
    ["      )}\n\n      {wizardOpen && (", "        )}\n        </div>\n      )}\n\n      {wizardOpen && ("],
  ],
  "components/sidebar/NavigationPrimitives.tsx": [
    progress, [/  if \(loading\)\n    return \(\n      <div aria-busy="true" className="space-y-3 px-3 py-4">[\s\S]*?\n    \)/,
      `  if (loading) return <LoadProgress label={t('Loading…')} />`],
  ],
  "components/sidebar/SidebarShell.tsx": [
    [/^(?:["']use client["'];?\n)?/, '$&import { WorkbenchPending } from "@/leornian/PageStage";\n'],
    [/    loading: \(\) => \(\n      <div aria-busy="true" className="space-y-1.5 px-2 py-1">[\s\S]*?\n    \),/,
      '    loading: () => <WorkbenchPending />,'],
  ],
  "components/settings/SettingsPresetsPanel.tsx": [
    progress, [/<div className="grid gap-3 pt-2 sm:grid-cols-2">\n          \{\[0, 1, 2, 3\][\s\S]*?\n        <\/div>/,
      '<LoadProgress label={t("Loading...")} />'],
    ['<div className="grid gap-3 pt-2 sm:grid-cols-2">', '<div className="dt-load-result grid gap-3 pt-2 sm:grid-cols-2">'],
  ],
  "features/settings/sections/WorkspaceSettingsSection.tsx": [
    progress, ['<div aria-busy="true" className="h-44 animate-pulse rounded-xl bg-[var(--muted)]" />', `<LoadProgress label={t("Loading...")} />`],
    ['<fieldset disabled={busy} className="min-w-0 disabled:opacity-70">', '<fieldset disabled={busy} className="dt-load-result min-w-0 disabled:opacity-70">'],
  ],
  "components/reading/workspace/ReadingActionCards.tsx": [
    progress, ["  Loader2,\n", ""],
    [/<div role="status" className="space-y-2">\s*<p [^>]+>\s*<Loader2 [^>]+\/>\s*\{t\("Working on it…"\)\}[\s\S]*?\n          <\/div>/,
      '<LoadProgress label={t("Working on it…")} />'],
  ],
  "components/memory/MemoryRunPanel.tsx": [
    ['  const label = loading\n', '  const label = loading && !selectedOption\n'],
    ['<span className="flex-1 truncate text-left">{label}</span>', '<span className={loading && !selectedOption ? "dt-load-line dt-load-compact" : "flex-1 truncate text-left"}>{label}</span>'],
  ],
  "components/learning/LearningDashboard.tsx": dashboard,
  "features/ui-layout/classic/ClassicLearningDashboard.tsx": dashboard,
  "components/learning/NewLearningPage.tsx": [
    ['import { usePageOpening }', 'import { usePageOpening, useWorkbenchReveal }'],
    ["  usePageOpening(loading);", "$&\n  const results = useWorkbenchReveal(loading)"],
    ['<div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:gap-5">', '<div ref={results} className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:gap-5">'],
  ],
  "components/settings/SettingsPageContent.tsx": [
    progress,
    [/const loading = \(\) => \([\s\S]*?\n\);/, `function LoadingSection() {
  const { t } = useTranslation();
  return <LoadProgress label={t("Loading...")} />;
}
const loading = () => <LoadingSection />;`],
  ],
  ...Object.fromEntries(["DocumentParsing", "Starters", "Attachments", "Network", "Guardian", "ArchivedChats", "Usage"].map(name => [
    `features/settings/sections/${name}SettingsSection.tsx`, [progress,
      [/<(?:div|p)\s+(?:role="status"\s+)?className="[^"]+"\s*>\s*(?:<Loader2 [^>]+\/>\s*)?\{(t\(["']Loading[^"']*["']\))\}\s*<\/(?:div|p)>/g,
        '<LoadProgress label={$1} />', name === "Guardian" ? 2 : 1],
    ],
  ])),
  "features/settings/sections/VideoLearningSettingsSection.tsx": [
    progress, [", Loader2, Server", ", Server"],
    ['<Loader2 className="h-5 w-5 animate-spin" />', '<LoadProgress label={t("Loading...")} />'],
  ],
  "components/settings/SubagentSettingsEditor.tsx": [
    progress, [/<div className="flex items-center gap-2 text-\[13px\] text-\[var\(--muted-foreground\)\]">\s*<Loader2 [^>]+\/>\s*\{(tr\(\{ zh: "加载中…", en: "Loading…" \}\))\}\s*<\/div>/,
      '<LoadProgress label={$1} />'],
  ],
  "components/memory/MemoryGraph.tsx": [
    progress, ["  Loader2,\n", ""],
    [/          \{loading && \(\n            <div className="pointer-events-none absolute inset-0 grid place-items-center">[\s\S]*?\n          \)\}/,
      `          {loading && <LoadProgress overlay label={t("Composing memory graph…")} />}`],
    [/graph && !loading &&/g, "graph &&", 2],
  ],
  "components/memory/MemoryWorkbench.tsx": [
    [/^"use client";/, '$&\nimport { usePageOpening } from "@/leornian/PageStage";'],
    ['  const [content, setContent] = useState("");', `$&
  const [opening, setOpening] = useState(true);
  const [readError, setReadError] = useState("");
  usePageOpening(opening, docKey);`],
    [/  const loadDoc = useCallback\(async \(\) => \{[\s\S]*?\n  \}, \[layer, docKey\]\);/,
      `  const loadDoc = useCallback(async () => {
    setReadError("");
    try {
      const res = await apiFetch(apiUrl(\`/api/memory/doc/\${layer}/\${docKey}\`));
      const data = await asJsonOrThrow(res) as DocResponse;
      setContent(data?.content || "");
      setEditorValue(data?.content || "");
    } catch (error) {
      setReadError(error instanceof Error ? error.message : String(error));
    } finally {
      setOpening(false);
    }
  }, [layer, docKey]);`],
    ["      setDocKey(next);\n", ""],
    ['            {editing ? (', `            {readError && <div role="alert">{readError} <button type="button" onClick={() => void loadDoc()}>{t("Retry")}</button></div>}
            {editing ? (`],
    ['              <EmptyState t={t} />', '              !readError && !opening && <EmptyState t={t} />'],
  ],
};

export const localLoadingPatches = {
  "components/knowledge/KnowledgePage.tsx": [
    progress, sliding,
    ['import { usePageOpening }', 'import { PagePending, usePageOpening }'],
    ['import { Loader2 } from "lucide-react";\n', ""],
    [/const panelLoading = \(\) => \([\s\S]*?\n\);/, 'const panelLoading = () => <PagePending />;'],
    ['    loading: panelLoading,', '    loading: () => <EnginePending />,'],
    ['export default function KnowledgePage() {', `function EnginePending() {
  const { t } = useTranslation();
  return <LoadProgress label={t("Loading...")} />;
}

$&`],
    [/  const openKb = useCallback\(\(name: string\) => \{[\s\S]*?\n  \}, \[\]\);/, `${catalogRoute}
  const openKb = useCallback((name: string) => navigateKb(name), [navigateKb]);`],
    [`              onBack={() => {
                setHomeSection("knowledge-bases");
                setView("home");
              }}`, `              onBack={() => navigateKb(null)}`],
    [/      \{loading && view !== "home" \? \(\n        <div[^\n]+\n          <Loader2[^\n]+\n        <\/div>/,
      `      {loading && view !== "home" && !selectedKb && !selectedProvider ? (
        <LoadProgress label={t("Loading...")} />`],
    ['        <div className="flex min-h-0 flex-1">\n          {view === "home" ? (',
      `        <div className="relative flex min-h-0 flex-1 overflow-clip [&>[data-sliding-pane]]:flex">
          <SlidingPane paneKey={view === "engine" ? "engine" : "catalog"} order={view === "engine" ? 1 : 0} waitLabel={t("Loading...")}>
          {view === "home" ? (`],
    ["          )}\n        </div>\n      )}\n\n      {createOpen ?", "          )}\n          </SlidingPane>\n        </div>\n      )}\n\n      {createOpen ?"],
  ],
  "components/reading/library/LibraryShell.tsx": [
    [/^'use client'/, `$&\nimport { usePageOpening } from "@/leornian/PageStage"`],
    ["  const [otherCount, setOtherCount]", "  usePageOpening(!!loading, view)\n$&"],
  ],
  "components/reading/ReaderPane.tsx": [
    progress, sliding,
    [/<div role="status" aria-label=\{t\("Loading"\)\} className="flex h-full items-center justify-center">[\s\S]*?<\/div>/,
      '<LoadProgress label={t("Opening document…")} />'],
    [/        <div className="min-w-0 flex-1">\n          \{loadingMaterial \? \([\s\S]*?\) : !material \? \(/,
      `        <div className="relative min-w-0 flex-1 overflow-clip">
          {loadingMaterial && <LoadProgress overlay label={t("Opening document…")} />}
          <SlidingPane paneKey={material?.material_id ?? "empty"} enabled={!!material}
            waitLabel={t("Opening document…")}>
          {!material && loadingMaterial ? null : !material ? (`],
    ["          )}\n        </div>\n\n        {material && ownAnnotationList", "          )}\n          </SlidingPane>\n        </div>\n\n        {material && ownAnnotationList"],
  ],
  "components/reading/PdfDocumentView.tsx": [
    progress, loadingText, ['import { Loader2 } from "lucide-react";\n', ""],
  ],
  "components/reading/EpubDocumentView.tsx": [
    progress, [", Loader2 }", " }"],
    [/<div\n            className="absolute inset-0 flex items-center justify-center gap-2 text-xs"\n            style=\{surface\}[\s\S]*?<\/div>/,
      '<LoadProgress overlay label={t("Opening document…")} />'],
  ],
  "components/reading/TextUnitView.tsx": [
    progress, ["  Loader2,\n", ""], loadingText,
    ["        {loading ? (\n          <LoadProgress", `        {loading && text && <LoadProgress overlay label={t("Loading…")} />}
        {loading && !text ? (
          <LoadProgress`],
  ],
  "components/reading/PdfImageZoomOverlay.tsx": [
    progress, loadingText, ["import { Loader2, RotateCcw", "import { RotateCcw"],
  ],
  "components/reading/workspace/ReadingWorkspace.tsx": [
    ["  Loader2,\n", ""],
    [/    loading: \(\) => \(\n      <div className="(?:flex h-full|fixed inset-0)[^\n]+\n        <Loader2[^\n]+\n      <\/div>\n    \),/g,
      '    loading: () => <WorkbenchPending overlay />,', 2],
    ['import { PagePending }', 'import { PagePending, WorkbenchPending }'],
  ],
  "components/learning/LearningShell.tsx": [
    progress,
    [/export function LearningSkeleton\([\s\S]*?\n\}\n/, `export function LearningSkeleton(_props: { count?: number }) {
  const { t } = useTranslation()
  return <LoadProgress label={t('Loading…')} />
}
`],
  ],
  "components/learning/practice/PracticePage.tsx": [
    progress, [': t("Loading…")}', ': <LoadProgress label={t("Loading…")} />}'],
  ],
  "app/(workspace)/learning/mastery/page.tsx": [
    ['import { Loader2 } from "lucide-react";', 'import { WorkbenchPending } from "@/leornian/PageStage";'],
    [/      fallback=\{\n        <div[^>]+>\n          <Loader2[^\n]+\n        <\/div>\n      \}/, "      fallback={<WorkbenchPending />}"],
  ],
  "app/(utility)/profile/page.tsx": [progress, loadingText],
  "app/(admin)/admin/users/page.tsx": [
    progress,
    [/<div className="divide-y divide-\[var\(--border\)\]" aria-hidden>\n              \{\[0, 1, 2\][\s\S]*?\n            <\/div>/,
      '<LoadProgress label={t("Loading...")} />'],
  ],
  "components/settings/SettingsLoadStatusBanner.tsx": [progress, loadingText],
  "components/settings/WebFetchBackendCard.tsx": [progress, loadingText],
  "components/settings/MinerUEngineSettings.tsx": [progress, loadingText],
  "components/knowledge/IndexingModelSelector.tsx": [progress, loadingText],
  "components/memory/MemorySection.tsx": [
    progress,
    [/<div className="flex (?:min-h-\[300px\] )?items-center justify-center[^"]*">\s*<Loader2 className="h-[45] w-[45] animate-spin text-\[var\(--muted-foreground\)\]" \/>\s*<\/div>/g,
      '<LoadProgress label={t("Loading...")} />', 4],
  ],
  "features/chat/trace/TracePresentation.tsx": [
    progress,
    [/<div className="flex items-center gap-2 py-1 pl-1 text-xs text-\[var\(--muted-foreground\)\]">\s*<span [^\n]+\n      \{t\("Loading the full trace…"\)\}\s*<\/div>/,
      '<LoadProgress label={t("Loading the full trace…")} />'],
  ],
};
