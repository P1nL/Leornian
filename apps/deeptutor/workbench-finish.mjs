export const workbenchFinishPatches = {
  "features/notes/components/NoteWorkspace.tsx": [
    ["if (thread) scrollToBlock(thread.block_id)", "if (thread) scrollToBlock(thread.block_id, false)"],
    [/  \/\* Closing the panel folds[\s\S]*?(?=  const foldPanel =)/, ""],
    ["const orb = open.sessionId", "const stack = host.querySelector<HTMLElement>(`[data-orb-block=\"${CSS.escape(open.blockId)}\"]`)\n        const orb = open.sessionId"],
    ["? host.querySelector<HTMLElement>(`[data-thread-orb=", "? stack?.querySelector<HTMLElement>(`[data-thread-orb="],
    ["if (orb) return { rect: orb.getBoundingClientRect(), orb }", `const target = orb ?? stack?.querySelector<HTMLElement>('.dt-note-orb-more') ?? stack
        if (target) return { rect: target.getBoundingClientRect(), orb: target }`],
    ["orb: host.querySelector<HTMLElement>('.dt-note-orbs'),", "orb: null,"],
  ],
  "features/notes/components/NoteThreadMarkers.tsx": [
    ["          key={blockId}\n          top={top}", "          key={blockId}\n          blockId={blockId}\n          top={top}"],
    ["function OrbStack({\n  top,", "function OrbStack({\n  blockId,\n  top,"],
    ["  top: number\n  threads: NoteThreadView[]", "  blockId: string\n  top: number\n  threads: NoteThreadView[]"],
    ['className="dt-note-orbs"', 'className="dt-note-orbs" data-orb-block={blockId}'],
  ],
  "features/notes/model/fold-motion.ts": [
    [/^\/\*\*[\s\S]*?const SPRING = [^\n]+\n/, "import { returnToOrb } from '@/leornian/note-transitions'\n"],
    [/  \/\/ The spark flies[\s\S]*$/, `  void collapse.ready.then(() => {
    returnToOrb(host, locate, sx + pull.x, sy + pull.y, started)
  }, () => {})
}
`],
  ],
  "features/notes/components/NoteEditor.tsx": [
    [/^(['"]use client['"];?)/, "$1\nimport { updateNoteTable } from '@/leornian/note-transitions'"],
    ["                  editor.updateBlock(table, { content })", `                  updateNoteTable(editor.domElement, block.id, action, () => editor.updateBlock(table, { content }))`],
  ],
  "features/tasks/components/KanbanBoard.tsx": [
    ['<Expand open={editing !== card.id} className="relative">', '<Expand open={editing !== card.id} className="dt-task-row">'],
    ['className="pointer-events-none absolute -right-0.5 -top-0.5 flex items-center gap-0.5 rounded-r-md bg-gradient-to-l from-popover from-80% to-transparent pl-4 opacity-0',
      'className="dt-task-actions pointer-events-none flex shrink-0 items-center gap-0.5 opacity-0'],
  ],
};

export const notePanelOnlyPatches = {
  "features/notes/model/fold-motion.ts": [
    ["import { returnToOrb } from '@/leornian/note-transitions'\n\n", ""],
    ["  const started = performance.now()\n", ""],
    [/\n  void collapse\.ready\.then\(\(\) => \{[\s\S]*$/, "}\n"],
  ],
  "features/notes/components/note-workspace.css": [
    [/\.dt-note-fold-spark \{[\s\S]*?(?=\.dt-note-banner \{)/, ""],
  ],
};
