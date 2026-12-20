export const noteDrawerPatches = {
  "features/notes/components/NoteWorkspace.tsx": [
    ["import { AnimatePresence, m as motion, useReducedMotion } from 'framer-motion'", "import { NoteDrawer } from '@/leornian/NoteDrawer'"],
    ["import { blockLineCenter } from './NoteThreadMarkers'\nimport { foldIntoOrb } from '../model/fold-motion'\n", ""],
    ["  const reduceMotion = useReducedMotion()\n", ""],
    ["  const slot = useRef<HTMLDivElement>(null)\n", ""],
    [/  const foldPanel = useCallback\(\(\) => \{[\s\S]*?\n  \}, \[threads\]\)\n/, ""],
    ["threads.open ? foldPanel() : askAtCursor()", "threads.open ? threads.close() : askAtCursor()"],
    [/          <div className="dt-note-companion-track"[\s\S]*?(?=              <Companion\n)/,
      `          <NoteDrawer open={Boolean(threads.open && owner && Companion)} inline={inline} enabled={Boolean(owner && Companion)}>
            {threads.open && owner && Companion && (
`],
    ["onClose={inline ? threads.close : foldPanel}", "onClose={threads.close}"],
    ["            </motion.div>\n            )}\n            </AnimatePresence>\n          </div>", "            )}\n          </NoteDrawer>"],
  ],
  "features/notes/components/NoteCompanion.tsx": [
    ["label={t('Fold into the page')}", "label={t('Close')}"],
  ],
  "features/notes/components/note-workspace.css": [
    [/\/\* Closing folds the panel[\s\S]*?(?=\.dt-note-banner \{)/, ""],
    ["  width: 392px;\n  min-width: 0;", "  width: 100%;\n  min-width: 0;"],
    [/  \.dt-note-companion-slot \{\n    position: absolute;[\s\S]*?\n  \}\n/, ""],
  ],
};

export const noteInteractionPatches = {
  "features/notes/model/fold-motion.ts": [
    ["  const pull = { x: (ex - sx) * 0.4, y: (ey - sy) * 0.4 }", `  const aim = (rect: DOMRect) => {
    ghost.style.setProperty('--fold-x', \`\${rect.left + rect.width / 2 - sx}px\`)
    ghost.style.setProperty('--fold-y', \`\${rect.top + rect.height / 2 - sy}px\`)
  }
  if (estimate) aim(estimate.rect)
  const track = panel.parentElement
  const resize = track && new ResizeObserver(() => {
    const target = locate()
    if (target) aim(target.rect)
  })
  if (track && resize) resize.observe(track)`],
    ["`translate(${pull.x * 0.4}px, ${pull.y * 0.4}px) scale(0.6)`", "'translate(calc(var(--fold-x, 0px) * .4), calc(var(--fold-y, 0px) * .4)) scale(0.6)'"],
    ["`translate(${pull.x}px, ${pull.y}px) scale(0.05)`", "'translate(var(--fold-x, 0px), var(--fold-y, 0px)) scale(0.05)'"],
    ["  collapse.finished.finally(() => ghost.remove())", `  const dispose = () => {
    resize?.disconnect()
    ghost.remove()
  }
  void collapse.finished.then(dispose, dispose)`],
  ],
  "features/notes/components/NoteWorkspace.tsx": [
    ["key={threads.open.key}", "key={inline ? threads.open.key : docId}"],
  ],
  "features/notes/components/NoteThreadMarkers.tsx": [
    ["import { NotePreviewTitle, selectionPrefix }", "import { NotePreviewScope, NotePreviewTitle, selectionPrefix }"],
    ['    <div className="dt-note-thread-layer"', '    <NotePreviewScope>\n    <div className="dt-note-thread-layer"'],
    ["    </div>\n  )\n}\n\nfunction AskOrb", "    </div>\n    </NotePreviewScope>\n  )\n}\n\nfunction AskOrb"],
  ],
  "hooks/useChatAutoScroll.ts": [
    ["interface AutoScrollOptions {", "interface AutoScrollOptions {\n  initialFollow?: boolean;"],
    ["  lastMessageContent, lastEventCount,\n}: AutoScrollOptions)", "  lastMessageContent, lastEventCount, initialFollow = true,\n}: AutoScrollOptions)"],
    ["const shouldAutoScrollRef = useRef(true);", "const shouldAutoScrollRef = useRef(initialFollow);"],
  ],
  "features/notes/components/NoteCompanion.tsx": [
    ["import { NoteSelection }", `import { NoteThreadStage } from '@/leornian/NoteThreadStage'
import { notePanelTitle, NoteSelection }`],
    ["  return <ThreadPanel {...props} />", `  const order = [...props.threads].sort((left, right) => right.updated_at - left.updated_at)
    .findIndex(item => item.session_id === props.thread.sessionId)
  return <NoteThreadStage threadKey={props.thread.key} order={order} ready={props.bound}>
    <ThreadPanel {...props} />
  </NoteThreadStage>`],
    ["  const inline = useContext(NoteAnswerHost)\n", ""],
    ["  const [error, setError] = useState('')", "  const inline = useContext(NoteAnswerHost)\n  const [error, setError] = useState('')"],
    ["  const submit = useCallback(", `  const { ref: composerBoxRef, height: composerHeight } = useMeasuredHeight<HTMLDivElement>()
  const { containerRef, endRef, shouldAutoScrollRef, handleScroll } = useChatAutoScroll({
    initialFollow: !!inline || !thread.sessionId,
    hasMessages: messages.length > 0,
    isStreaming: streaming,
    composerHeight,
    messageCount: messages.length,
    lastMessageContent: lastMessage?.content,
    lastEventCount: lastMessage?.events?.length,
  })
  const submit = useCallback(`],
    ["      setSavedPage('')\n      if (make)", "      setSavedPage('')\n      shouldAutoScrollRef.current = true\n      if (make)"],
    ["[awaitingUserReply, onMake, onSend, submitUserReply, t]", "[awaitingUserReply, onMake, onSend, shouldAutoScrollRef, submitUserReply, t]"],
    [/  \/\* ── Transcript scrolling:[\s\S]*?(?=  const activity = useMemo)/, ""],
    ["{current?.title || t('Dito')}", `{notePanelTitle(current?.title || '', thread.quote,
            messages.find(message => message.role === 'user')?.content) || t('Dito')}`],
    [/        onScroll=\{\(\) => \{\n          const el = containerRef.current[\s\S]*?\n        \}\}/, "        onScroll={handleScroll}"],
    ["        {messages.length ? (\n          transcript", "        {!bound && thread.sessionId ? null : messages.length ? (\n          transcript"],
  ],
  "features/notes/components/note-workspace.css": [
    ["  animation: dt-note-panel-in 300ms cubic-bezier(0.2, 0.8, 0.2, 1);\n", ""],
    [".dt-note-companion-slot > .dt-note-companion {", ".dt-note-companion-slot .dt-note-companion {"],
    [/@keyframes dt-note-panel-in \{[\s\S]*?\n\}\n/, ""],
  ],
  "features/notes/components/NotePageHead.tsx": [
    ["      {page.cover && (\n        <div key={page.cover}", `      <div className="dt-note-cover-space">
      {page.cover && (
        <div key={page.cover}`],
    ['      <div className="dt-note-head-body">', `      </div>
      <div className="dt-note-head-body">
        <div className="dt-note-icon-space">`],
    ['        <div className="dt-note-head-tools">', `        </div>
        <div className="dt-note-head-tools">`],
    ["              if (editor) editor.focus()", `              if (editor) {
                editor.focus({ preventScroll: true })
                editor.querySelector('.bn-block-outer')?.scrollIntoView({
                  block: 'nearest', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
                })
              }`],
  ],
  "features/notes/components/NoteEditor.tsx": [
    ["import { updateNoteTable }", "import { observeNoteBlocks, updateNoteTable }"],
    ["  const attachContainer = useCallback(", "  useEffect(() => observeNoteBlocks(containerEl), [containerEl])\n  const attachContainer = useCallback("],
  ],
};
