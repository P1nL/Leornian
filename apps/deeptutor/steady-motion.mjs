const sharedEase = [/^(['"]use client['"];?)/, '$1\nimport { shelfEase } from "@/leornian/slide";'];

const removeReadingOffset = (ref, count = 1) => [
  [/^import \{ useReadingMotion \} from "@\/leornian\/ReadingMotion";\n|, useReadingMotion(?= \} from "@\/leornian\/ReadingMotion")/m, ""],
  [new RegExp(`  const ${ref} = useReadingMotion<\\w+>\\([\\s\\S]*?\\);\\n`), ""],
  [new RegExp(` ref=\\{${ref}\\}`, "g"), "", count],
];

export const stableSwitchPatches = {
  "components/sidebar/page-sections.ts": [
    ["import { categoryForPath }", "import { READING_HOME, READING_TOPICS } from '@/lib/learning-routes'\nimport { categoryForPath }"],
    [`export function locatePage(pathname: string, sections: PageSection[]) {
  for (const section of sections) {
    const page = section.pages.find(entry => entry.href === pathname)
    if (page) return { section, page }
  }
  return OWN_HEADER.some(pattern => pattern.test(pathname)) ? null : ownerOf(pathname, sections)
}`, `export function locatePage(pathname: string, sections: PageSection[]) {
  const path = pathname === READING_TOPICS ? READING_HOME : pathname
  for (const section of sections) {
    const page = section.pages.find(entry => entry.href === path)
    if (page) return { section, page, exact: true }
  }
  const owner = OWN_HEADER.some(pattern => pattern.test(path)) ? null : ownerOf(path, sections)
  return owner && { ...owner, exact: false }
}`],
  ],
  "components/sidebar/PageBar.tsx": [
    ["const exact = located.page.href === pathname", "const exact = located.exact"],
  ],
  "tests/page-sections.spec.ts": [
    ["describe('page sections', () => {", `describe('page sections', () => {
  it('uses the same compact page bar for the reading library and its topics tab', () => {
    const pages = sections()
    const home = locatePage('/learning/reading', pages)
    expect(home?.exact).toBe(true)
    expect(locatePage('/learning/reading/topics', pages)).toEqual(home)
    expect(locatePage('/learning/reading/folders/f1', pages)?.exact).toBe(false)
  })
`],
  ],
  "components/reading/workspace/ReadingWorkspace.tsx": removeReadingOffset("canvasMotion"),
  "components/reading/workspace/ReadingActionCards.tsx": removeReadingOffset("resultMotion"),
  "components/reading/TextUnitView.tsx": removeReadingOffset("pageMotion"),
  "components/reading/AnnotationList.tsx": removeReadingOffset("resultsMotion", 2),
  "components/reading/library/MaterialLibrary.tsx": [
    ...removeReadingOffset("resultsMotion"), [/ data-page-layer="controls"/g, "", 2],
  ],
  "components/reading/library/ReadingLibrary.tsx": [
    ...removeReadingOffset("gridMotion"), [' data-page-layer="controls"', ""],
  ],
  "components/reading/PdfDocumentView.tsx": [
    ["import { animateReadingPage, markReadingLocation }", "import { markReadingLocation }"],
    ["      const changed = widthChanged || next.mode !== zoomRef.current.mode;\n", ""],
    ["      if (changed && clientY === undefined) animateReadingPage(scrollRef.current);\n", ""],
  ],
  "components/reading/EpubDocumentView.tsx": [
    [/^ +animateReadingPage\(hostRef\.current\);\n/gm, "", 2],
  ],
  "app/(workspace)/partners/new/page.tsx": [[' data-page-layer="content"', ""]],
  "components/learning/LearningShell.tsx": [[' data-page-layer="content"', ""]],
  "components/learning/NewLearningPage.tsx": [[' data-page-layer="content"', ""]],
  "features/tasks/components/KanbanBoard.tsx": [[' data-page-layer="controls"', ""]],
  "app/globals.css": [
    [".animate-fade-in {\n  animation: dt-content-arrive var(--dt-expand-time) var(--dt-expand-ease);\n}", ""],
    ["@keyframes dt-content-arrive { from { translate: 0 -6px; } }\n", ""],
  ],
  "features/ui-layout/modern/modern.css": [
    [" animation: dt-tray-mark-in var(--dt-popup-time) var(--dt-expand-ease);", ""],
    ["@keyframes dt-tray-mark-in { from { translate: 0 -3px; } }\n", ""],
  ],
};

export const steadyMotionPatches = {
  "components/common/PickerShell.tsx": [
    sharedEase,
    ['type: "spring",', 'type: "tween",'],
    ["duration: reduceMotion ? 0 : originRect ? 0.48 : 0.24,", "duration: reduceMotion ? 0 : originRect ? 0.34 : 0.22,"],
    ["bounce: originRect ? 0.06 : 0,", "ease: shelfEase,"],
    [/scale([XY]): (?:reduceMotion \? 1 : )?0\.98,/g, "scale$1: 1,", 4],
  ],
  "components/chat/home/ComposerResources.tsx": [
    sharedEase,
    ['{ type: "spring", duration: 0.42, bounce: 0.05, velocity: 0 }', '{ type: "tween", duration: 0.32, ease: shelfEase }'],
  ],
  "components/chat/home/ToolbarLabel.tsx": [
    sharedEase,
    ["/** Shared spring for the composer's icon-only selectors. */\n", ""],
    [/type: "spring",\s*duration: 0\.4,\s*bounce: 0\.16,/, 'type: "tween", duration: 0.22, ease: shelfEase,'],
  ],
  "components/chat/home/ComposerTrayMenu.tsx": [
    sharedEase,
    ["y: lift, scale: 0.97", "y: lift"],
    ["                scale: 1,\n", ""],
    ["                scale: reduced ? 1 : 0.985,\n", ""],
    ["duration: reduced ? 0 : 0.18, ease: EASE_OUT", "duration: reduced ? 0 : 0.18, ease: shelfEase"],
  ],
  "components/learning/LearningWays.tsx": [
    sharedEase,
    ["{ type: 'spring', stiffness: 340, damping: 34, mass: 0.9 }", "{ type: 'tween', duration: 0.32, ease: shelfEase }"],
    ["LEARNING_SURFACES.map((surface, index) =>", "LEARNING_SURFACES.map(surface =>"],
    [/<motion.div\s+key=\{surface.kind\}\s+initial=[\s\S]*?inherit an entrance delay\. \*\/\}/, "<div key={surface.kind}>"],
    ["                </motion.div>\n              </motion.div>", "                </motion.div>\n              </div>"],
  ],
  "components/learning/NewLearningPage.tsx": [
    ["import { m, useReducedMotion } from 'framer-motion'\n", ""],
    ["  const reduced = useReducedMotion()\n", ""],
    ['<div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:gap-5">', '<div data-page-layer="content" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:gap-5">'],
    ["surfaces.map((item, index) =>", "surfaces.map(item =>"],
    [/<m.div\s+key=\{item.kind\}[\s\S]*?index \* 0\.04 \}\}\s*>/, "<div key={item.kind}>"],
    ["</m.div>", "</div>"],
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    ['<div className="mb-3 flex items-center justify-between text-xs">', '<div data-page-layer="controls" className="mb-3 flex items-center justify-between text-xs">'],
  ],
  "features/ui-layout/modern/modern.css": [
    ["dt-tray-mark-in 260ms cubic-bezier(0.34, 1.56, 0.64, 1)", "dt-tray-mark-in var(--dt-popup-time) var(--dt-expand-ease)"],
    ["@keyframes dt-tray-mark-in { from { opacity: 0; transform: scale(0.5); } }", "@keyframes dt-tray-mark-in { from { translate: 0 -3px; } }"],
  ],
  "components/space/learning/mastery-theme.css": [
    ["/* The dot lands: overshoots, settles, and flashes a glow on the way. */\n", ""],
    ["mastery-dot-land 620ms cubic-bezier(0.22, 1.4, 0.36, 1)", "mastery-dot-land 480ms var(--dt-expand-ease)"],
    [/@keyframes mastery-dot-land \{[\s\S]*?\n\}/, `@keyframes mastery-dot-land {
  from { box-shadow: 0 0 0 4px color-mix(in srgb, var(--primary) 24%, transparent); }
  to { box-shadow: 0 0 0 0 transparent; }
}`],
  ],
  "app/globals.css": [
    ["animation: fade-in 0.35s ease-out forwards;", "animation: dt-content-arrive var(--dt-expand-time) var(--dt-expand-ease);"],
    ["@keyframes dt-pop-in {", "@keyframes dt-content-arrive { from { translate: 0 -6px; } }\n@keyframes dt-pop-in {"],
    ["transform: translateY(6px) scale(0.985);", "transform: translateY(-6px);"],
    ["transform: translateY(0) scale(1);\n  }\n}\n.animate-pop-in", "transform: translateY(0);\n  }\n}\n.animate-pop-in"],
    ["dt-pop-in 200ms cubic-bezier(0.22, 1, 0.36, 1)", "dt-pop-in var(--dt-popup-time) var(--dt-expand-ease)"],
  ],
};
