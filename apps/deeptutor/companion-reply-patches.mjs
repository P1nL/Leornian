// Both companions already render the native chat transcript. Bind follow-ups to its own editor.
export const companionReplyPatches = {
  "components/common/AssistantResponse.tsx": [
    ['import InlineReply, { type ReplyContext } from "@/leornian/InlineReply";',
      '$&\nimport { useCompanionReply } from "@/leornian/CompanionReply";'],
    ["  const displayContent = useSmoothStreamText(content, isStreaming);",
      "  const scopedReply = useCompanionReply(replyContext);\n$&"],
    ["context={replyContext}", "context={scopedReply}"],
  ],
  "components/chat/home/ChatComposer.tsx": [
    [`    prefillInputRef.current = (text: string) => {
      inputHandleRef.current?.setValue(text);`,
      `    prefillInputRef.current = (text: string, append = false) => {
      const draft = append && inputHandleRef.current?.getValue();
      inputHandleRef.current?.setValue(draft ? draft + "\\n" + text : text);`],
  ],
  "components/reading/workspace/ReadingCompanion.tsx": [
    ['import { ReadingComposer } from "./ReadingComposer";',
      '$&\nimport { CompanionReplies } from "@/leornian/CompanionReply";'],
    ["prefillInputRef: React.MutableRefObject<((text: string) => void) | null>;",
      "prefillInputRef: React.MutableRefObject<((text: string, append?: boolean) => void) | null>;"],
    ["  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null);", `$&
  const askAboutDemo = useCallback((text: string) => {
    setViewerOpen(false);
    prefillInputRef.current?.(text, true);
    focusReadingComposer();
  }, [prefillInputRef]);`],
    ["          <ChatMessageList\n",
      '          <CompanionReplies surface="reading" owner={workspaceId} prefill={askAboutDemo}>\n$&'],
    ["            showModeBadge={false}\n          />", "$&\n          </CompanionReplies>"],
  ],
  "features/notes/components/NoteCompanion.tsx": [
    ["import { InlineNoteThread } from '@/leornian/InlineNoteThread'",
      "$&\nimport { CompanionReplies } from '@/leornian/CompanionReply'"],
    ["  const viewerPanelRef = useRef<SessionViewerPanelHandle | null>(null)", `$&
  const demoInput = useRef<((text: string) => void) | null>(null)
  const askAboutDemo = useCallback((text: string) => {
    setViewerOpen(false)
    demoInput.current?.(text)
  }, [])`],
    ["          key={thread.key}\n          disabled={!bound}", "          demoInput={demoInput}\n$&"],
    ["        <NoteSelection.Provider value={thread.quote}>",
      '$&\n          <CompanionReplies surface="note" owner={pageId} prefill={askAboutDemo}>'],
    ["        </NoteSelection.Provider>", "          </CompanionReplies>\n$&"],
    ["function ThreadComposer({\n", "$&  demoInput,\n"],
    ["  prefill: { id: number; text: string } | null",
      "$&\n  demoInput: React.MutableRefObject<((text: string) => void) | null>"],
    ["  const input = useRef<HTMLTextAreaElement>(null)", `$&
  useEffect(() => {
    demoInput.current = prompt => {
      setText(draft => draft ? draft + "\\n" + prompt : prompt)
      input.current?.focus({ preventScroll: true })
    }
    return () => { demoInput.current = null }
  }, [demoInput])`],
  ],
};

export const companionRefPatches = {
  "features/notes/components/NoteCompanion.tsx": [
    [/\bdemoInput\b/g, "demoInputRef", 9],
  ],
};
