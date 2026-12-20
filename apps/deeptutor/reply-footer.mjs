export const chatReplyFooterEdits = [
  ['import { UsageFooter } from "./UsageFooter";',
    'import { CopyActionButton, ReplyFooter, type CopyHandler } from "./ReplyFooter";\nexport { CopyActionButton } from "./ReplyFooter";'],
  ["  Check,\n", ""],
  ["  Copy,\n", ""],
  ["  X,\n", ""],
  ['import { PlayAudioButton } from "@/components/voice/SpeechButton";\n', ""],
  ['import { activeWorkspaceId } from "@/lib/workspace-scope";\n', ""],
  ['import { useVoicePlaybackRate, VOICE_PLAYBACK_RATES } from "@/hooks/useVoicePlaybackRate";\n', ""],
  [/\/\*\*\n \* ``Promise<void>`` and not ``void \| Promise<void>``:[\s\S]*?(?=function BranchNavigator)/, ""],
  [/  \/\/ Auto-play \(when enabled\) must fire only for a reply that JUST finished[\s\S]*?(?=  return \(\n    <>\n      \{messageRows\.map)/, ""],
  [/            \{\(showActions \|\| costSummary \|\| showDelete\) && \([\s\S]*?(?=            \{\(\(\) => \{\n              const threads = threadsForMessage\(msg\.id\);)/, `            <ReplyFooter
              content={showActions ? msg.content : undefined}
              onCopy={onCopyAssistantMessage}
              usage={costSummary && !compactActions ? { turn: costSummary, session: usageByRow.get(i) ?? costSummary } : undefined}
            >
              {(showActions || (showDelete && !compactActions)) && (
                <>
                  {retryTarget ? (
                    <RoughActionButton
                      icon={RotateCcw}
                      label={t("Retry")}
                      onClick={() => onRetryTurn?.(retryTarget)}
                    />
                  ) : showActions && showRegenerate ? (
                    <RoughActionButton
                      icon={RefreshCcw}
                      label={t("Regenerate")}
                      onClick={() => onRegenerateMessage()}
                    />
                  ) : showResend ? (
                    <RoughActionButton
                      icon={RefreshCcw}
                      label={t("Resend")}
                      onClick={() => onResendLastTurn?.()}
                    />
                  ) : null}
                  {showDelete && !compactActions && (
                    <DeleteTurnButton onDelete={() => onDeleteTurn?.(deletableTurnUserId)} />
                  )}
                  {showActions && assistantActions?.(msg)}
                </>
              )}
            </ReplyFooter>
`],
];

export const replyFooterPatches = {
  "features/chat/messages/UsageFooter.tsx": [
    ["session: UsageSummary", "session?: UsageSummary"],
    ["const [open, setOpen] = useState(false)", "const [popupDocument, setPopupDocument] = useState<Document | null>(null)\n  const open = popupDocument !== null"],
    ["const summary = scope === 'turn' ? turn : session", "const summary = scope === 'session' && session ? session : turn"],
    ["    if (!open) return\n    const place", "    const view = popupDocument?.defaultView\n    if (!view) return\n    const place"],
    [/window\.(innerWidth|innerHeight|addEventListener|removeEventListener)/g, "view.$1", 6],
    ["  }, [open, scope])", "  }, [popupDocument, scope])"],
    ["    if (!open) return\n    const dismiss", "    if (!popupDocument) return\n    const dismiss"],
    [/setOpen\(false\)/g, "setPopupDocument(null)", 3],
    [/document\.(addEventListener|removeEventListener)/g, "popupDocument.$1", 4],
    ["  }, [open])", "  }, [popupDocument])"],
    ["onClick={() => setOpen(!open)}", "onClick={(event) => setPopupDocument(open ? null : event.currentTarget.ownerDocument)}"],
    ["      {open &&\n        createPortal(", "      {popupDocument &&\n        createPortal("],
    ["{(['turn', 'session'] as const).map", "{(session ? (['turn', 'session'] as const) : (['turn'] as const)).map"],
    ["          document.body", "          popupDocument.body"],
  ],
  "lib/clipboard.ts": [
    ["function copyViaSelection(text: string): boolean {\n  if (typeof document === \"undefined\" || !document.body) return false;",
      "function copyViaSelection(text: string, document?: Document): boolean {\n  if (!document?.body) return false;"],
    ["export async function copyText(text: string): Promise<void> {",
      "export async function copyText(text: string, ownerDocument?: Document): Promise<void> {"],
    [`  const asyncApiAvailable =
    typeof navigator !== "undefined" &&
    Boolean(navigator.clipboard) &&
    typeof window !== "undefined" &&
    window.isSecureContext;

  if (asyncApiAvailable) {
    try {
      await navigator.clipboard.writeText(text);`, `  const view = ownerDocument ? ownerDocument.defaultView : typeof window !== "undefined" ? window : undefined;
  const clipboard = ownerDocument ? view?.navigator.clipboard : typeof navigator !== "undefined" ? navigator.clipboard : undefined;
  if (view?.isSecureContext && clipboard) {
    try {
      await clipboard.writeText(text);`],
    ["if (!copyViaSelection(text))", 'const selectionDocument = ownerDocument ?? (typeof document === "undefined" ? undefined : document);\n  if (!copyViaSelection(text, selectionDocument))'],
  ],
  "shared/ui/Tooltip.tsx": [
    ["const [visible, setVisible] = useState(false);", "const [visibleIn, setVisibleIn] = useState<Document | null>(null);"],
    ["const renderedVisible = visible && !suppressed;", "const renderedVisible = visibleIn !== null && !suppressed;"],
    ["setVisible(false);", "setVisibleIn(null);"],
    [`      if (suppressed) return;
      void loadTooltipLayer();
      if (immediate) setVisible(true);
      else timerRef.current = setTimeout(() => setVisible(true), delay);`, `      const ownerDocument = wrapperRef.current?.ownerDocument;
      if (suppressed || !ownerDocument) return;
      void loadTooltipLayer();
      if (immediate) setVisibleIn(ownerDocument);
      else timerRef.current = setTimeout(() => setVisibleIn(ownerDocument), delay);`],
    ["    if (!renderedVisible) return;\n    const dismissTouch", "    if (!renderedVisible || !visibleIn) return;\n    const dismissTouch"],
    ['    document.addEventListener("pointerdown", dismissTouch, true);\n    return () => document.removeEventListener("pointerdown", dismissTouch, true);',
      '    visibleIn.addEventListener("pointerdown", dismissTouch, true);\n    return () => visibleIn.removeEventListener("pointerdown", dismissTouch, true);'],
    ["[hide, renderedVisible]);", "[hide, renderedVisible, visibleIn]);"],
    ['{renderedVisible && typeof document !== "undefined"', "{renderedVisible && visibleIn"],
    ["                anchorRef={wrapperRef}", "                anchorRef={wrapperRef}\n                ownerDocument={visibleIn}"],
  ],
  "shared/ui/TooltipLayer.tsx": [
    ["  anchorRef,\n  id,", "  anchorRef,\n  ownerDocument,\n  id,"],
    ["  anchorRef: RefObject<HTMLElement | null>;", "  anchorRef: RefObject<HTMLElement | null>;\n  ownerDocument: Document;"],
    ["  useLayoutEffect(() => {\n    onMount();", "  useLayoutEffect(() => {\n    const view = ownerDocument.defaultView;\n    if (!view) return;\n    onMount();"],
    [/window\.(innerWidth|innerHeight|addEventListener|removeEventListener)/g, "view.$1", 6],
    ["  }, [anchorRef, onMount, side]);", "  }, [anchorRef, onMount, ownerDocument, side]);"],
    ["    document.body,", "    ownerDocument.body,"],
  ],
};
