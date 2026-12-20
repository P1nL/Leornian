const notes = "features/notes/components/";
const popupImport = ["'use client'\n", "'use client'\n\nimport { Popup } from '@/leornian/Expand'\n"];
const expandImport = ["'use client'\n", "'use client'\n\nimport { Expand } from '@/leornian/Expand'\n"];

export const noteAndMemoryMotionPatches = {
  "app/(workspace)/co-writer/page.tsx": [
    ['"use client";', '"use client";\n\nimport { Popup } from "@/leornian/Expand";\nimport "@/leornian/note-motion.css";'],
    ['        {open && (\n          <div className="dt-popover dt-notes-card-popover" role="menu">', '        <Popup open={open} className="dt-popover dt-notes-card-popover" role="menu">'],
    ['          </div>\n        )}\n      </div>\n    </article>', '        </Popup>\n      </div>\n    </article>'],
    ['<p className="dt-notes-confirm">', '<p className="dt-notes-confirm" data-note-arrive="">'],
    ["    <FeaturePage>", '    <FeaturePage className="dt-notes-library">'],
  ],
  [`${notes}NoteWorkspace.tsx`]: [
    popupImport,
    ["import './note-workspace.css'", "import './note-workspace.css'\nimport '@/leornian/note-motion.css'"],
    ["    el.scrollIntoView({ block: 'center', behavior: 'smooth' })\n    if (flash)", `    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ block: 'center', behavior: still ? 'instant' : 'smooth' })
    if (flash && !still)`],
    ['          {tree && (\n            <NotePageTree', '          <Popup open={tree} className="dt-note-tree-panel">\n            <NotePageTree'],
    ['          )}\n          <main className="dt-note-main"', '          </Popup>\n          <main className="dt-note-main"'],
    ['<div className="dt-note-document">', '<div key={docId} className="dt-note-document" data-note-arrive="">'],
    ['          {threads.open && owner && Companion && (\n            <div ref={slot} className="dt-note-companion-slot">', `          <div className="dt-note-companion-track" data-companion-open={Boolean(threads.open && owner && Companion)}>
            {threads.open && owner && Companion && (
            <div ref={slot} className="dt-note-companion-slot">`],
    ['            </div>\n          )}\n        </div>\n        {sources', '            </div>\n            )}\n          </div>\n        </div>\n        {sources'],
    ['        {sources && (\n          <SourcePicker', '        {sources !== null && (\n          <SourcePicker open={sources}'],
    ['        {favorites && (\n          <FavoritesPicker', '        {favorites !== null && (\n          <FavoritesPicker open={favorites}'],
    ["  const [sources, setSources] = useState(false)\n  const [favorites, setFavorites] = useState(false)", `  const [sources, setSources] = useState<boolean | null>(null)
  const [favorites, setFavorites] = useState<boolean | null>(null)`],
    ["<SourcePicker open={sources}\n            onClose", "<SourcePicker open={sources} onExited={() => setSources(current => current ? true : null)}\n            onClose"],
    ["<FavoritesPicker open={favorites}\n            onSynthesize", "<FavoritesPicker open={favorites} onExited={() => setFavorites(current => current ? true : null)}\n            onSynthesize"],
  ],
  "components/common/PickerShell.tsx": [
    ["  onClose: () => void;\n  children:", "  onClose: () => void;\n  onExited?: () => void;\n  children:"],
    ["  onClose,\n  children,", "  onClose,\n  onExited,\n  children,"],
    ["    <AnimatePresence>", "    <AnimatePresence onExitComplete={onExited}>"],
  ],
  [`${notes}NoteTopBar.tsx`]: [
    popupImport,
    ['        {t(status)}', '        <span key={status} data-note-arrive="">{t(status)}</span>'],
    ['        {open && page && (\n          <div className="dt-popover dt-note-page-menu" role="menu">\n            {moving ? (\n              <>',
      '        {page && <Popup open={open} className="dt-popover dt-note-page-menu" role="menu">\n            {moving ? (\n              <div data-note-arrive="">'],
    ['                </div>\n              </>\n            ) : (\n              <>', '                </div>\n              </div>\n            ) : (\n              <div data-note-arrive="">'],
    ['              </>\n            )}\n          </div>\n        )}', '              </div>\n            )}\n        </Popup>}'],
  ],
  [`${notes}NotePageHead.tsx`]: [
    popupImport,
    ['{open && <div className="dt-popover dt-note-picker">{children}</div>}', '<Popup open={open} className="dt-popover dt-note-picker">{children}</Popup>'],
    ['className="dt-note-cover" style={{ background: page.cover }}', 'key={page.cover} className="dt-note-cover" data-note-arrive="" style={{ background: page.cover }}'],
    ['              className="dt-note-page-icon"', '              key={page.icon} data-note-arrive="" className="dt-note-page-icon"'],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    popupImport,
    ['      {open && (\n        <div\n          className="dt-popover dt-note-thread-list"', '      <Popup open={open}\n          className="dt-popover dt-note-thread-list"'],
    ['        </div>\n      )}\n    </div>\n  )\n}', '      </Popup>\n    </div>\n  )\n}'],
    ['          {menuOpen && (\n            <div className="dt-popover dt-note-kind-menu is-up" role="menu">', '          <Popup open={menuOpen} enterFrom="up" className="dt-popover dt-note-kind-menu is-up" role="menu">'],
    ['            </div>\n          )}\n        </div>\n        <span className="flex-1" />', '          </Popup>\n        </div>\n        <span className="flex-1" />'],
  ],
  [`${notes}NoteLearningContent.tsx`]: [
    popupImport,
    ['      {open && (\n        <div className="dt-popover dt-note-kind-menu" role="menu">', '      <Popup open={open} className="dt-popover dt-note-kind-menu" role="menu">'],
    ['          ))}\n        </div>\n      )}\n    </div>\n  )\n}', '          ))}\n      </Popup>\n    </div>\n  )\n}'],
  ],
  [`${notes}NoteEditor.tsx`]: [
    popupImport,
    ['      {open && (\n        <div\n          className="dt-note-menu"', '      <Popup open={open}\n          className="dt-note-menu"'],
    ['            ))}\n        </div>\n      )}\n    </div>\n  )\n}\n\nexport default function NoteEditor', '            ))}\n      </Popup>\n    </div>\n  )\n}\n\nexport default function NoteEditor'],
    ["        {panel === 'ai' && (\n          <div className=\"dt-note-toolbar-panel\" role=\"menu\">", "        <Popup open={panel === 'ai'} className=\"dt-note-toolbar-panel\" role=\"menu\">"],
    ["          </div>\n        )}\n        {panel === 'color' && (\n          <div className=\"dt-note-toolbar-panel is-colors\" role=\"menu\">", "        </Popup>\n        <Popup open={panel === 'color'} className=\"dt-note-toolbar-panel is-colors\" role=\"menu\">"],
    ["          </div>\n        )}\n        {panel === 'link' && (", "        </Popup>\n        {panel === 'link' && ("],
  ],
  [`${notes}NoteThreadMarkers.tsx`]: [
    popupImport,
    ["      {hover &&\n        interactive &&", "      {interactive &&"],
    ["          <ThreadPreview\n            anchor", "          <ThreadPreview\n            open={hover}\n            anchor"],
    ["function ThreadPreview({\n  anchor,", "function ThreadPreview({\n  open,\n  anchor,"],
    ["}: {\n  anchor: HTMLElement", "}: {\n  open: boolean\n  anchor: HTMLElement"],
    ['    <div\n      className="dt-popover dt-note-thread-preview"', '    <Popup open={open} enterFrom={flip ? "up" : "down"}\n      className="dt-popover dt-note-thread-preview"'],
    ['      ))}\n    </div>\n  )\n}\n\nexport function stateLabel', '      ))}\n    </Popup>\n  )\n}\n\nexport function stateLabel'],
  ],
  [`${notes}NoteSourcePicker.tsx`]: [
    ["export default function NoteSourcePicker({\n  onClose,", "export default function NoteSourcePicker({\n  open = true,\n  onExited,\n  onClose,"],
    ["  onClose: () => void", "  open?: boolean\n  onExited?: () => void\n  onClose: () => void"],
    ['<PickerShell open onClose={onClose}', '<PickerShell open={open} onExited={onExited} onClose={onClose}'],
    ['<div className="w-[min(540px,90vw)]', '<div className="dt-note-source-picker w-[min(540px,90vw)]'],
  ],
  [`${notes}NoteFavoritesPicker.tsx`]: [
    expandImport,
    ["export default function NoteFavoritesPicker({\n  onClose,", "export default function NoteFavoritesPicker({\n  open: pickerOpen = true,\n  onExited,\n  onClose,"],
    ["  onClose: () => void", "  open?: boolean\n  onExited?: () => void\n  onClose: () => void"],
    ['<PickerShell open onClose={onClose}', '<PickerShell open={pickerOpen} onExited={onExited} onClose={onClose}'],
    ['                    {open && (\n                      <div className="dt-expand-in dt-fav-preview">', '                    <Expand open={open} className="dt-fav-preview">'],
    ['                      </div>\n                    )}\n                  </li>', '                    </Expand>\n                  </li>'],
  ],
  [`${notes}NoteFavoriteBlock.tsx`]: [
    expandImport,
    ['      {expanded && (\n        <div', '      <Expand open={expanded}>\n        <div'],
    ['className={`dt-expand-in dt-note-favorite-body', 'className={`dt-note-favorite-body'],
    ['        </div>\n      )}\n      {expanded && overflows && (\n        <button', '        </div>\n      </Expand>\n      <Expand open={expanded && overflows}>\n        <button'],
    ['        </button>\n      )}\n    </div>', '        </button>\n      </Expand>\n    </div>'],
  ],
  [`${notes}NoteReview.tsx`]: [
    expandImport,
    ['<div className="dt-notes-review-card">', '<div key={card.block_id + card.front} className="dt-notes-review-card" data-note-arrive="">'],
    ['{revealed && <p className="is-back">{card.back}</p>}', '<Expand open={revealed}><p className="is-back">{card.back}</p></Expand>'],
    ['<div className="dt-notes-review-actions">', '<div key={String(revealed)} className="dt-notes-review-actions" data-note-arrive="">'],
  ],
  [`${notes}NoteTaskView.tsx`]: [
    ['      {view === \'board\' ? (', '      <div key={view} data-note-arrive="">\n      {view === \'board\' ? ('],
    ['      )}\n      {!visible.length', '      )}\n      </div>\n      {!visible.length'],
  ],
  "app/(utility)/memory/layout.tsx": [
    ['export default function MemoryLayout', 'import "@/leornian/memory-hover.css";\n\nexport default function MemoryLayout'],
    ['<main className="flex', '<main className="dt-memory flex'],
  ],
  "components/memory/MemoryHub.tsx": [
    [/className="group (relative block|flex flex-col gap-4) ([^"\n]+) transition hover:-translate-y-\[1px\] hover:border-\[var\(--primary\)\]\/40 hover:shadow-sm"/g, 'className="dt-memory-card group $1 $2"', 2],
    [' transition group-hover:translate-x-0.5 md:block', ' md:block'],
    ['className="mt-auto inline-flex items-center gap-1 text-[12px] font-medium text-[var(--primary)] opacity-0 transition group-hover:opacity-100"', 'className="dt-memory-card-more mt-auto inline-flex items-center gap-1 text-[12px] font-medium text-[var(--primary)] opacity-0"'],
  ],
  "components/memory/MemorySection.tsx": [
    ['group-hover:text-[var(--primary)]" />', 'dt-memory-entity-link group-hover:text-[var(--primary)] group-focus-visible:text-[var(--primary)]" />'],
  ],
  "components/memory/MemoryGraph.tsx": [
    ['import Link from "next/link";', 'import Link from "next/link";\nimport { Popup } from "@/leornian/Expand";'],
    ['          {hover && <HoverCard hover={hover} view={view} />}', '          <HoverCard hover={hover} view={view} />'],
    ['      d={`M ${s.x} ${s.y}', '      className="dt-memory-graph-edge"\n      d={`M ${s.x} ${s.y}'],
    ['    <g data-node={node.id} style={{ cursor: "pointer" }}>', `    <g className="dt-memory-graph-node" data-node={node.id} role="button" tabIndex={0}
      aria-label={node.label} onFocus={() => onEnter(node)} onBlur={() => onLeave(node)}
      onClick={onClick} onKeyDown={(event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        event.preventDefault();
        onClick();
      }}>`],
    ['        r={hitR}\n        fill="transparent"', '        r={hitR}\n        className="dt-memory-node-hit"\n        fill="transparent"'],
    ['        onPointerLeave={() => onLeave(node)}\n        onClick={onClick}', '        onPointerLeave={(event) => {\n          if (event.currentTarget.parentElement !== document.activeElement) onLeave(node);\n        }}'],
    [`      {isActive && (
        <circle
          cx={node.x}
          cy={node.y}
          r={r * 2.5}
          fill={fill}
          opacity={0.18}
          pointerEvents="none"
        />
      )}`, `      <circle cx={node.x} cy={node.y} r={r * 2} fill={fill}
        opacity={isActive ? 0.15 : 0} pointerEvents="none" />`],
    ['        r={r}\n        fill={fill}', '        r={r}\n        className="dt-memory-node-dot"\n        fill={fill}'],
    ['className="pointer-events-auto inline-flex items-center overflow-hidden rounded-lg', 'className="pointer-events-auto dt-entry-options inline-flex items-center overflow-hidden rounded-lg'],
    ['            key={layer}\n            type="button"', '            key={layer}\n            type="button"\n            aria-pressed={layerOn[layer]}'],
    ['className="grid h-8 w-8 place-items-center text-[var(--muted-foreground)]', 'className="grid h-8 w-8 place-items-center rounded-md text-[var(--muted-foreground)]'],
    ['function HoverCard({ hover, view }: { hover: HoverState; view: ViewState }) {\n  const { t } = useTranslation();\n  const { node } = hover;', `function HoverCard({ hover, view }: { hover: HoverState | null; view: ViewState }) {
  const { t } = useTranslation();
  const [lastHover, setLastHover] = useState(hover);
  if (hover && hover !== lastHover) setLastHover(hover);
  const position = hover ?? lastHover;
  if (!position) return null;
  const { node } = position;`],
    ['const screenX = hover.containerLeft', 'const screenX = position.containerLeft'],
    ['const screenY = hover.containerTop', 'const screenY = position.containerTop'],
    ['  const style: CSSProperties = {\n    left: screenX + offset,\n    top: screenY + offset,', `  const maxWidth = Math.min(320, window.innerWidth - 24);
  const below = screenY < window.innerHeight * 0.65;
  const right = screenX + offset + maxWidth < window.innerWidth - 12;
  const style: CSSProperties = {
    maxWidth,
    left: Math.max(12, right ? screenX + offset : screenX - offset - maxWidth),
    ...(below ? { top: Math.max(12, screenY + offset) } : { bottom: Math.max(12, window.innerHeight - screenY + offset) }),`],
    ['    <div\n      className="pointer-events-none fixed z-50 max-w-sm', '    <Popup open={!!hover} enterFrom={below ? "down" : "up"}\n      className="dt-memory-preview pointer-events-none fixed z-50 w-max'],
    ['    </div>\n  );\n}\n\nfunction nodeMeta', '    </Popup>\n  );\n}\n\nfunction nodeMeta'],
  ],
};

export const noteExitPatches = {
  [`${notes}NoteWorkspace.tsx`]: [
    ["import dynamic from 'next/dynamic'", `import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import dynamic from 'next/dynamic'`],
    ["  const [tree, setTreeOpen]", "  const reduceMotion = useReducedMotion()\n  const [tree, setTreeOpen]"],
    [`            {threads.open && owner && Companion && (
            <div ref={slot} className="dt-note-companion-slot">`, `            <AnimatePresence>
            {threads.open && owner && Companion && (
            <motion.div key={docId} ref={slot} className="dt-note-companion-slot"
              exit={reduceMotion || threads.open.sessionId || threads.hasMessages ? undefined :
                { opacity: 0, x: 12, pointerEvents: 'none', transition: { duration: 0.14 } }}>`],
    ["                onClose={foldPanel}\n              />\n            </div>\n            )}",
      "                onClose={foldPanel}\n              />\n            </motion.div>\n            )}\n            </AnimatePresence>"],
  ],
  [`${notes}NoteEditor.tsx`]: [
    [`        {panel === 'link' && (
          <form
            className="dt-note-link-form"`, `        <Popup open={panel === 'link'} className="dt-note-link-form">
          <form
            className="contents"`],
    ["          </form>\n        )}\n      </div>\n    )\n  }",
      "          </form>\n        </Popup>\n      </div>\n    )\n  }"],
  ],
  [`${notes}NoteLearningContent.tsx`]: [
    ["import { Popup } from '@/leornian/Expand'", "import { Expand, Popup } from '@/leornian/Expand'"],
    [`      {formOpen && (
        <div className="dt-expand-in dt-note-generation-form">`, `      <Expand open={formOpen} className="dt-note-generation-form">`],
    ["        </div>\n      )}\n      {preview?.error && (", "      </Expand>\n      {preview?.error && ("],
  ],
};

export const noteMotionRuntimePatches = {
  [`${notes}NoteWorkspace.tsx`]: [
    ["import { AnimatePresence, motion, useReducedMotion }",
      "import { AnimatePresence, m as motion, useReducedMotion }"],
  ],
};
