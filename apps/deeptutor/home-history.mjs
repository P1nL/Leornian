export const homeHistoryPatches = {
  "components/sessions/OrganizedSessionList.tsx": [
    ['import { HistoryRow }', 'import { HistoryGroups, HistoryIcon, type HistoryDisplay } from "@/leornian/HistoryGroups";\n$&'],
    ["  timeline?: RecordView;", "$&\n  historyDisplay?: HistoryDisplay;"],
    ["  timeline,\n  times", "  timeline,\n  historyDisplay,\n  times"],
    ["  const { t } = useTranslation();", "  const { t, i18n } = useTranslation();"],
    ["    const badge = titleBadge?.(session);", `$&
    const kind = historyDisplay?.kinds.get(session.session_id);
    const mark = deriveSessionMark(session, liveSessionIds, unread);
    const timestamp = timeline?.sort === "createdAt" ? session.created_at : session.updated_at;
    const exactTime = historyDisplay ? new Date(timestamp * 1000).toLocaleString(i18n.language) : undefined;`],
    ['enabled={!!timeline && !timeline.query && !child}', 'enabled={!historyDisplay && !!timeline && !timeline.query && !child}'],
    ['          aria-current={active ? "page" : undefined}\n          tabIndex={0}', `          data-history-kind={kind}
          aria-description={exactTime}
$&`],
    ["          <SessionAvatar", `          {kind && mark === "idle" ? <HistoryIcon kind={kind} all={!!historyDisplay?.all} /> : <SessionAvatar`],
    ["            mark={deriveSessionMark(session, liveSessionIds, unread)}", "            mark={mark}"],
    ['            className={child ? "opacity-65" : "opacity-80"}\n          />', "$&}"],
    ['              label={`${t("Conversation")}:', '              description={exactTime}\n$&'],
    [/              <RecordTime\n[\s\S]*?\n              \/>/g, "              {!historyDisplay && <RecordTime\n                seconds={timestamp}\n                className={menuOpen ? 'invisible' : 'group-hover/session:invisible group-focus-within/session:invisible'}\n              />}"],
    ["  if (timeline) {\n    const time", `  if (timeline) {
    const Groups = historyDisplay ? HistoryGroups : RecordGroups<SessionSummary>;
    const time`],
    ["        <RecordGroups animateRows", "        <Groups animateRows={!historyDisplay}"],
  ],
};

export const historyControlPatches = {
  "components/sidebar/RecordList.tsx": [
    ["import { useLayoutEffect, useState, type ReactNode }", "import { useLayoutEffect, useRef, useState, type ReactNode }"],
    ["  sorts = ['updatedAt', 'createdAt'],", "$&\n  inlineSearch = false,"],
    ["  sorts?: RecordSort[]", "$&\n  inlineSearch?: boolean"],
    ["  const close = () => view.setSearching(false)", `  const trigger = useRef<HTMLButtonElement>(null)
  const field = useRef<HTMLInputElement>(null)
  const wasSearching = useRef(false)
  useLayoutEffect(() => {
    if (!inlineSearch) return
    if (view.searching) field.current?.focus({ preventScroll: true })
    else if (wasSearching.current) trigger.current?.focus({ preventScroll: true })
    wasSearching.current = view.searching
  }, [inlineSearch, view.searching])
$&`],
    ['      <div className="dt-navigation-heading">', '      <div className="dt-navigation-heading" inert={inlineSearch && view.searching}>'],
    ["              aria-label={searchLabel}\n              aria-expanded={view.searching}", "              ref={trigger}\n$&"],
    ['      {view.searching && (\n        <label className="dt-record-search">', `      {(inlineSearch || view.searching) && (
        <label className="dt-record-search" inert={!view.searching} aria-hidden={!view.searching || undefined}>`],
    ['            autoFocus\n            type="search"', '            ref={field}\n            autoFocus={!inlineSearch}\n            type="search"'],
    ["              if (event.key === 'Escape') close()", `              if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
                event.preventDefault()
                event.stopPropagation()
                close()
              }`],
  ],
  "components/sessions/OrganizedSessionList.tsx": [
    ["  const menuAnchorRef = useRef<HTMLButtonElement | null>(null);", `$&
  const menuWidth = historyDisplay ? (i18n.language.startsWith("zh") ? 156 : 192) : SESSION_MENU_WIDTH;`],
    [/placeMenu\(event\.currentTarget\.getBoundingClientRect\(\), SESSION_MENU_WIDTH\)/g, "placeMenu(event.currentTarget.getBoundingClientRect(), menuWidth)", 2],
    ["                  left: menuPosition.left,", "                  width: menuWidth,\n$&"],
  ],
};
