export const courseDirectoryUsagePatches = {
  "hooks/useActiveWorkspaceId.ts": [
    ["  return workspaceIdOf(useSearchParams()) ?? activeWorkspaceId()",
      "  const search = useSearchParams()\n  return (search && workspaceIdOf(search)) ?? activeWorkspaceId()"],
  ],
  "features/settings/sections/ToolsSettingsSection.tsx": [
    ['import Tooltip from "@/shared/ui/Tooltip";', 'import Tooltip from "@/shared/ui/Tooltip";\nimport { ToolDirectory } from "@/leornian/ToolDirectory";'],
    [`description={t(
          "Switch user-toggleable tools on or off. Locked tools are mounted automatically when the chat agent needs them.",
        )}`, `description={language === "zh" ? "查找普通聊天和编程课使用的工具。两个场景分别管理权限。" : t("Browse chat and programming course tools. Each has its own permissions.")}`],
    ["      {error && (", '      <ToolDirectory query={query} language={language} chatMatches={filteredSections?.length} chatError={!!error}>\n      {error && ('],
    [/      \{filteredSections && query\.trim\(\) && filteredSections\.length === 0 && \([\s\S]*?\n      \)}\n/, ""],
    ["    </div>\n  );\n}\n\nfunction ToolToggle", "      </ToolDirectory>\n    </div>\n  );\n}\n\nfunction ToolToggle"],
  ],
  "features/chat/messages/UsageFooter.tsx": [
    ["useId, useLayoutEffect, useRef", "useId, useLayoutEffect, useMemo, useRef"],
    ["import type { UsageSummary } from './usage-summary'", "import type { ReplyUsage } from './CourseCallDetails'"],
    ["{ turn: UsageSummary; session?: UsageSummary }", "ReplyUsage"],
    ["const summary = scope === 'session' && session ? session : turn",
      "const summary = useMemo(() => scope === 'session' && session ? (typeof session === 'function' ? session() : session) : turn, [scope, session, turn])"],
    ["compact.format(turn.total_tokens ?? 0)", "turn.courseCalls && turn.total_tokens == null ? '—' : compact.format(turn.total_tokens ?? 0)"],
    ["    place()\n    view.addEventListener", `    place()
    const observer = turn.courseCalls && view.ResizeObserver ? new view.ResizeObserver(place) : null
    if (panel.current) observer?.observe(panel.current)
    view.addEventListener`],
    ["      view.removeEventListener('resize', place)", "      observer?.disconnect()\n      view.removeEventListener('resize', place)"],
    ["}, [popupDocument, scope])", "}, [popupDocument, scope, turn.courseCalls])"],
  ],
};

export const courseReceiptPatches = {
  "features/chat/messages/UsageFooter.tsx": [
    ["const uncached = cacheKnown", `const calculatedMiss = !!summary.courseCalls && summary.courseUncachedInput == null &&
    summary.cache_input_tokens != null && shown.cache_read_input_tokens != null
  const uncached = calculatedMiss ? summary.cache_input_tokens! - shown.cache_read_input_tokens!
    : summary.courseCalls ? summary.courseUncachedInput : cacheKnown`],
    ["[t('Uncached input'), number(uncached)]", `[(calculatedMiss
      ? i18n.language.startsWith('zh') ? '未命中读取（按差额）' : 'Not read from cache (calculated)'
      : t('Uncached input')), number(uncached)]`],
  ],
};
