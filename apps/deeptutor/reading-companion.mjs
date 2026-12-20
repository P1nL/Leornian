const reading = "components/reading/workspace/";
const composer = "components/chat/home/";

export const readingCompanionPatches = {
  [`${reading}ReadingWorkspace.tsx`]: [
    ["  GraduationCap,\n", ""],
    [/import \{\n  PAGE_QUIZ_CAPABILITY,[\s\S]*?from "@\/lib\/reading-passage-prompts";/, `import { addReadingPage, discardSubmittedReadingPages } from "@/leornian/reading-page-references";
import type { ReadingReferencePayload, SelectedReadingReference } from "@/lib/reading-references";`],
    ["import { CompanionHead, ReadingBar }", "import { ReadingBar }"],
    ["    buildMasteryPath,\n", ""],
    ['  const prefillInputRef =', '  const [pageReferences, setPageReferences] = useState<SelectedReadingReference[]>([]);\n  const prefillInputRef ='],
    [/  \/\/ Stable: the companion hands it to the workspace ⋯[\s\S]*?(?=  const \[showNotebook)/, ""],
    ["  const [showMastery, setShowMastery] = useState(false);\n", ""],
    [/      \{\n        key: "mastery",[\s\S]*?      \},\n/, ""],
    [/  \/\/ "Quiz me": a quiz turn[\s\S]*?(?=  if \(loading\))/, `  const referenceThisPage = () => {
    if (!material || material.material_id !== activeTab?.material.material_id ||
      activeLocator < 1 || activeLocator > material.unit_count) return;
    const title = material.unit === "page" ? t("Page {{page}}", { page: activeLocator }) :
      material.unit_refs?.find((unit) => unit.locator === activeLocator)?.title?.trim() ||
      material.outline?.find((unit) => unit.locator === activeLocator)?.title?.trim() ||
      \`#\${activeLocator}\`;
    setPageReferences((current) => addReadingPage(current, {
      materialId: material.material_id,
      revision: material.revision ?? 1,
      materialTitle: material.title || material.filename,
      unit: material.unit,
    }, { locator: activeLocator, title }));
    toggleCompanion(true);
    window.requestAnimationFrame(focusReadingComposer);
  };

  const removeReadingReference = (materialId: string, revision: number) =>
    setPageReferences((current) => current.filter(
      (entry) => entry.materialId !== materialId || entry.revision !== revision,
    ));

  const onCompanionSent = (references: ReadingReferencePayload[]) => {
    setSelection(null);
    if (references.length) setPageReferences((current) => discardSubmittedReadingPages(current, references));
  };

`],
    ['<div className="col-start-1 col-end-4 min-w-0">', '<div className="relative z-40 col-start-1 col-end-4 min-w-0">'],
    ["            onQuiz={quizThisPage}", "            onReferencePage={referenceThisPage}"],
    ["            onOpenCompanion={() => toggleCompanion(true)}", "            onToggleCompanion={() => toggleCompanion(!companionOpen)}"],
    ['className="absolute inset-0 z-20 bg-[var(--overlay)]"', 'className="absolute inset-x-0 bottom-0 top-12 z-20 bg-[var(--overlay)]"'],
    ['<Popup open={companionOpen} data-reading-panel="companion"\n          className="absolute inset-y-0 right-0 z-30 w-[min(420px,100%)] min-h-0 min-w-0 xl:static xl:col-start-5 xl:row-span-2 xl:row-start-1 xl:w-auto">', `<Popup open={companionOpen} data-reading-panel="companion"
          data-companion-focus={panels.companionFocus}
          className="absolute bottom-0 right-0 top-12 z-30 w-[min(420px,100%)] min-h-0 min-w-0 xl:static xl:col-start-5 xl:row-span-2 xl:row-start-1 xl:w-auto">`],
    ["            onOpenLinker={openLinker}", `            onOpenLinker={() => setShowLinker(true)}
            pageReferences={pageReferences}
            onRemoveReadingReference={removeReadingReference}
            onSent={onCompanionSent}
            onStartOver={() => {
              setSelection(null);
              setPageReferences([]);
              setReadingViewport({ selection: "" });
              newConversation();
            }}
            focus={{ active: panels.companionFocus, toggle: panels.toggleFocus }}`],
    [/            head=\{\n              <CompanionHead[\s\S]*?            \}\n/, ""],
    [/      \{showMastery && \([\s\S]*?      \)\}\n\n/, ""],
  ],
  [`${reading}ReadingBar.tsx`]: [
    ["  Maximize2,\n", ""],
    ["  SquarePen,\n", "  BookmarkPlus,\n"],
    ['import { PageToolButtons, ReadAloudButton }', 'import { PageToolButtons }'],
    ['function BarButton({', 'export function BarButton({'],
    [/\/\*\*\n \* The reading workspace's one row[\s\S]*?(?=export function ReadingBar)/, ""],
    ["  onQuiz,", "  onReferencePage,"],
    ["  onQuiz: () => void;", "  onReferencePage: () => void;"],
    [/onOpenCompanion/g, "onToggleCompanion", 3],
    ['        <ReadAloudButton disabled={!materialReady} />\n        <PageToolButtons disabled={!materialReady || busy} onQuiz={onQuiz} />', `        <BarButton
          label={t("Reference this page")}
          onClick={onReferencePage}
          disabled={!materialReady}
        >
          <BookmarkPlus size={14} />
        </BarButton>
        <PageToolButtons disabled={!materialReady || busy} />`],
    [/        \{!companionOpen && \([\s\S]*?        \)\}/, `        <BarButton
          label={t(companionOpen ? "Put the companion away" : "Open the companion")}
          onClick={onToggleCompanion}
          expanded={companionOpen}
          active={companionOpen}
        >
          {companionOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
        </BarButton>`],
    [/\n\/\*\*\n \* The top of the companion's sheet[\s\S]*$/, "\n"],
  ],
  [`${reading}ReadAloudButton.tsx`]: [
    ['import { ListChecks, Loader2, Sparkles, Square, Volume2 }', 'import { Loader2, Sparkles }'],
    ['import { useTranslation } from "react-i18next";\n', ""],
    [/\/\*\*\n \* Read-aloud[\s\S]*?(?=  const shared = useReadingActions\(\);\n  if \(!shared)/, `export function PageToolButtons({ disabled }: { disabled?: boolean }) {
`],
    [/      <Tooltip label=\{t\("Quiz me on this page"\)\}>[\s\S]*?      <\/Tooltip>\n/, ""],
  ],
  [`${reading}useReadingPanelLayout.ts`]: [
    ["const companionFocus = focus !== null && enabled && dockedCompanionOpen", "const companionFocus = focus !== null && companionOpen"],
  ],
  [`${reading}WorkspaceMenu.tsx`]: [
    ['    ["conversation", t("Conversation"), sections.conversation],\n', ""],
    [" * The reader and the companion hand their ⋯ items up through the host, so\n * the page has one ⋯ instead of three a hand's width apart.", " * The open document registers its actions with the reading workspace."],
  ],
  "components/reading/workspace-menu-context.ts": [
    ['export type WorkspaceMenuSection = "material" | "conversation";', 'export type WorkspaceMenuSection = "material";'],
    [/ \* The reader, the companion and the collection[\s\S]*? \* hand them up here, and the top bar lists them in one place\./, " * The document and collection actions share the reader's menu."],
  ],
  [`${reading}ReadingCompanion.tsx`]: [
    ["  BookmarkPlus,", "  Activity,\n  BookmarkPlus,"],
    ["  PanelRight,\n", "  Maximize2,\n  Minimize2,\n  MoreHorizontal,\n  Plus,\n  SquarePen,\n"],
    ['import { useTranslation }', `import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import Tooltip from "@/shared/ui/Tooltip";
import type { ReadingReferencePayload, SelectedReadingReference } from "@/lib/reading-references";
import { BarButton } from "./ReadingBar";
import { useTranslation }`],
    [/import \{\n  useWorkspaceMenuSection,\n  type WorkspaceMenuItem,\n\} from "@\/components\/reading\/workspace-menu-context";\n/, ""],
    ["  head,\n", "  pageReferences,\n  onRemoveReadingReference,\n  onSent,\n  onStartOver,\n  focus,\n"],
    ['  /** The sheet\'s own header, with the companion\'s controls. */\n  head?: React.ReactNode;', `  pageReferences: SelectedReadingReference[];
  onRemoveReadingReference: (materialId: string, revision: number) => void;
  onSent: (references: ReadingReferencePayload[]) => void;
  onStartOver: () => void;
  focus: { active: boolean; toggle: () => void };`],
    ['  const [turnsOpen, setTurnsOpen] = useState(false);', `  const [turnsOpen, setTurnsOpen] = useState(false);
  const [actionsOpen, setActionsOpen] = useState(false);
  const turnsMenu = useMenuPopover<HTMLDivElement>(turnsOpen, setTurnsOpen);
  const actionsMenu = useMenuPopover<HTMLDivElement>(actionsOpen, setActionsOpen);`],
    [/  const closeTurns =[\s\S]*?(?=  \/\/ "Ask a follow-up")/, ""],
    [/  \/\/ Handed to the workspace's single[\s\S]*?  useWorkspaceMenuSection\("conversation", menuItems\);\n/, `  const actions = [
    { icon: Activity, label: t("Activity"), run: () => viewerPanelRef.current?.focusActivityHome() },
    { icon: BookmarkPlus, label: t("Save to Notebook"), disabled: !chatSavePayload, run: () => setShowSaveModal(true) },
    { icon: Download, label: t("Download Markdown"), disabled: !hasMessages, run: downloadMarkdown },
  ];
`],
    [/      \{head\}[\s\S]*?(?=            <p className="flex w-full items-center)/, `      <div className="dt-companion-head relative z-40 flex h-12 shrink-0 items-center pl-3 pr-2">
        <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-[var(--foreground)]">
          {activeConversation?.title?.trim() || t("Reading companion title")}
        </span>
        <BarButton label={t("New conversation")} onClick={onStartOver} disabled={!hasMessages && !activeConversation}>
          <SquarePen size={14} />
        </BarButton>
        <div ref={turnsMenu}>
          <Tooltip label={t("Jump to a question")} suppressed={turnsOpen}>
            <button type="button" aria-label={t("Jump to a question")} aria-haspopup="menu" aria-expanded={turnsOpen}
              disabled={!chatOutline.length} onClick={() => setTurnsOpen((open) => !open)}
              className="dt-companion-icon">
              <ListOrdered size={14} />
            </button>
          </Tooltip>
          <Popup open={turnsOpen} role="menu" aria-label={t("Jump to a question")}
            className="dt-reading-choices absolute right-2 top-full w-60 max-w-[calc(100%-1rem)] rounded-2xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[12px] shadow-md">
`],
    ['                  onClick={() => {\n                    closeTurns();', '                  role="menuitem"\n                  onClick={() => {\n                    setTurnsOpen(false);'],
    [`          </Popup>
      </div>

      <div
        ref={messagesContainerRef}`, `          </Popup>
        </div>
        <BarButton label={t("Link earlier reading conversations")} onClick={onOpenLinker}
          active={linkedSessionIds.length > 0} disabled={!activeConversation}>
          <Link2 size={14} />
        </BarButton>
        <BarButton label={t(focus.active ? "Exit companion focus" : "Focus reading companion")}
          onClick={focus.toggle} active={focus.active} pressed={focus.active}>
          {focus.active ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
        </BarButton>
        <div ref={actionsMenu} className="relative">
          <Tooltip label={t("Conversation actions")} suppressed={actionsOpen}>
            <button type="button" aria-label={t("Conversation actions")} aria-haspopup="menu" aria-expanded={actionsOpen}
              onClick={() => setActionsOpen((open) => !open)} className="dt-companion-icon">
              <MoreHorizontal size={14} />
            </button>
          </Tooltip>
          <Popup open={actionsOpen} role="menu" aria-label={t("Conversation actions")}
            className="dt-reading-choices absolute right-0 top-full mt-1 w-48 rounded-lg border border-[var(--border)] bg-[var(--popover)] p-1 text-[12px] shadow-md">
            {actions.map(({ icon: Icon, label, disabled, run }) => (
              <button key={label} type="button" role="menuitem" disabled={disabled}
                className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)] disabled:opacity-45"
                onClick={() => { setActionsOpen(false); void run(); }}>
                <Icon size={14} className="text-[var(--muted-foreground)]" />
                {label}
              </button>
            ))}
          </Popup>
        </div>
        <BarButton label={t("New tab")} onClick={() => viewerPanelRef.current?.openNewTab()}>
          <Plus size={14} />
        </BarButton>
      </div>

      <div
        ref={messagesContainerRef}`],
    ["          onSent={onClearSelection}", `          pageReferences={pageReferences}
          onRemoveReadingReference={onRemoveReadingReference}
          onSent={onSent}`],
    ["        open={viewerOpen}\n", "        open={viewerOpen}\n        contained\n"],
  ],
  [`${reading}ReadingComposer.tsx`]: [
    ['import { setReadingViewport }', `import type { ReadingReferencePayload, SelectedReadingReference } from "@/lib/reading-references";
import { setReadingViewport }`],
    ['  selection,\n  onSent,', '  selection,\n  pageReferences,\n  onRemoveReadingReference,\n  onSent,'],
    ['  onSent: () => void;', `  pageReferences: SelectedReadingReference[];
  onRemoveReadingReference: (materialId: string, revision: number) => void;
  onSent: (references: ReadingReferencePayload[]) => void;`],
    ["{ bookReferences: submission.bookReferences }", "{ bookReferences: submission.bookReferences, readingReferences: submission.readingReferences }"],
    ["        onSent();", "        onSent(submission.readingReferences);"],
    ["      inputHeader={", `      selectedReadingReferences={pageReferences}
      onRemoveReadingReference={onRemoveReadingReference}
      inputHeader={`],
  ],
  [`${composer}StandaloneComposer.tsx`]: [
    ['} from "@/lib/book-references";', `} from "@/lib/book-references";
import { selectedReadingsToPayload, type ReadingReferencePayload, type SelectedReadingReference } from "@/lib/reading-references";`],
    ["  bookReferences: BookReferencePayload[];", "  bookReferences: BookReferencePayload[];\n  readingReferences: ReadingReferencePayload[];"],
    ["  inputHeader?: React.ReactNode;", `  inputHeader?: React.ReactNode;
  selectedReadingReferences?: SelectedReadingReference[];
  onRemoveReadingReference?: (materialId: string, revision: number) => void;`],
    ["  inputHeader,\n  capabilities,", "  inputHeader,\n  selectedReadingReferences = [],\n  onRemoveReadingReference,\n  capabilities,"],
    ["        selectedBookReferences.length > 0 ||", "        selectedBookReferences.length > 0 ||\n        selectedReadingReferences.length > 0 ||"],
    ["        bookReferences: selectedBooksToPayload(selectedBookReferences),", "        bookReferences: selectedBooksToPayload(selectedBookReferences),\n        readingReferences: selectedReadingsToPayload(selectedReadingReferences),"],
    ["      selectedBookReferences,\n      selectedHistorySessions,", "      selectedBookReferences,\n      selectedReadingReferences,\n      selectedHistorySessions,"],
    ["        selectedBookReferences={selectedBookReferences}", `        selectedBookReferences={selectedBookReferences}
        selectedReadingReferences={selectedReadingReferences}
        onRemoveReadingReference={onRemoveReadingReference}`],
  ],
  [`${composer}SessionViewerPanel.tsx`]: [
    ["  focusActivityHome(): void;", "  focusActivityHome(): void;\n  openNewTab(): void;"],
    ["  allowNewTabs?: boolean;", "  allowNewTabs?: boolean;\n  contained?: boolean;"],
    ["    allowNewTabs = true,", "    allowNewTabs = true,\n    contained = false,"],
    ["    setActiveTabId(newTabId);\n  }, [t]);", "    setActiveTabId(newTabId);\n    onAutoOpen();\n  }, [onAutoOpen, t]);"],
    [/      focusActivityHome,\n/g, "      focusActivityHome,\n      openNewTab,\n", 2],
    ['      className="dt-viewer-panel fixed right-0 top-0 z-[30] flex h-dvh flex-col bg-[var(--card)] max-md:!w-full md:max-w-[92vw]"', `      data-viewer-contained={contained || undefined}
      className={\`dt-viewer-panel z-[30] flex flex-col bg-[var(--card)] \${contained ? "absolute" : "fixed right-0 top-0 h-dvh max-md:!w-full md:max-w-[92vw]"}\`}`],
    ["        width: `var(${VIEWER_WIDTH_VAR}, ${VIEWER_WIDTH_DEFAULT}px)`,", "        width: contained ? undefined : `var(${VIEWER_WIDTH_VAR}, ${VIEWER_WIDTH_DEFAULT}px)`,"],
    ["      <div\n        onPointerDown={startResize}", "      {!contained && <div\n        onPointerDown={startResize}"],
    ["      </div>\n      <TabBar", "      </div>}\n      <TabBar"],
  ],
  [`${composer}ChatComposer.tsx`]: [
    ["  onRemoveReadingReference?: (materialId: string) => void;", "  onRemoveReadingReference?: (materialId: string, revision: number) => void;"],
    ["      label: `${material.materialTitle} (${material.units.length})`,", '      label: `${material.materialTitle} · ${material.units.map((unit) => unit.title).join(", ")}`,'],
    ["        ? () => onRemoveReadingReference(material.materialId)", "        ? () => onRemoveReadingReference(material.materialId, material.revision)"],
    ["                    materials={(query) => (", "                    materials={("],
    ["                        query={query}\n", ""],
    ['                          else if (key === "books") onSelectBookPicker();\n', ""],
    ['                          else if (key === "question_bank")\n                            onSelectQuestionBankPicker();\n', ""],
  ],
  [`${composer}ComposerResources.tsx`]: [
    ["  Search,\n", ""],
    ["  materials: (query: string) => ReactNode;", "  materials: ReactNode;"],
    ["  const searchRef = useRef<HTMLInputElement>(null);", "  const closeRef = useRef<HTMLButtonElement>(null);"],
    ['  const [query, setQuery] = useState("");\n', ""],
    ['    setQuery("");\n', ""],
    ["    else searchRef.current?.focus({ preventScroll: true });", "    else closeRef.current?.focus({ preventScroll: true });"],
    ["                  aria-label={t(\"Close\")}", "                  ref={closeRef}\n                  aria-label={t(\"Close\")}"],
    [/                      <div className="flex items-center gap-2 px-3 py-2">[\s\S]*?(?=                      \{\(\n                        \["Reference materials")/, ""],
    [/                        const rows = items.filter\([\s\S]*?                        return \(/, `                        const rows = items.filter((item) => item.group === group);
                        const overview = group === "Reference materials";
                        if (!overview && !rows.length) return null;
                        return (`],
    [/                            className="border-t border-\[var\(--border\)\]\/60 py-1"[\s\S]*?                              materials\(query\)\}/, `                            className={\`px-1.5 py-1 \${overview ? "" : "border-t border-[var(--border)]/60"}\`}
                          >
                            {!overview && (
                              <h3 className="px-2.5 py-1 text-[11px] font-medium text-[var(--muted-foreground)]">
                                {t(group)}
                              </h3>
                            )}
                            {overview && materials}`],
    ["flex min-h-9 w-full items-center gap-2 px-3 py-1.5", "mb-0.5 flex min-h-9 w-full items-center gap-2 rounded-lg px-2.5 py-1.5"],
  ],
  "components/chat/space/ChatSpaceMenu.tsx": [
    ['    if (attachmentsOnly) return key === "attach";', `    if (attachmentsOnly) return key === "attach";
    if (variant === "resources" && (key === "books" || key === "question_bank")) return false;`],
    ['? "grid grid-cols-2"', '? "grid grid-cols-2 gap-0.5"'],
    ['? "px-3 py-2 text-[12px]"', '? "rounded-lg px-2.5 py-2 text-[12px]"'],
  ],
  "locales/zh/app.json": [
    ['  "Jump to a question": "跳到某个提问",', '  "Jump to a question": "提问消息定位",\n  "Reference this page": "引用本页",'],
  ],
  "locales/en/app.json": [
    ['  "Jump to a question": "Jump to a question",', '  "Jump to a question": "Jump to a question",\n  "Reference this page": "Reference this page",'],
  ],
};

export const companionViewerPatches = {
  [`${reading}ReadingWorkspace.tsx`]: [
    [`    if (!material || material.material_id !== activeTab?.material.material_id ||
      activeLocator < 1 || activeLocator > material.unit_count) return;`, `    if (!material || activeLocator < 1 || activeLocator > material.unit_count) return;`],
  ],
  [`${reading}SourceNavigator.tsx`]: [
    ["dt-reading-navigator absolute inset-y-0", "dt-reading-navigator absolute bottom-0 top-12"],
  ],
  [`${composer}SessionViewerPanel.tsx`]: [
    ["            sideChatAgents={agents}\n", ""],
    [/\/\*\* The applet is sized once,[\s\S]*$/, `function GeogebraTabBody({
  script,
  editable = false,
}: {
  script: string;
  editable?: boolean;
}) {
  return (
    <div className="h-full w-full min-h-0 min-w-0 overflow-hidden bg-[var(--card)] p-2">
      <Geogebra script={script} editable={editable} fitContainer className="m-0 border-0 bg-transparent" />
    </div>
  );
}
`],
  ],
  [`${composer}LazySessionViewerPanel.tsx`]: [
    ["      focusActivityHome: () => callPanel((panel) => panel.focusActivityHome()),", `      focusActivityHome: () => callPanel((panel) => panel.focusActivityHome()),
      openNewTab: () => callPanel((panel) => panel.openNewTab()),`],
  ],
  [`${composer}ViewerLauncher.tsx`]: [
    ["  useEffect,\n", ""],
    ["  ChevronDown,\n", ""],
    ['import ResponderList from "@/components/chat/home/ResponderList";\n', ""],
    ['  /** Open a side chat with whoever is picked (Dito from the tile itself). */\n', ""],
    ['  /** Connected agents a side chat can be opened with. */\n  sideChatAgents?: { name: string; kind?: string }[];\n', ""],
    ["  sideChatAgents = [],\n", ""],
    ["          <SideChatTile", '          <ToolTile\n            icon={MessagesSquare}\n            label={t("Ask Dito")}'],
    ['            aboutConversation={sideChatAboutConversation}\n            agents={sideChatAgents}\n', ""],
    ["            onOpen={onOpenSideChat}", "            onClick={() => onOpenSideChat(DITO)}"],
    [/\/\*\*\n \* "Ask Dito",[\s\S]*?(?=function ShortcutChip)/, ""],
    [/ \* - Tools: what can be opened from nothing[\s\S]*?   blank GeoGebra board\./, " * - Tools: a side chat, a Markdown note, a local file, or a blank GeoGebra board."],
  ],
  "components/Geogebra.tsx": [
    ["  perspective?: string\n", "  perspective?: string\n  fitContainer?: boolean\n"],
    [/^  perspective,$/m, "  perspective,\n  fitContainer = false,"],
    ['    setLoading(true)\n', `    const frame = containerAtMount?.parentElement
    let resizeObserver: ResizeObserver | undefined
    let disposeApplet: (() => void) | undefined
    const measure = () => ({
      width: frame?.clientWidth || width,
      height: frame?.clientHeight || height,
    })
    setLoading(true)
`],
    ["            width,\n            height,", "            ...(fitContainer ? measure() : { width, height }),"],
    ["                setGridVisible?: (visible: boolean) => void", `                setGridVisible?: (visible: boolean) => void
                setSize?: (width: number, height: number) => void
                remove?: () => void`],
    ["              if (cancelled) return\n              if (payload?.show_axes", `              if (cancelled) return
              disposeApplet = () => api.remove?.()
              if (fitContainer && frame && api.setSize) {
                let previousWidth = 0
                let previousHeight = 0
                const resize = () => {
                  const nextWidth = frame.clientWidth
                  const nextHeight = frame.clientHeight
                  if (!nextWidth || !nextHeight ||
                    (nextWidth === previousWidth && nextHeight === previousHeight)) return
                  previousWidth = nextWidth
                  previousHeight = nextHeight
                  api.setSize?.(nextWidth, nextHeight)
                }
                resize()
                if (typeof ResizeObserver !== 'undefined') {
                  resizeObserver = new ResizeObserver(resize)
                  resizeObserver.observe(frame)
                }
              }
              if (payload?.show_axes`],
    ["      cancelled = true\n      if (containerAtMount)", "      cancelled = true\n      resizeObserver?.disconnect()\n      disposeApplet?.()\n      if (containerAtMount)"],
    ["[script, payload, width, height, editable, perspective]", "[script, payload, width, height, editable, perspective, fitContainer]"],
    ['className={`my-4 overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] ${className}`}', `className={\`\${fitContainer ? 'dt-geometry-board flex h-full min-h-0 min-w-0 flex-col' : 'my-4'} overflow-hidden rounded-xl border border-[var(--border)] bg-[var(--card)] \${className}\`}`],
    ['<div className="relative" style={{ minHeight: height }}>', `<div className={fitContainer ? "relative min-h-0 min-w-0 flex-1 overflow-hidden" : "relative"}
            style={fitContainer ? undefined : { minHeight: height }}>`],
  ],
  "tests/composer-resources.spec.tsx": [
    ['        materials={() => <button>Books</button>}', '        materials={<button>Attach files</button>}'],
    ['screen.queryByText("Books")', 'screen.queryByText("Attach files")'],
    [`  expect(
    screen.getByRole("textbox", { name: "Search resource types" }),
  ).toHaveFocus();`, `  expect(screen.queryByRole("textbox", { name: "Search resource types" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Reference materials" })).toBeNull();
  expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();`],
  ],
  "tests/lazy-session-viewer-panel.spec.tsx": [
    ['      focusActivityHome: () => fixture.calls.push("activity"),', '      focusActivityHome: () => fixture.calls.push("activity"),\n      openNewTab: () => fixture.calls.push("new tab"),'],
  ],
  "tests/viewer-launcher.spec.tsx": [
    [/  \/\/ Nothing to talk about yet,[\s\S]*?(?=  expect\(screen.getByText\(\/open here on their own)/, `  const askLeo = screen.getByRole("button", { name: /Ask Leo/ });
  expect(askLeo).not.toHaveAttribute("aria-disabled", "true");
  expect(screen.queryByRole("button", { name: "Ask someone else" })).toBeNull();
  fireEvent.click(askLeo);
  expect(await within(tabBar()).findByRole("button", { name: "Leo" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "New tab" }));
`],
  ],
  "tests/reading-composer-resources.spec.tsx": [
    ['import type { ResourceSelection }', `import type { StandaloneComposerSubmission } from "@/components/chat/home/StandaloneComposer";
import type { SelectedReadingReference } from "@/lib/reading-references";
import type { ResourceSelection }`],
    ["    resourceCatalog?: ComposerResourceCatalog;", `    selectedReadingReferences?: SelectedReadingReference[];
    onSubmit: (submission: StandaloneComposerSubmission) => void;
    resourceCatalog?: ComposerResourceCatalog;`],
    ["  setResourceSelection: vi.fn(),", "  setResourceSelection: vi.fn(),\n  sendMessage: vi.fn(),"],
    ["    sendMessage: vi.fn(),", "    sendMessage: captured.sendMessage,"],
    ["        selection={null}", "        selection={null}\n        pageReferences={[]}\n        onRemoveReadingReference={vi.fn()}"],
    [/\n\}\);\n*$/, `
  it("sends the pinned revision and locator through a normal turn", () => {
    const onSent = vi.fn();
    const pages: SelectedReadingReference[] = [{
      materialId: "abd012347654",
      revision: 3,
      materialTitle: "Biology",
      unit: "page",
      units: [{ locator: 7, title: "Page 7" }],
    }];
    render(<ReadingComposer placeholder="Ask" selection={null} pageReferences={pages}
      onRemoveReadingReference={vi.fn()} onSent={onSent} onRemoveSelection={vi.fn()}
      linkedSessionIds={["earlier"]} />);
    expect(captured.props?.selectedReadingReferences).toEqual(pages);
    const readingReferences = [{ material_id: "abd012347654", revision: 3, locators: [7] }];
    captured.props?.onSubmit({
      content: "Explain this", attachments: [], knowledgeBases: [], notebookReferences: [],
      historyReferences: [], bookReferences: [], readingReferences, questionNotebookReferences: [],
      memoryReferences: [], persona: null, llmSelection: null, subagentBudget: null,
    });
    expect(captured.sendMessage).toHaveBeenCalledWith(
      "Explain this", [], undefined, [], ["earlier"], { bookReferences: [], readingReferences }, [], undefined, [],
    );
    expect(onSent).toHaveBeenCalledWith(readingReferences);
  });
});
`],
  ],
};

export const companionLayoutPatches = {
  [`${reading}ReadingWorkspace.tsx`]: [
    ["    if (!material || activeLocator < 1 || activeLocator > material.unit_count) return;",
      "    if (!materialReady || !material || activeLocator < 1 || activeLocator > material.unit_count) return;"],
    ['    activeTab?.material.status === "ready" && !isMedia && Boolean(material);',
      '    activeTab?.material.status === "ready" && !isMedia && material?.material_id === activeTab.material.material_id;'],
  ],
  "components/Geogebra.tsx": [
    ["import React, { useEffect, useRef, useState } from 'react'", `import React, { useEffect, useRef, useState } from 'react'
import '@/leornian/geometry-board.css'`],
    ["            ...(fitContainer ? measure() : { width, height }),",
      "            ...(fitContainer ? { ...measure(), disableAutoScale: true } : { width, height }),"],
  ],
};
