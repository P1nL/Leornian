const composerTiming = ["650ms cubic-bezier(0.16, 1, 0.3, 1)", "var(--dt-panel-time) var(--dt-expand-ease)"];

export const tooltipTrackingPatches = {
  "shared/ui/Tooltip.tsx": [
    ["        hoverRef.current = true;\n        show(false);", `        hoverRef.current = true;
        keyboardFocusRef.current = false;
        show(false);`],
    ["        if (pointerFocusRef.current) return;", `        if (pointerFocusRef.current || event.target.matches(":focus:not(:focus-visible)")) return;`],
  ],
  "shared/ui/TooltipLayer.tsx": [
    [/    const update = \(\) => \{\n      if \(!anchorRef\.current[\s\S]*?    \};\n  \}, \[anchorRef, onMount, ownerDocument, side\]\);/,
      `    let frame: number;
    let previous: TooltipPosition | undefined;
    const update = () => {
      if (!anchorRef.current || !tooltipRef.current) return;
      const next = placeTooltip(
        anchorRef.current.getBoundingClientRect(),
        tooltipRef.current.getBoundingClientRect(),
        side, view.innerWidth, view.innerHeight,
      );
      if (previous?.left !== next.left || previous.top !== next.top || previous.side !== next.side) {
        previous = next;
        setPosition(next);
      }
      frame = view.requestAnimationFrame(update);
    };
    update();
    return () => view.cancelAnimationFrame(frame);
  }, [anchorRef, onMount, ownerDocument, side]);`],
  ],
};

export const interactionMotionPatches = {
  "components/reading/workspace/ReadingBar.tsx": [
    ["  BookmarkPlus,", "  TextQuote,"],
    ["<BookmarkPlus size={14} />", '<TextQuote size={15} strokeWidth={1.8} aria-hidden="true" />'],
  ],
  "shared/ui/Tooltip.tsx": [
    ["  delay = 180,", "  delay = 350,"],
    ["const loadTooltipLayer =", "const activeHints = new WeakMap<Document, () => void>();\nconst loadTooltipLayer ="],
    ["  const touchRef = useRef(false);", ""],
    ["    touchRef.current = false;", ""],
    [/    const dismissTouch = [\s\S]*?    return \(\) => visibleIn.removeEventListener\("pointerdown", dismissTouch, true\);/,
      `    activeHints.get(visibleIn)?.();
    activeHints.set(visibleIn, hide);
    const dismissOutside = (event: PointerEvent) => {
      if (!wrapperRef.current?.contains(event.target as Node)) hide();
    };
    const dismissKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide();
    };
    const view = visibleIn.defaultView;
    visibleIn.addEventListener("pointerdown", dismissOutside, true);
    visibleIn.addEventListener("keydown", dismissKey, true);
    view?.addEventListener("scroll", hide, true);
    view?.addEventListener("blur", hide);
    return () => {
      if (activeHints.get(visibleIn) === hide) activeHints.delete(visibleIn);
      visibleIn.removeEventListener("pointerdown", dismissOutside, true);
      visibleIn.removeEventListener("keydown", dismissKey, true);
      view?.removeEventListener("scroll", hide, true);
      view?.removeEventListener("blur", hide);
    };`],
    ['      onPointerEnter={(event) => {\n        if (event.pointerType === "touch") return;',
      '      onPointerEnter={(event) => {\n        if (event.pointerType === "touch" || event.buttons) return;'],
    ["      onPointerDown={(event) => {", `      onPointerCancel={() => {
        pointerFocusRef.current = false;
        hide();
      }}
      onPointerDownCapture={(event) => {`],
    ['        if (event.pointerType !== "touch") return;\n        touchRef.current = true;',
      `        if (event.pointerType !== "touch") {
          keyboardFocusRef.current = false;
          hide();
          return;
        }`],
    ['        if (event.key === "Escape") hide();\n      }}', '        if (["Escape", "Enter", " "].includes(event.key)) hide();\n      }}'],
  ],
  "app/globals.css": [
    ["transition: all 0.3s ease;", "transition: box-shadow var(--dt-feedback-time) var(--dt-expand-ease);"],
    ["    transform: translateY(-1px);\n", ""],
    ["--viewer-dur: 300ms;", "--viewer-dur: var(--dt-panel-time);"],
    ["--viewer-ease: cubic-bezier(0.32, 0.72, 0, 1);", "--viewer-ease: var(--dt-expand-ease);"],
    ["padding-left 240ms cubic-bezier(0.32, 0.72, 0, 1)", "padding-left var(--viewer-dur) var(--viewer-ease)"],
  ],
  "components/chat/home/ChatComposer.tsx": [composerTiming],
  "components/chat/home/ComposerInput.tsx": [
    ['              transition: "height 0.15s ease-out, text-indent 0.18s cubic-bezier(0.16, 1, 0.3, 1)",\n', ""],
  ],
  "features/chat/components/ChatWorkspace.tsx": [composerTiming],
  "components/sidebar/RecordList.tsx": [
    ["import { useLayoutEffect,", "import { AnimatePresence } from 'framer-motion'\nimport { useLayoutEffect,"],
    ["  renderRow,\n  lead,", "  renderRow,\n  animateRows = false,\n  lead,"],
    ["  renderRow: (row: T) => ReactNode", "  renderRow: (row: T) => ReactNode\n  animateRows?: boolean"],
    ["  const shown = rows.slice(0, view.limit)", `  const shown = rows.slice(0, view.limit)
  const renderGroup = (items: readonly T[]) => animateRows
    ? <AnimatePresence initial={false} mode="popLayout">{items.map(renderRow)}</AnimatePresence>
    : items.map(renderRow)`],
    ["{lead.rows.map(renderRow)}", "{renderGroup(lead.rows)}"],
    ["{items.map(renderRow)}\n        </section>", "{renderGroup(items)}\n        </section>"],
  ],
  "components/sessions/OrganizedSessionList.tsx": [
    ['import { Expand, Popup }', 'import { HistoryRow } from "@/leornian/HistoryRow";\nimport { Expand, Popup }'],
    ['<div key={session.session_id} className="dt-session-row relative">',
      '<HistoryRow key={session.session_id} enabled={!!timeline && !timeline.query && !child}>'],
    ["</Expand>}\n      </div>\n    );\n  };", "</Expand>}\n      </HistoryRow>\n    );\n  };"],
    ["        <RecordGroups\n", "        <RecordGroups animateRows\n"],
  ],
  "features/chat/messages/ChatMessageList.tsx": [
    ["              data-chat-message-role={msg.role}", `              data-chat-message-role={msg.role}
              data-chat-arrival={isStreaming && rowIndex >= messageRows.length - 2 || undefined}`],
    ["\n            data-chat-message-role={msg.role}", `
            data-chat-message-role={msg.role}
            data-chat-arrival={isActiveAssistant || undefined}`],
  ],
  "tests/integration/chat-messages.spec.tsx": [
    ["const fold = container.querySelector('div.grid')", `const fold = container.querySelector('.dt-model-trace > [data-expand-state="open"]')`],
  ],
  "components/common/Modal.tsx": [
    ['import { X } from "lucide-react";', 'import { X } from "lucide-react";\nimport { Popup } from "@/leornian/Expand";'],
    ["  if (!isOpen) return null;\n", ""],
    ["    <div\n      // mousedown", "    <Popup open={isOpen}\n      // mousedown"],
    ["z-50 animate-in fade-in", "z-50 dt-modal-layer"],
    ["flex flex-col animate-in zoom-in-95", "flex flex-col"],
    ["    </div>\n  );\n}", "    </Popup>\n  );\n}"],
  ],
  "components/learning/LearningWays.tsx": [
    [/ +animate=\{\{ y: 0, scale: 1 \}\}\n +whileHover=.*\n +whileTap=.*\n/, ""],
  ],
  "features/ui-layout/modern/modern.css": [
    [".dt-new-conversation:active { transform: scale(.985); }", ".dt-new-conversation:active { box-shadow: var(--dt-shadow-sm); }"],
    [".dt-tray-button:active { transform: scale(0.97); }", ""],
    ["transform 160ms var(--dt-ease), background-color 160ms;", "opacity var(--dt-feedback-time), background-color var(--dt-feedback-time);"],
    ["color 140ms, transform 120ms;", "color var(--dt-feedback-time), opacity var(--dt-feedback-time);"],
    ["transform 220ms cubic-bezier(0.34, 1.56, 0.64, 1)", "transform var(--dt-expand-time) var(--dt-expand-ease)"],
  ],
  "features/notes/components/notes.css": [
    [".dt-note-action:active:not(:disabled) {\n  transform: scale(0.97);\n}", ""],
  ],
  "features/notes/components/note-companion.css": [
    [".dt-note-composer-send:active:not(:disabled) {\n  transform: scale(0.92);\n}", ""],
  ],
  "features/notes/components/note-workspace.css": [
    [".dt-note-icon-button:active {\n  transform: scale(0.92);\n}", ""],
    [".dt-note-ask:active {\n  transform: scale(0.97);\n}", ""],
    [".dt-note-ask-orb:active {\n  transform: translate(50%, -50%) scale(0.9);\n}", ""],
    [".dt-note-orb:hover {\n  transform: scale(1.3);\n}", ""],
    ["transform: scale(1.04);\n  outline: none;", "outline: 2px solid var(--ring);\n  outline-offset: 2px;"],
    ["dt-note-orb-in 320ms cubic-bezier(0.34, 1.56, 0.64, 1)", "dt-note-orb-in var(--dt-popup-time) var(--dt-expand-ease)"],
    ["translate(50%, -50%) scale(0.4)", "translate(50%, -50%)"],
  ],
  "features/calendar/components/calendar.css": [
    [".dt-cal-colors button:hover {\n  transform: scale(1.15);\n}", ""],
  ],
  "components/notebook/favorites.css": [
    [".dt-fav-swatches button:hover {\n  transform: scale(1.1);\n}", ""],
  ],
};
