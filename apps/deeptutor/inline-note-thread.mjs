const notes = "features/notes/components/";

const leoImport = "import { LeoIcon } from '@/leornian/LeoIcon'";
export const noteLeoIconPatches = {
  [`${notes}NoteTopBar.tsx`]: [
    ["  Sparkles,\n} from 'lucide-react'", `} from 'lucide-react'\n${leoImport}`],
    ["<Sparkles size={14} strokeWidth={1.8} />", "<LeoIcon size={14} />"],
  ],
  [`${notes}NoteEditor.tsx`]: [
    ["} from 'lucide-react'", `} from 'lucide-react'\n${leoImport}`],
    ["<Sparkles size={14} />\n          {t('Ask Dito')}", "<LeoIcon size={14} />\n          {t('Ask Dito')}"],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    ["} from 'lucide-react'", `} from 'lucide-react'\n${leoImport}`],
    [/(<header className="dt-note-companion-head">\s*)<Sparkles[^>]*\/>/g, "$1<LeoIcon size={15} />", 2],
  ],
};

export const noteFeedbackPatches = {
  [`${notes}NoteThreadMarkers.tsx`]: [
    ["rect.right - width + 10", "Math.round(rect.left + rect.width / 2) - width + 21"],
  ],
  "features/chat/messages/ChatMessageList.tsx": [
    ["    setEditing(false);\n    setDraft(msg.content);", "    bubble.measure();\n    setEditing(false);\n    setDraft(msg.content);"],
    ["      else setEditing(false);", `      else {
        bubble.measure();
        setEditing(false);
      }`],
  ],
  [`${notes}note-companion-props.ts`]: [
    ["  onSuggestions: () => void", "  onSuggestions: () => void\n  onSubpageSaved?: () => void"],
  ],
  [`${notes}NoteWorkspace.tsx`]: [
    ["                onSuggestions={refreshSuggestions}", "                onSuggestions={refreshSuggestions}\n                onSubpageSaved={refreshPages}"],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    ["  onSuggestions,\n  onClose,", "  onSuggestions,\n  onSubpageSaved,\n  onClose,"],
    ["  const saveAsSubpage = useCallback(", `  const savingPage = useRef(false)
  const saveAsSubpage = useCallback(`],
    ["      try {\n        const block = resultBlock(message)", `      if (savingPage.current) return
      savingPage.current = true
      setError('')
      setSavedPage('')
      try {
        const block = resultBlock(message)`],
    ["        setSavedPage(doc.id)\n      } catch (err) {\n        setError(String(err))\n      }\n    },\n    [pageId, t]",
      `        setSavedPage(doc.id)
        onSubpageSaved?.()
        notify(t('Saved') + ' · ' + doc.title)
      } catch (err) {
        setError(String(err))
        notify(String(err), { tone: 'error' })
      } finally {
        savingPage.current = false
      }
    },
    [onSubpageSaved, pageId, t]`],
    ["        {messages.length > 0 && transcript}", `        {messages.length > 0 && transcript}
        {savedPage && (
          <a className="dt-note-companion-link" href={\`/co-writer/\${savedPage}\`} target="_blank" rel="noopener noreferrer">
            {t('Open saved subpage')} ↗
          </a>
        )}`],
  ],
};

export const noteQuestionPatches = {
  [`${notes}useNoteThreads.ts`]: [
    [/const quoted = \(quote: string\) => .*?\n/, "import { selectionPrefix as quoted } from '@/leornian/NoteQuestion'\n"],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    ["import { NoteAnswerHost }", "import { NoteSelection } from '@/leornian/NoteQuestion'\nimport { NoteAnswerHost }"],
    ["  const transcript = (\n          <ChatMessageList", "  const transcript = (\n        <NoteSelection.Provider value={thread.quote}>\n          <ChatMessageList"],
    ["            assistantActions={replyActions}\n          />", "            assistantActions={replyActions}\n          />\n        </NoteSelection.Provider>"],
  ],
  [`${notes}NoteThreadMarkers.tsx`]: [
    ["import { Popup }", "import { NotePreviewTitle, selectionPrefix } from '@/leornian/NoteQuestion'\nimport { Popup }"],
    ["<strong>{thread.label}</strong>", "<NotePreviewTitle thread={thread} />"],
    ["{thread.last_message && (", "{thread.last_message && !(thread.quote && thread.last_message.startsWith(selectionPrefix(thread.quote).slice(0, thread.last_message.length))) && ("],
  ],
  "features/chat/messages/ChatMessageList.tsx": [
    ["export const UserMessage = memo(function UserMessage({\n  msg,", `import { useBubbleExpansion, useNoteQuestion } from "@/leornian/NoteQuestion";

export const UserMessage = memo(function UserMessage({
  msg: originalMessage,`],
    ["  const [editing, setEditing] = useState(false);", `  const question = useNoteQuestion(originalMessage.content, index === 0);
  const msg = question.prefix ? { ...originalMessage, content: question.text } : originalMessage;
  const [editing, setEditing] = useState(false);
  const bubble = useBubbleExpansion(editing);`],
    ["    setEditing(true);", "    bubble.measure();\n    setEditing(true);"],
    ["await onEdit?.(msg.id, trimmed)", "await onEdit?.(msg.id, question.prefix + trimmed)"],
    ["        data-turn-key={turnAnchorKey(msg, index)}", "        ref={bubble.row}\n        data-turn-key={turnAnchorKey(msg, index)}"],
    ['<div className="w-full min-w-0 rounded-2xl border border-[var(--primary)]/40', '<div data-message-edit="" className="w-full min-w-0 rounded-2xl border border-[var(--primary)]/40'],
    ["            <textarea\n              autoFocus\n              value={draft}", `            {question.quote && (
              <blockquote className="mb-2 max-h-20 overflow-y-auto whitespace-pre-wrap break-words border-l-2 border-[var(--primary)]/50 pl-2 text-xs text-muted-foreground">
                {question.quote}
              </blockquote>
            )}
            <textarea
              autoFocus
              value={draft}`],
  ],
  "features/chat/trace/TracePresentation.tsx": [
    [/function TraceFold\(\{ instant, open, children \}[\s\S]*?\n\}\n\n/, ""],
    ["<TraceFold instant={!!inlineNote} open={open}>", "<ActivityFold open={open}>"],
    ["</TraceFold>", "</ActivityFold>"],
  ],
};

export const inlineNotePatches = {
  "features/chat/components/ChatWorkspace.tsx": [
    ["export default function ChatWorkspace()", `import { ComposerSlot, NoteDock } from "@/leornian/NoteDock";

export default function ChatWorkspace()`],
    ["    <ResourceReuseContext.Provider value={resourceReuse}>", `    <NoteDock visible={viewerPanelOpen && previewSource === null}>
    <ResourceReuseContext.Provider value={resourceReuse}>`],
    ["    </ResourceReuseContext.Provider>", "    </ResourceReuseContext.Provider>\n    </NoteDock>"],
    ["              <ChatComposer\n", "              <ComposerSlot><ChatComposer\n"],
    ["                inputPlaceholderCompletion={askHint}\n              />", "                inputPlaceholderCompletion={askHint}\n              /></ComposerSlot>"],
  ],
  "features/chat/ChatStateAdapter.tsx": [
    ["export function ChatStateAdapterProvider({\n  children,\n}: {\n  children: React.ReactNode;\n}) {",
      `export function ChatStateAdapterProvider({
  children, noteScope,
}: {
  children: React.ReactNode;
  noteScope?: string;
}) {
  const submissionDraftKey = () => noteScope ? \`\${draftFailedSubmissionKey()}:note:\${noteScope}\` : draftFailedSubmissionKey();`],
    [/readFailedSubmissions\(draftFailedSubmissionKey\(\)/g, "readFailedSubmissions(submissionDraftKey()", 3],
    [/session\.sessionId \?\? draftFailedSubmissionKey\(\)/g, "session.sessionId ?? submissionDraftKey()", 4],
    ["writeStoredActiveSessionId(null);", "if (!noteScope) writeStoredActiveSessionId(null);"],
    ["writeStoredActiveSessionId(current?.sessionId ?? null);", "if (!noteScope) writeStoredActiveSessionId(current?.sessionId ?? null);"],
  ],
  "components/chat/home/ChatMarkdownNoteTab.tsx": [
    ["const NoteWorkspace = dynamic", `import { useNoteDock } from '@/leornian/NoteDock'
import { NoteSession } from '@/leornian/InlineNoteThread'
const InlineCompanion = dynamic(() => import('@/features/notes/components/NoteCompanion').then(module => module.ThreadPanel), { ssr: false })
const NoteWorkspace = dynamic`],
    ["  const auth = useAuthStatus()", "  const auth = useAuthStatus()\n  const dock = useNoteDock()"],
    ["  return docId ? (", `  if (docId && dock) return (
    <NoteSession key={\`\${owner}:\${docId}\`} docId={docId}>
      <NoteWorkspace docId={docId} embedded companion={InlineCompanion} />
    </NoteSession>
  )
  return docId ? (`],
  ],
  [`${notes}NoteTopBar.tsx`]: [
    [/(      <button\n        className=\{`dt-note-ask [\s\S]*?<\/button>)/, "      {!embedded && (\n$1\n      )}"],
  ],
  [`${notes}NoteWorkspace.tsx`]: [
    ["  const router = useRouter()", "  const router = useRouter()\n  const inline = embedded && Boolean(Companion)"],
    [/if \(embedded\) return notebookLink/g, "if (embedded && !inline) return notebookLink", 4],
    [/\[embedded, notebookLink,/g, "[embedded, inline, notebookLink,", 3],
    ["threadsInteractive={!embedded}", "threadsInteractive={!embedded || inline}"],
    ["data-companion-open={Boolean(threads.open && owner && Companion)}", "data-companion-open={Boolean(!inline && threads.open && owner && Companion)}"],
    ["onClose={foldPanel}", "onClose={inline ? threads.close : foldPanel}"],
  ],
  [`${notes}NoteEditor.tsx`]: [
    ["        <NoteInlineReviews\n", "        <NoteInlineReviews\n          answerBlock={activeThread?.blockId}\n"],
  ],
  [`${notes}NoteInlineReviews.tsx`]: [
    ["import { useCallback,", "import { NoteAnswerHost } from '@/leornian/NoteDock'\nimport { useContext, useRef, useCallback,"],
    ["  editor,\n  suggestions,", "  editor,\n  answerBlock,\n  suggestions,"],
    ["  suggestions: NoteSuggestion[]\n", "  answerBlock?: string\n  suggestions: NoteSuggestion[]\n"],
    ["  const entries = snapshot.entries", `  const entries = snapshot.entries
  const host = useContext(NoteAnswerHost)
  const answer = useRef<{ block: string; host: HTMLDivElement } | null>(null)`],
    ["            return DecorationSet.create(state.doc, decorations)", `            const inline = answer.current
            if (inline) {
              const { position } = reviewPosition(state.doc, inline.block)
              decorations.push(Decoration.widget(position, () => inline.host, {
                key: 'inline-note-answer', side: 1, stopEvent: () => true, ignoreSelection: true,
              }))
            }
            return DecorationSet.create(state.doc, decorations)`],
    ["    tiptap.view.dispatch(tiptap.state.tr.setMeta(reviewKey, entries)", `    answer.current = host && answerBlock ? { host, block: answerBlock } : null
    tiptap.view.dispatch(tiptap.state.tr.setMeta(reviewKey, entries)`],
    ["  }, [editor, entries])", "  }, [editor, entries, host, answerBlock])"],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    ["import './note-companion.css'", `import './note-companion.css'
import { NoteAnswerHost } from '@/leornian/NoteDock'
import { InlineNoteThread } from '@/leornian/InlineNoteThread'`],
    ["function ThreadPanel({", "export function ThreadPanel({"],
    [/  const \[again, setAgain\] = useState\(Boolean\(thread.regenerate\)\)\n([\s\S]*?)(          <ChatMessageList[\s\S]*?\n          \/>)([\s\S]*?)(        <ThreadComposer[\s\S]*?\n        \/>)/,
      `  const [again, setAgain] = useState(Boolean(thread.regenerate))
  const inline = useContext(NoteAnswerHost)
  const composer = (
$4
  )
  const transcript = (
$2
  )
  if (inline) return (
    <InlineNoteThread composer={composer} quote={quote} onClose={onClose}>
      {messages.length || error ? <>
        {messages.length > 0 && transcript}
        {error && <p role="alert" className="dt-note-companion-error">{error}</p>}
      </> : null}
    </InlineNoteThread>
  )
$1          {transcript}$3        {composer}`],
    ["          {transcript}\n        ) : (", "          transcript\n        ) : ("],
    ["            messages={messages}", "            messages={inline && lastMessage?.role === 'assistant' ? [lastMessage] : messages}"],
  ],
};

export const noteConversationPatches = {
  [`${notes}NoteCompanion.tsx`]: [
    ["messages={inline && lastMessage?.role === 'assistant' ? [lastMessage] : messages}", "messages={messages}"],
  ],
  [`${notes}NoteInlineReviews.tsx`]: [
    ["  const host = useContext(NoteAnswerHost)", "  const answerHost = useContext(NoteAnswerHost)"],
    ["host && answerBlock ? { host, block: answerBlock }", "answerHost && answerBlock ? { host: answerHost, block: answerBlock }"],
    ["[editor, entries, host, answerBlock]", "[editor, entries, answerHost, answerBlock]"],
    [/(        <button className="dt-note-button" disabled=\{busy\} onClick=\{\(\) => onDiscuss\(s\)\}>[\s\S]*?<\/button>)/,
      "        {!answerHost && (\n$1\n        )}"],
  ],
  [`${notes}NoteWorkspace.tsx`]: [
    ["useCallback, useEffect, useRef, useState, type ComponentType", "useCallback, useEffect, useMemo, useRef, useState, type ComponentType"],
    ["import type { NoteCompanionProps }", `import { currentNoteSuggestions, previousReplacements } from '@/leornian/note-replacements'
import type { NoteCompanionProps }`],
    ["                  suggestions={suggestions}", "                  suggestions={inline ? visibleSuggestions : suggestions}"],
    ["  const [suggestions, setSuggestions] = useState<NoteSuggestion[]>([])",
      `  const [suggestions, setSuggestions] = useState<NoteSuggestion[]>([])
  const visibleSuggestions = useMemo(() => currentNoteSuggestions(suggestions), [suggestions])`],
    ["      refreshSuggestions()\n      setError('')", `      setError('')
      if (inline) {
        try {
          for (const previous of previousReplacements(suggestions, suggestion)) {
            await reviewSuggestion(docId, previous.id, false)
          }
        } catch (err) {
          setError(String(err instanceof Error ? err.message : err))
        }
      }
      refreshSuggestions()`],
  ],
};

export const notePanelInteractionPatches = {
  "components/chat/home/SessionViewerPanel.tsx": [
    ["const startResize = useCallback((e: React.PointerEvent) =>", "const startResize = useCallback((e: React.PointerEvent<HTMLDivElement>) =>"],
    ["    document.documentElement.dataset.viewerResizing = \"true\";", `    const grip = e.currentTarget;
    const pointerId = e.pointerId;
    grip.setPointerCapture(pointerId);
    document.documentElement.dataset.viewerResizing = "true";`],
    [/    \/\/ The panel's right edge sits[\s\S]*?    let rafId = 0;/, `    const initialWidth = grip.parentElement!.getBoundingClientRect().width;
    const initialX = e.clientX;
    let rafId = 0;`],
    ["clampViewerWidth(window.innerWidth - inset - pendingX)", "clampViewerWidth(initialWidth + initialX - pendingX)"],
    ["      pendingX = ev.clientX;", "      if (ev.pointerId !== pointerId) return;\n      pendingX = ev.clientX;"],
    ["    const onUp = () => {\n      if (rafId) cancelAnimationFrame(rafId);", `    const onUp = (ev: PointerEvent) => {
      if (ev.pointerId !== pointerId) return;
      if (rafId) cancelAnimationFrame(rafId);
      if (ev.type === "pointerup") pendingX = ev.clientX;
      apply();`],
    ['    window.addEventListener("pointermove", onMove);', `    grip.addEventListener("pointermove", onMove);
    grip.addEventListener("lostpointercapture", onUp);`],
    ['    window.addEventListener("pointerup", onUp);', '    grip.addEventListener("pointerup", onUp);'],
    ['      window.removeEventListener("pointermove", onMove);', `      grip.removeEventListener("pointermove", onMove);
      grip.removeEventListener("lostpointercapture", onUp);`],
    ['      window.removeEventListener("pointerup", onUp);', '      grip.removeEventListener("pointerup", onUp);'],
    ["w-2 cursor-col-resize max-md:hidden", "w-2 touch-none cursor-col-resize max-md:hidden"],
  ],
  "features/chat/messages/ChatMessageList.tsx": [
    ['className="flex max-w-[75%] flex-col items-end gap-1.5"',
      'className={`flex min-w-0 flex-col items-end gap-1.5 ${editing ? "w-full max-w-[620px]" : "max-w-[75%]"}`}'],
    ["w-[min(620px,75vw)] rounded-2xl", "w-full min-w-0 rounded-2xl"],
    ['<div className="mt-1 flex items-center justify-between gap-2">\n              <span className="text-[10.5px]',
      '<div className="mt-1 flex flex-wrap items-center justify-between gap-2">\n              <span className="text-[10.5px]'],
  ],
  "features/chat/trace/TracePresentation.tsx": [
    ['import {\n  useCallback,', 'import { NoteAnswerHost } from "@/leornian/NoteDock";\nimport {\n  useContext,\n  useCallback,'],
    ["  const shownTraceEvents = traceEvents ?? events;", `  const inlineNote = useContext(NoteAnswerHost);
  const shownTraceEvents = traceEvents ?? events;`],
    ['    <div className={`dt-model-trace ${className}`}>', `    <div className={\`dt-model-trace \${className}\`}
      onPointerEnter={inlineNote && hasStoredTrace && !isStreaming ? () => onTraceToggle?.(true) : undefined}>`],
    ["        <ActivityFold open={open}>", "        <TraceFold instant={!!inlineNote} open={open}>"],
    ["        </ActivityFold>", "        </TraceFold>"],
    ["export function StreamingStatus({", `function TraceFold({ instant, open, children }: { instant: boolean; open: boolean; children: ReactNode }) {
  if (instant) return open ? children : null;
  return <ActivityFold open={open}>{children}</ActivityFold>;
}

export function StreamingStatus({`],
  ],
  [`${notes}NoteCompanion.tsx`]: [
    ["  const inline = useContext(NoteAnswerHost)", `  const inline = useContext(NoteAnswerHost)
  const recentTraceIds = inline && !streaming && state.sessionId
    ? messages.filter(message => message.role === 'assistant' && message.id != null && message.trace?.turn_id)
        .slice(-5).map(message => message.id).join(',')
    : ''
  useEffect(() => {
    const sessionId = state.sessionId
    if (!sessionId || !recentTraceIds) return
    for (const id of recentTraceIds.split(',')) void loadMessageTrace(sessionId, Number(id))
  }, [state.sessionId, recentTraceIds, loadMessageTrace])`],
    ["if (state.sessionId) releaseMessageTrace(state.sessionId, messageId)", "if (!inline && state.sessionId) releaseMessageTrace(state.sessionId, messageId)"],
  ],
};
