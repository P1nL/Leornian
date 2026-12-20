const insetEntry = classes => [`className="${classes}"`, `className="dt-entry-inset ${classes}"`];

export const dividedEntryPatches = {
  "components/reading/library/ReadingFolder.tsx": [
    ['className="group flex items-center gap-3 rounded-lg px-2 py-2.5 transition hover:bg-[var(--secondary)]"',
      'className="dt-divided-entry group flex items-center gap-3 rounded-lg px-2 py-2.5"'],
    ['                  <MessageSquare\n', '                  <span className="dt-entry-highlight flex items-center gap-3">\n                  <MessageSquare\n'],
    ['                  <span className="shrink-0 text-[11px] text-[var(--muted-foreground)]">\n                    {relativeDate(session.updated_at',
      '                  </span>\n                  <span className="ms-auto shrink-0 text-[11px] text-[var(--muted-foreground)]">\n                    {relativeDate(session.updated_at'],
    ['className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-2.5 text-left transition hover:bg-[var(--secondary)]"\n          >',
      'className="dt-divided-entry flex min-w-0 flex-1 items-center rounded-lg px-2 py-2.5 text-left"\n          >\n            <span className="dt-entry-highlight flex items-center gap-3">'],
    ['            </span>\n          </button>\n        </Tooltip>', '            </span>\n            </span>\n          </button>\n        </Tooltip>'],
  ],
  "components/reading/library/MaterialLibrary.tsx": [
    ['className="dt-entry-inset min-w-0 text-left">', 'className="dt-divided-entry dt-entry-inset min-w-0 text-left">\n          <span className="dt-entry-highlight block">'],
    ['                : secondary}\n            </span>\n          </span>', '                : secondary}\n            </span>\n          </span>\n          </span>'],
  ],
  "components/knowledge/KbUpdateHistory.tsx": [
    ['className="flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition-colors hover:bg-[var(--muted)]/40"\n              >',
      'className="dt-divided-entry flex w-full items-start px-3 py-2.5 text-left"\n              >\n                <span className="dt-entry-highlight flex items-start gap-2.5">'],
    ['                </span>\n              </button>\n\n              {expanded &&', '                </span>\n                </span>\n              </button>\n\n              {expanded &&'],
  ],
};

export const nestedEntrySpacing = {
  "components/reading/library/MaterialLibrary.tsx": [
    insetEntry("min-w-0 text-left"),
  ],
  "components/reading/library/ReadingFolder.tsx": [
    [/gap-3 px-1 py-2\.5 (text-left )?transition hover:bg-\[var\(--secondary\)\]/g,
      "gap-3 rounded-lg px-2 py-2.5 $1transition hover:bg-[var(--secondary)]", 2],
    ['className={`block truncate text-[11px] ${', 'className={`mt-0.5 block truncate text-[11px] ${'],
  ],
  "components/settings/ModelCards.tsx": [
    insetEntry("flex min-w-0 flex-1 items-center gap-3 text-left"),
  ],
  "features/settings/sections/ToolsSettingsSection.tsx": [
    insetEntry("flex min-w-0 flex-1 items-start gap-3 text-left"),
  ],
  "components/mcp/McpServerRow.tsx": [
    insetEntry("flex min-w-0 flex-1 items-start gap-3 text-left"),
  ],
  "components/chat/MyAgentsPicker.tsx": [
    insetEntry("flex min-w-0 flex-1 items-center gap-2 text-left"),
  ],
  "components/space/ScopePicker.tsx": [
    insetEntry("flex min-w-0 flex-1 items-center gap-2 text-left"),
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    ['className="block w-full text-left"', 'className="dt-entry-inset block text-left"'],
  ],
};

export const interfacePatches = {
  "app/layout.tsx": [
    ['import "@/leornian/expansion-motion.css";', 'import "@/leornian/expansion-motion.css";\nimport "@/leornian/entry-spacing.css";'],
  ],
  "components/common/AssistantResponse.tsx": [
    [/^("use client";\n)/m, '$1\nimport { CONVERSATION_BODY_SIZE } from "@/leornian/conversation-typography";\n'],
    ["learningTextSize={16}", "learningTextSize={CONVERSATION_BODY_SIZE}"],
  ],
  "components/chat/home/SessionViewerPanel.tsx": [
    ['className="flex min-w-0 flex-1 items-center gap-0.5 overflow-x-auto', 'className="dt-entry-options flex min-w-0 flex-1 items-center overflow-x-auto'],
  ],
  "components/knowledge/KbDocumentList.tsx": [
    ['className="flex w-full flex-1 flex-col items-center gap-0.5', 'className="dt-entry-options flex w-full flex-1 flex-col items-center'],
    ['className="flex shrink-0 items-center gap-0.5 pr-0.5"', 'className="dt-entry-options flex shrink-0 items-center pr-0.5"'],
  ],
  "components/memory/MemoryWorkbench.tsx": [
    ['className="flex items-center gap-0.5 rounded-full', 'className="dt-entry-options flex items-center rounded-full'],
  ],
  "components/memory/MemoryL1Workbench.tsx": [
    ['className="flex items-center gap-0.5 rounded-full', 'className="dt-entry-options flex items-center rounded-full'],
  ],
  "components/partners/ToolPicker.tsx": [
    [/grid grid-cols-1 gap-0\.5 sm:grid-cols-2/g, 'dt-entry-options grid grid-cols-1 sm:grid-cols-2', 3],
  ],
  "components/settings/SettingsNav.tsx": [
    ['<div className="space-y-0.5">', '<div className="dt-entry-stack">'],
  ],
  "components/sidebar/ResourcesNavigation.tsx": [
    ['        {rows}\n      </Section>', '        <div className="dt-entry-stack">{rows}</div>\n      </Section>'],
    ['className="dt-navigation-section">', 'className="dt-navigation-section dt-entry-stack">'],
  ],
  "components/sessions/OrganizedSessionList.tsx": [
    ['import { Expand }', 'import { Expand, Popup }'],
    ["import { useEffect, useMemo, useRef, useState }", "import { useEffect, useMemo, useRef, useState, type ReactNode }"],
    ["  isReadOnly?: (session: SessionSummary) => boolean;",
      "  rowMenu?: (session: SessionSummary, actions: { rename: () => void; close: () => void }) => ReactNode;"],
    ["  isReadOnly,", "  rowMenu,"],
    ['useState<FloatingMenuPosition | null>(', 'useState<(FloatingMenuPosition & { sessionId: string }) | null>('],
    ['    const closeMenu = () => {\n      setOpenMenuId(null);\n      setMenuPosition(null);\n    };', '    const closeMenu = () => setOpenMenuId(null);'],
    ['      if (event.key === "Escape") closeMenu();',
      '      if (event.key === "Escape") {\n        closeMenu();\n        menuAnchorRef.current?.focus({ preventScroll: true });\n      }'],
    ['    if (next) await onRename(editingId, next);\n    setEditingId(null);\n    setDraftTitle("");',
      '    setEditingId(null);\n    setDraftTitle("");\n    if (next && next !== sessions.find(row => row.session_id === editingId)?.title) await onRename(editingId, next);'],
    ['    const menuOpen = openMenuId === session.session_id;',
      `    const menuOpen = openMenuId === session.session_id;
    const close = () => setOpenMenuId(null);
    const rename = () => {
      setDraftTitle(session.title);
      setEditingId(session.session_id);
    };`],
    ['<div key={session.session_id} className="relative">', '<div key={session.session_id} className="dt-session-row relative">'],
    ['            if (event.key === "Enter" || event.key === " ") {',
      '            if (event.target === event.currentTarget && (event.key === "Enter" || event.key === " ")) {'],
    [/          \{isReadOnly\?\.\(session\) \? \([\s\S]*?          \) : timeline \|\| times \? \(/, "          {timeline || times ? ("],
    [/\n +setMenuPosition\(null\);/g, "", 5],
    [/setMenuPosition\(\n +placeMenu\(\n +event.currentTarget.getBoundingClientRect\(\),\n +SESSION_MENU_WIDTH,\n +\),\n +\);/g,
      `setMenuPosition({
                    ...placeMenu(event.currentTarget.getBoundingClientRect(), SESSION_MENU_WIDTH),
                    sessionId: session.session_id,
                  });`, 2],
    [/className=\{`(absolute right-0|rounded p-1 hover:bg-\[var\(--muted\)\])/, 'className={`dt-session-row-actions $1', 2],
    ['        {menuOpen && menuPosition && typeof document !== "undefined"',
      '        {menuPosition?.sessionId === session.session_id && typeof document !== "undefined"'],
    ['              <div\n                ref={menuRootRef}', `              <Popup open={menuOpen} enterFrom={menuPosition.openUpward ? "up" : "down"}
                ref={menuRootRef}`],
    ['                className={SESSION_MENU_SURFACE}', '                className={`${SESSION_MENU_SURFACE} dt-session-row-menu`}'],
    ['                <SessionActionsMenuItems', '                {rowMenu?.(session, { close, rename }) ?? <SessionActionsMenuItems'],
    ['                  onRename={() => {\n                    setDraftTitle(session.title);\n                    setEditingId(session.session_id);\n                  }}',
      '                  onRename={rename}'],
    ['                  onDone={() => {\n                    setOpenMenuId(null);\n                  }}', '                  onDone={close}'],
    ['                />\n              </div>,\n              document.body,', '                />}\n              </Popup>,\n              document.body,'],
  ],
  "components/sessions/SessionActionsMenu.tsx": [
    ['<div className="px-2 py-1 text-[10px]', '<div className="dt-session-menu-caption px-2 py-1 text-[10px]'],
    ['          <div>\n            {workspaces', '          <div className="dt-menu-choices">\n            {workspaces'],
  ],
  "tests/e2e/learning-display.audit.ts": [
    ["expect(user).toHaveCSS('font-size', '21px')", "expect(user).toHaveCSS('font-size', '24px')"],
    ["expect(compactUser).toHaveCSS('font-size', '12.6px')", "expect(compactUser).toHaveCSS('font-size', '14.4px')"],
    ["expect(compactUser).toHaveCSS('line-height', '18.9px')", "expect(compactUser).toHaveCSS('line-height', '21.6px')"],
    ["wrapped.tops[i - 1] - 18.9", "wrapped.tops[i - 1] - 21.6"],
  ],
  "tests/workspace-session-menu.spec.tsx": [
    ['it(\'allows removing an archived binding',
      `it('supports custom actions on study rows without offering chat-only mutations', async () => {
  const onRename = vi.fn()
  const onSelect = vi.fn()
  const row: SessionSummary = { ...session, session_id: 'course:lesson', title: 'Study lesson', preferences: { workspace_mode: 'mastery_path' } }
  render(<OrganizedSessionList sessions={[row]} activeSessionId={null}
    onSelect={onSelect} onRename={onRename} onDelete={vi.fn()} onOrganize={vi.fn()}
    rowMenu={(_, { close, rename }) => <button type="button" role="menuitem" onClick={() => { close(); rename() }}>
      Rename study
    </button>} />)
  fireEvent.click(screen.getByRole('button', { name: 'Conversation actions' }))
  expect(screen.queryByRole('menuitem', { name: 'Delete chat' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('menuitem', { name: 'Rename study' }))
  const input = screen.getByRole('textbox')
  fireEvent.change(input, { target: { value: 'Updated lesson' } })
  await act(async () => { fireEvent.keyDown(input, { key: 'Enter' }) })
  expect(onRename).toHaveBeenCalledExactlyOnceWith('course:lesson', 'Updated lesson')
  expect(onSelect).not.toHaveBeenCalled()
})

it('allows removing an archived binding`],
  ],
};
