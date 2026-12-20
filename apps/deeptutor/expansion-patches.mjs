const expandImport = names => [
  /(['"]use client['"];?\n)/,
  `$1\nimport { ${names} } from "@/leornian/Expand";\n`,
];

const reveal = anchor => [anchor, anchor.replace('className="', 'className="dt-expand-in ')];
const bubble = anchor => [anchor, anchor.replace("<div", "<div data-popup-motion")];

export const expansionPatches = {
  "app/layout.tsx": [
    ['import "@/leornian/fonts.css";', 'import "@/leornian/fonts.css";\nimport "@/leornian/expansion-motion.css";'],
  ],
  "components/activity/ActivityFold.tsx": [
    expandImport("Expand"),
    [/  return \(\n    <div\n      className=\{`grid transition-\[grid-template-rows,opacity\][\s\S]*?\n  \);/,
      "  return <Expand open={open} className={className}>{children}</Expand>;"],
  ],
  "components/activity/ActivityRow.tsx": [
    expandImport("Expand"),
    ["      {open ? (\n        <StickyScroll", "      {expandable && <Expand open={!!open}>\n        <StickyScroll"],
    ['className="dt-detail-in ml-[7px]', 'className="ml-[7px]'],
    ["        </StickyScroll>\n      ) : null}", "        </StickyScroll>\n      </Expand>}"],
  ],
  "components/chat/home/AskUserOptions.tsx": [
    reveal('{!collapsed && (\n        <div className="space-y-2">'),
  ],
  "components/chat/home/ContextReferenceTree.tsx": [
    expandImport("Expand"),
    ["  const showRows = !collapsible || expanded;\n", ""],
    ["  const rows = showRows\n    ? items.map((item) => {", "  const renderRows = () => items.map((item) => {"],
    ["      })\n    : null;", "      });"],
    ["  const summary = collapsible ? (", `  const content = collapsible ? <Expand open={expanded}>{renderRows}</Expand> : renderRows();
  const summary = collapsible ? (`],
    ["          {rows}\n          {summary}", "          {content}\n          {summary}"],
    ["          {summary}\n          {rows}", "          {summary}\n          {content}"],
  ],
  "components/chat/home/PartnerDraftCard.tsx": [
    reveal('{editing ? (\n            <div className="mt-3 space-y-2.5">'),
    reveal('{showSoul ? (\n                <pre className="mt-2 max-h-64 '),
  ],
  "components/chat/home/SelectedResources.tsx": [
    reveal('{editFiles && (\n        <div className="mt-1.5">'),
  ],
  "components/chat/BookReferencePicker.tsx": [
    reveal('{showPageRows && (\n                        <div className="divide-y divide-[var(--border)]">'),
  ],
  "components/chat/MyAgentsPicker.tsx": [
    reveal('{isOpen && (\n                        <div className="divide-y divide-[var(--border)]">'),
  ],
  "components/common/McpToolGroups.tsx": [
    expandImport("Expand"),
    ['            {open && (\n              <div className={`pl-4 ${rowsClassName ?? "space-y-1.5"}`}>',
      '            <Expand open={open} className={`pl-4 ${rowsClassName ?? "space-y-1.5"}`}>'],
    ["              </div>\n            )}\n          </div>", "            </Expand>\n          </div>"],
  ],
  "components/files/OutputFileActions.tsx": [
    reveal('{open ? (\n        <div className="mt-2 space-y-2 rounded-lg border border-[var(--border)] p-3">'),
  ],
  "components/knowledge/KbDocumentList.tsx": [
    expandImport("Expand"),
    ["          {open && node.children.length > 0 && (", "          {node.children.length > 0 && <Expand open={open}>"],
    ["            </ul>\n          )}\n        </li>", "            </ul>\n          </Expand>}\n        </li>"],
    reveal('{newFolderOpen && (\n        <div className="flex items-center gap-1 px-2.5 pb-1.5">'),
  ],
  "components/knowledge/KbUpdateHistory.tsx": [
    reveal('{expanded && (\n                <div className="border-t border-[var(--border)] bg-[var(--muted)]/30 px-3 py-2">'),
  ],
  "components/knowledge/KbGitHubSourcesSection.tsx": [
    reveal('{showForm && (\n        <div className="space-y-3 rounded-lg border '),
  ],
  "components/knowledge/KbWebSourcesSection.tsx": [
    reveal('{showForm && (\n        <div className="space-y-3 rounded-lg border '),
  ],
  "components/layout/LocationCrumbs.tsx": [
    expandImport("Popup"),
    [/{open && \(\n(\s*)<div role="menu" aria-label=\{(section\.label|menuLabel)\} className="(dt-popover dt-crumb-panel[^"]*)">([\s\S]*?)\n\1<\/div>\n\s*\)}/g,
      '<Popup open={open} role="menu" aria-label={$2} className="$3">$4\n$1</Popup>', 2],
  ],
  "components/mcp/McpToolList.tsx": [
    reveal('<div className="border-t border-[var(--border)]/40 bg-[var(--background)]/40 px-5 py-4">'),
  ],
  "components/mcp/McpAdminRegistry.tsx": [
    reveal('{open && (\n        <div className="space-y-4 border-t '),
  ],
  "components/memory/MemoryArchivedBanner.tsx": [
    reveal('{expanded && (\n        <div className="relative border-t border-[var(--border)] px-4 py-3 pr-10 text-[var(--muted-foreground)]">'),
  ],
  "components/memory/MemoryRunPanel.tsx": [
    reveal('{open && (\n        <pre className="mt-1 max-h-60 overflow-y-auto whitespace-pre-wrap break-words rounded bg-[var(--muted)]/40 px-2 py-1.5 font-mono text-[10.5px] text-[var(--foreground)]">'),
    ['<div className="absolute right-0 top-full z-30 mt-1', '<div data-popup-motion className="absolute right-0 top-full z-30 mt-1'],
  ],
  "components/notebook/NotebookRecordRow.tsx": [
    ['className="dt-fav-record-body animate-pop-in"', 'className="dt-fav-record-body dt-expand-in"'],
  ],
  "components/notebook/NotebookSelector.tsx": [
    reveal('{isExpanded && (\n                    <div className="border-t border-[var(--border)] bg-[var(--background)]/30 px-3 pb-3 pt-2">'),
  ],
  "components/partners/PartnerConfigure.tsx": [
    reveal('{showAssetPicker && (\n            <div className="mb-4 rounded-xl'),
  ],
  "components/partners/PartnerModelSelect.tsx": [
    bubble('<div className="absolute left-0 right-0 z-30 mt-1 max-h-[300px]'),
  ],
  "components/partners/SoulPicker.tsx": [
    reveal('{showEditor && (\n        <div className="space-y-2">'),
  ],
  "components/partners/group/GroupRound.tsx": [
    reveal('{open ? (\n        <div className="mt-2 border-l '),
  ],
  "components/partners/group/GroupSessionPicker.tsx": [
    bubble('<div className="absolute right-0 z-40 mt-1.5 w-[290px]'),
  ],
  "components/partners/group/InvocationCard.tsx": [
    reveal('{showQuestion ? (\n        <p className="mt-1.5 whitespace-pre-wrap'),
  ],
  "components/reading/AnnotationPopover.tsx": [
    reveal('{overflowOpen && overflowAi.length > 0 && (\n        <div className="mt-1 grid'),
    reveal('{noteOpen && (\n        <div className="mt-1.5 border-t'),
  ],
  "components/reading/ReaderPane.tsx": [
    bubble("<div\n          ref={historyPanelRef}"),
  ],
  "components/reading/library/AddMaterialsDialog.tsx": [
    expandImport("Expand"),
    ["{showPicker && (\n            <LibraryPicker onPick={pickLibrary} selectedIds={selectedLibraryIds} />\n          )}",
      "<Expand open={showPicker}>\n            <LibraryPicker onPick={pickLibrary} selectedIds={selectedLibraryIds} />\n          </Expand>"],
  ],
  "components/reading/workspace/SourceNavigator.tsx": [
    expandImport("Expand"),
    ['                      {expanded && (\n                        <div className="ml-2 mt-0.5', '                      {expanded && (\n                        <div className="dt-expand-in ml-2 mt-0.5'],
    [/(\{node.children.length > 0) && !collapsed && \(\n(\s*<WorkspaceOutlineBranch[\s\S]*?\/>)\n\s*\)}/,
      '$1 && <Expand open={!collapsed}>\n$2\n            </Expand>}'],
  ],
  "components/reading/workspace/ReadingCompanion.tsx": [
    ['<div className="absolute right-2 top-2 w-60', '<div data-popup-motion className="absolute right-2 top-2 w-60'],
  ],
  "components/reading/workspace/MediaReadingStage.tsx": [
    reveal('{noteEditorOpen && (\n              <div className="bg-[var(--muted)]/40 p-3">'),
  ],
  "components/reading/library/MaterialLibrary.tsx": [
    ['<div className="absolute right-1 top-[calc(100%-8px)]', '<div data-popup-motion className="absolute right-1 top-[calc(100%-8px)]'],
  ],
  "components/sessions/OrganizedSessionList.tsx": [
    expandImport("Expand"),
    ["        {expanded ? children.map((row) => renderRow(row, true)) : null}",
      "        {children.length > 0 && <Expand open={expanded}>{() => children.map((row) => renderRow(row, true))}</Expand>}"],
    ['        {collapsed ? null : (\n          <div className={recent ? "" : "ml-1.5 border-l border-[var(--border)]/40 pl-1"}>',
      '        <Expand open={!collapsed} className={recent ? "" : "ml-1.5 border-l border-[var(--border)]/40 pl-1"}>'],
    ['                {t("Show more")}\n              </button>\n            )}\n          </div>\n        )}',
      '                {t("Show more")}\n              </button>\n            )}\n        </Expand>'],
  ],
  "components/settings/VoiceDiscoveryField.tsx": [
    reveal(`{manual && (\n        <label className="block space-y-1.5 text-xs font-medium">`),
  ],
  "components/settings/ConnectionsEditor.tsx": [
    reveal('{editing && (\n        <div className="grid gap-3 border-t '),
  ],
  "components/sidebar/LearningNavigation.tsx": [
    reveal('{expanded && (\n        <div className="dt-record-children">'),
  ],
  "components/space/ScopePicker.tsx": [
    reveal('{isOpen && (\n                <ul className="divide-y divide-[var(--border)]/40 border-t border-[var(--border)]/40">'),
  ],
  "components/space/SkillsSection.tsx": [
    reveal('{tagManagerOpen && (\n          <div className="border-t '),
  ],
  "components/space/learning/LearningBoard.tsx": [
    reveal('{open && (\n                      <div className="mt-2 rounded-lg '),
  ],
  "components/space/learning/ReviewTrail.tsx": [
    reveal('{editorOpen && (\n        <div className="max-h-36 shrink-0 '),
  ],
  "components/space/learning/TopicWizardSteps.tsx": [
    reveal('{isOpen && (\n                  <div className="border-t border-[var(--border)] '),
  ],
  "components/space/question-bank/CategoryMenu.tsx": [
    ["{open && (\n        <div\n          className={`absolute z-30 w-60",
      '{open && (\n        <div data-popup-motion={direction === "up" ? "up" : "down"}\n          className={`absolute z-30 w-60'],
  ],
  "components/tasks/TaskColorPicker.tsx": [
    ['className="absolute left-0 top-full z-50 mt-2 w-[min(320px,calc(100vw-48px))]', 'data-popup-motion className="absolute left-0 top-full z-50 mt-2 w-[min(320px,calc(100vw-48px))]'],
  ],
  "features/chat/components/SelectionActions.tsx": [
    ['className="flex items-stretch overflow-hidden rounded-xl bg-[var(--foreground)]', 'data-popup-motion="up" className="flex items-stretch overflow-hidden rounded-xl bg-[var(--foreground)]'],
  ],
  "features/chat/messages/UsageFooter.tsx": [
    expandImport("Popup"),
    ["      {popupDocument &&\n        createPortal(\n          <div", "      {portalDocument &&\n        createPortal(\n          <Popup open={open} enterFrom={position.from}"],
    ["  const open = popupDocument !== null", `  const open = popupDocument !== null
  const lastDocument = useRef<Document>(null)
  useLayoutEffect(() => { if (popupDocument) lastDocument.current = popupDocument }, [popupDocument])
  const portalDocument = popupDocument ?? lastDocument.current`],
    ["style={position}", "style={{ top: position.top, left: position.left }}"],
    ['const box = panel.current?.getBoundingClientRect()', 'const box = panel.current'],
    [/box\.height/g, "box.offsetHeight", 2],
    [/box\.width/g, "box.offsetWidth", 2],
    ['        left: Math.max(12, Math.min(rect.right - box.offsetWidth', '        from: above >= 12 ? "up" : "down",\n        left: Math.max(12, Math.min(rect.right - box.offsetWidth'],
    ['useState({ top: 0, left: 0 })',
      'useState<{ top: number; left: number; from: "up" | "down" }>({ top: 0, left: 0, from: "up" })'],
    ['          </div>,\n          popupDocument.body', '          </Popup>,\n          portalDocument.body'],
  ],
  "features/chat/messages/MessageThreadMarker.tsx": [
    ["<div\n              ref={popoverRef}", '<div data-popup-motion={position.bottom !== undefined ? "up" : "down"}\n              ref={popoverRef}'],
  ],
  "features/knowledge/components/engines/EngineDetail.tsx": [
    reveal('{open && (\n        <div className="mt-3 space-y-3 rounded-2xl border border-[var(--border)] p-4">'),
  ],
  "features/notes/components/NoteFavoriteBlock.tsx": [
    ['className={`dt-note-favorite-body', 'className={`dt-expand-in dt-note-favorite-body'],
  ],
  "features/notes/components/NoteFavoritesPicker.tsx": [
    reveal('{open && (\n                      <div className="dt-fav-preview">'),
  ],
  "features/notes/components/NoteLearningContent.tsx": [
    reveal('{formOpen && (\n        <div className="dt-note-generation-form">'),
  ],
  "features/notes/components/NotePageTree.tsx": [
    expandImport("Expand"),
    ["              {expanded && rows(page.id, depth + 1, new Set([...ancestors, page.id]))}",
      "              {hasChildren && <Expand open={expanded}>{() => rows(page.id, depth + 1, new Set([...ancestors, page.id]))}</Expand>}"],
  ],
  "features/settings/sections/ToolsSettingsSection.tsx": [
    expandImport("Expand"),
    ['                        {isOpen && (\n                          <div className="space-y-4 border-t border-[var(--border)]/40 bg-[var(--background)]/40 px-5 py-4 text-[12.5px] leading-relaxed">',
      '                        <Expand open={isOpen} className="space-y-4 border-t border-[var(--border)]/40 bg-[var(--background)]/40 px-5 py-4 text-[12.5px] leading-relaxed">'],
    [/(<Expand open=\{isOpen\}[\s\S]*?)\n                          <\/div>\n                        \)}/, '$1\n                        </Expand>'],
  ],
  "features/settings/sections/WorkspaceSettingsSection.tsx": [
    [/<form className=\{`\$\{subPanelClass\} (mt-3 space-y-3 p-4|my-4 space-y-3 p-4 sm:p-5)`\}/g,
      '<form className={`dt-expand-in ${subPanelClass} $1`}', 4],
  ],
  "shared/ui/useMenuPopover.ts": [
    [`'[role="menuitem"][aria-current="page"], [role="menuitem"]'`, `'[role="menuitem"][aria-current="page"]:not([inert] *), [role="menuitem"]:not([inert] *)'`],
    [`querySelectorAll<HTMLElement>('[role="menuitem"]')`, `querySelectorAll<HTMLElement>('[role="menuitem"]:not([inert] *)')`],
  ],
};
