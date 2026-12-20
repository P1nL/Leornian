export const readingAndMemoryRefinements = {
  "components/reading/workspace/ReadingWorkspace.tsx": [
    ["grid-rows-[auto_minmax(0,1fr)] overflow-hidden", "grid-rows-[auto_minmax(0,1fr)] overflow-clip"],
  ],
  "features/ui-layout/modern/modern.css": [
    ["margin: 10px 10px 10px 0; overflow: hidden; border-radius: 16px;",
      "margin: 10px 10px 10px 0; height: calc(100% - 20px); overflow: clip; border-radius: 16px;"],
  ],
  "components/reading/reading-actions-context.ts": [
    ["    ?.focus();", "    ?.focus({ preventScroll: true });"],
  ],
  "components/chat/home/ChatComposer.tsx": [
    ["requestAnimationFrame(() => textareaRef.current?.focus());",
      "requestAnimationFrame(() => textareaRef.current?.focus({ preventScroll: true }));"],
  ],
  "components/chat/home/ComposerInput.tsx": [
    ["              el.focus();", "              el.focus({ preventScroll: true });"],
  ],
  "components/reading/AnnotationPopover.tsx": [
    ["import { PlayAudioButton } from '@/components/voice/SpeechButton'\n", ""],
    [/        <div onPointerDown=\{event => event.preventDefault\(\)\}>\n          <PlayAudioButton[\s\S]*?        <\/div>\n/, ""],
  ],
  "tests/reading-toolbar-selection.spec.tsx": [
    ['    expect(await screen.findByRole("combobox", { name: "Target page" })).toBeVisible();',
      '    expect(await screen.findByRole("combobox", { name: "Target page" })).toBeVisible();\n    expect(screen.queryByRole("button", { name: "Read aloud" })).not.toBeInTheDocument();'],
  ],
  "components/memory/MemorySection.tsx": [
    ['<ol className="rounded-xl border border-[var(--border)]">\n          {entities.map', '<ol className="dt-memory-entity-list">\n          {entities.map'],
    [/      <span\n        className=\{`mt-0.5 inline-flex h-5 w-5 shrink-0[\s\S]*?\n      >/, '      <span aria-hidden className="dt-memory-entity-icon">'],
    [/        <ExternalLink className="mt-1 h-3.5 w-3.5 shrink-0[^\n]+\n/, `        <span aria-hidden className="dt-memory-entity-link">
          <ExternalLink className="h-3.5 w-3.5" />
        </span>
`],
    [/  const focusedRing = focused[\s\S]*?\n\n  return \(\n    <li\n      id=\{entityAnchorId\(ref\)\}/,
      "  const rowClass = \"dt-memory-entity-row\";\n\n  return (\n    <li\n      id={entityAnchorId(ref)}\n      data-focused={focused || undefined}"],
    [/        <Tooltip label=\{t\("Open in \{\{label\}\}", \{ label: meta\.label \}\)\} as="div" side="top">[\s\S]*?        <\/Tooltip>/,
      `        <Link href={url} className={rowClass}
          aria-label={\`\${ent.label} · \${t("Open in {{label}}", { label: meta.label })}\`}>
          {inner}
        </Link>`],
  ],
};

const calendar = "features/calendar/components/";
const importWorkbenchStyles = "import '@/leornian/workbench-motion.css'\n";

export const workbenchMotionPatches = {
  [`${calendar}CalendarPage.tsx`]: [
    ["import { useEffect, useMemo, useRef, useState } from 'react'",
      `import { useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence } from 'framer-motion'
import { Expand } from '@/leornian/Expand'
import { useCalendarMotion } from '@/leornian/WorkbenchMotion'`],
    ["import './calendar.css'", "import './calendar.css'\n" + importWorkbenchStyles.trimEnd()],
    ["  const days = Array.from", "  const calendarSurface = useCalendarMotion<HTMLElement>(query.trim() ? 'search' : view, dateKey(first))\n  const days = Array.from"],
    ["      <h2>{heading}</h2>", '      <h2 key={heading} data-workbench-arrive="">{heading}</h2>'],
    ['      {undo && (\n        <div role="status" className="dt-cal-alert">', `      <Expand open={Boolean(undo)}>
        <div role="status" className="dt-cal-alert">`],
    ['            onClick={() =>\n              void act(\n                () => api.restoreEvent(undo),', '            onClick={() =>\n              undo && void act(\n                () => api.restoreEvent(undo),'],
    ['          <button onClick={() => setUndo(null)}>{t(\'Dismiss\')}</button>\n        </div>\n      )}',
      '          <button onClick={() => setUndo(null)}>{t(\'Dismiss\')}</button>\n        </div>\n      </Expand>'],
    ['      <div className="dt-cal-workspace">\n        {rail && (', `      <div className="dt-cal-workspace">
        <div className="dt-cal-rail-track" data-open={rail || undefined} inert={!rail} aria-hidden={!rail || undefined}>`],
    ['        )}\n        <main className="dt-cal-main">', '        </div>\n        <main ref={calendarSurface} className="dt-cal-main">'],
    ['      {panel && (\n        <AnchoredPopover', '      <AnimatePresence>\n      {panel && (\n        <AnchoredPopover key="calendar-panel"'],
    ["          {panel.kind === 'edit' ? (", '          <div key={panel.kind} data-workbench-arrive="">\n          {panel.kind === \'edit\' ? ('],
    ['        </AnchoredPopover>\n      )}', '          </div>\n        </AnchoredPopover>\n      )}\n      </AnimatePresence>'],
  ],
  [`${calendar}AnchoredPopover.tsx`]: [
    ["import { createPortal } from 'react-dom'", `import { createPortal } from 'react-dom'
import { useIsPresent } from 'framer-motion'
import { WorkbenchPopover } from '@/leornian/WorkbenchMotion'`],
    ["  const ref = useRef<HTMLDivElement>(null)", "  const ref = useRef<HTMLDivElement>(null)\n  const present = useIsPresent()"],
    ["    const gap = 8", "    const position = () => {\n      const gap = 8"],
    [/^    (const margin = 12[\s\S]*?node\.style\.visibility = 'visible')\n  \}, \[anchor, width, children\]\)/m,
      (_match, positioning) => `${positioning.split("\n").map((line, index) => index ? `  ${line}` : `      ${line}`).join("\n")}
    }
    position()
    if (!present || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(position)
    observer.observe(node)
    return () => observer.disconnect()
  }, [anchor, width, children, present])`],
    ["  useEffect(() => {\n    const dismiss", "  useEffect(() => {\n    if (!present) return\n    const dismiss"],
    ["    }\n  }, [])", "    }\n  }, [present])"],
    ["    <div\n      ref={ref}", "    <WorkbenchPopover\n      ref={ref}"],
    ["    </div>,\n    document.body", "    </WorkbenchPopover>,\n    document.body"],
  ],
  [`${calendar}MiniMonth.tsx`]: [
    ["import { useState } from 'react'", "import { useState } from 'react'\nimport { useCalendarMotion } from '@/leornian/WorkbenchMotion'"],
    ["  const weeks = monthWeeks(shown, weekStart)", "  const monthSurface = useCalendarMotion<HTMLDivElement>('mini-month', dateKey(shown))\n  const weeks = monthWeeks(shown, weekStart)"],
    ['<span className="dt-cal-mini-title">', '<span key={dateKey(shown)} className="dt-cal-mini-title" data-workbench-arrive="">'],
    ['<div className="dt-cal-mini-grid" role="grid"', '<div ref={monthSurface} className="dt-cal-mini-grid" role="grid"'],
  ],
  [`${calendar}CalendarRail.tsx`]: [
    ["import Tooltip from '@/shared/ui/Tooltip'", "import Tooltip from '@/shared/ui/Tooltip'\nimport { Popup } from '@/leornian/Expand'"],
    ["{checked && <Check size={11} strokeWidth={3} />}", "<Check size={11} strokeWidth={3} />"],
    ['        <form\n          className="dt-cal-calendar-form"', '        <form data-workbench-arrive=""\n          className="dt-cal-calendar-form"'],
    ['    <li ref={rootRef} className="dt-cal-calendar-item">', '    <li ref={rootRef} className="dt-cal-calendar-item" data-workbench-arrive="">'],
    ['      {open && (\n        <div role="menu" aria-label={label} className="dt-popover dt-cal-calendar-menu">', '      <Popup open={open} role="menu" aria-label={label} className="dt-popover dt-cal-calendar-menu">'],
    ['        </div>\n      )}\n    </li>\n  )\n}\n\nfunction NewCalendar', '      </Popup>\n    </li>\n  )\n}\n\nfunction NewCalendar'],
    ['        className="dt-cal-calendar-row dt-cal-add"', '        className="dt-cal-calendar-row dt-cal-add" data-workbench-arrive=""'],
    ['<form className="dt-cal-calendar-form" onSubmit={submit}>', '<form className="dt-cal-calendar-form" data-workbench-arrive="" onSubmit={submit}>'],
  ],
  [`${calendar}EventEditor.tsx`]: [
    ["import { useTranslation }", "import { Expand } from '@/leornian/Expand'\nimport { useTranslation }"],
    ['<div className="dt-cal-when">', '<div key={String(draft.allDay)} className="dt-cal-when" data-workbench-arrive="">'],
    ["            {preset === 'custom' && (", "            <Expand open={preset === 'custom'}>"],
    ["                {rule.freq === 'WEEKLY' && (", "                <Expand open={rule.freq === 'WEEKLY'}>"],
    ['                  </div>\n                )}\n                <div className="dt-cal-repeat-line">', '                  </div>\n                </Expand>\n                <div className="dt-cal-repeat-line">'],
    ['              </div>\n            )}\n          </div>\n        </div>', '              </div>\n            </Expand>\n          </div>\n        </div>'],
    ['className="dt-cal-reminder-chip" key={minutes}', 'className="dt-cal-reminder-chip" key={minutes} data-workbench-arrive=""'],
    ['<span className="dt-cal-reminder-add">', '<span className="dt-cal-reminder-add" data-workbench-arrive="">'],
    [/role="alert" className="dt-cal-editor-error"/g, 'role="alert" className="dt-cal-editor-error" data-workbench-arrive=""', 2],
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    ["import { useRef, useState } from 'react'", `import { useId, useRef, useState } from 'react'
import { AnimatePresence } from 'framer-motion'
import { Expand } from '@/leornian/Expand'
import { TaskCardMotion } from '@/leornian/WorkbenchMotion'
${importWorkbenchStyles.trimEnd()}`],
    ["  const pending = useRef(false)", "  const boardId = useId()\n  const pending = useRef(false)"],
    ["    <FeaturePage>", '    <FeaturePage className="dt-kanban">'],
    ['<div className="flex items-center gap-1">', '<div className="dt-kanban-toolbar flex items-center gap-1">'],
    ['className="bg-transparent"', 'className="dt-kanban-date-filter rounded-md bg-transparent px-2 py-1.5"'],
    ['<Link href="/calendar">', '<Link href="/calendar" className="dt-kanban-calendar-link rounded-md px-2 py-1.5">'],
    ['role="status" className="mb-5 text-sm', 'role="status" data-workbench-arrive="" className="mb-5 text-sm'],
    ['role="alert" className="mb-5 rounded-xl', 'role="alert" data-workbench-arrive="" className="mb-5 rounded-xl'],
    ['              className={`min-h-[12rem]', '              data-task-column=""\n              data-drop={dropTarget === column.id || undefined}\n              className={`min-h-[12rem]'],
    ['className="mt-1.5 h-2 w-2 shrink-0 rounded-full"', 'className="dt-kanban-color mt-1.5 h-2 w-2 shrink-0 rounded-full"'],
    ['<span className="self-start px-1.5', '<span key={count(column.id)} data-workbench-arrive="" className="self-start px-1.5'],
    ['<div className="space-y-2.5">\n                {visible', '<div className="relative flex flex-col gap-2.5">\n                <AnimatePresence initial={false} mode="popLayout">\n                {visible'],
    ['                    <article\n                      key={card.id}', `                    <TaskCardMotion key={card.id} cardId={\`\${boardId}-\${card.id}\`} tracking={dragged !== null}>
                    <article data-task-card="" data-dragging={dragged === card.id || undefined}`],
    ['                      {editing === card.id ? (', '                      <Expand open={editing === card.id}>'],
    ['                        </form>\n                      ) : (\n                        <div className="relative">', '                        </form>\n                      </Expand>\n                      <Expand open={editing !== card.id} className="relative">'],
    ['                        </div>\n                      )}\n                    </article>\n                  ))}', '                      </Expand>\n                    </article>\n                    </TaskCardMotion>\n                  ))}\n                </AnimatePresence>'],
    ['<div className="flex min-h-28', '<div key={String(showArchived)} data-workbench-arrive="" className="flex min-h-28'],
  ],
  "components/tasks/TaskColorPicker.tsx": [
    ["import { useRef, useState, type RefObject } from 'react'", `import { useRef, useState, type RefObject } from 'react'
import { AnimatePresence, useIsPresent } from 'framer-motion'
import { WorkbenchPopover } from '@/leornian/WorkbenchMotion'`],
    ['className="h-2.5 w-2.5 rounded-full ring-2 ring-background"', 'className="dt-kanban-color h-2.5 w-2.5 rounded-full ring-2 ring-background"'],
    ['      {open && (\n        <ColorPanel', '      <AnimatePresence>\n      {open && (\n        <ColorPanel key="task-colors"'],
    ['          triggerRef={triggerRef}\n        />\n      )}', '          triggerRef={triggerRef}\n        />\n      )}\n      </AnimatePresence>'],
    ["  const dialogRef = useModalDialog(onClose, busy, triggerRef)", "  const present = useIsPresent()\n  const dialogRef = useModalDialog(onClose, busy, triggerRef, present)"],
    ["    <div\n      ref={dialogRef}", "    <WorkbenchPopover\n      ref={dialogRef}"],
    ['      data-popup-motion className="absolute', '      className="dt-task-palette absolute'],
    ['className="h-2 w-2 shrink-0 rounded-full"', 'className="dt-kanban-color h-2 w-2 shrink-0 rounded-full"'],
    ['className="h-3.5 w-3.5 rounded-full shadow-', 'className="dt-kanban-color h-3.5 w-3.5 rounded-full shadow-'],
    ['                  {selected && <Check size={13} strokeWidth={2.3} />}', '                  {selected && <Check size={13} strokeWidth={2.3} data-workbench-arrive="" />}'],
    ['        </button>\n      </div>\n    </div>\n  )\n}', '        </button>\n      </div>\n    </WorkbenchPopover>\n  )\n}'],
  ],
  "hooks/useModalDialog.ts": [
    ["  returnFocusRef?: RefObject<HTMLElement | null>,", "  returnFocusRef?: RefObject<HTMLElement | null>,\n  active = true,"],
    ["    if (!dialog) return;", "    if (!active || !dialog) return;"],
    ["  }, [returnFocusRef]);", "  }, [active, returnFocusRef]);"],
  ],
};
