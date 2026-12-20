import { execFileSync, spawnSync } from "node:child_process";
import { mkdir, mkdtemp, readFile, readdir, realpath, rename, rm, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expansionPatches } from "./expansion-patches.mjs";
import { settingsRedesignPatches, settingsTestLocale, settingsWorkflow } from "./settings-redesign.mjs";
import { settingsSectionPatches } from "./settings-sections.mjs";
import { materialSettingsPatches } from "./material-settings.mjs";
import { assignmentPickerPatches, modelAssignmentPatches } from "./model-assignments.mjs";
import { providerModelPatches, providerRowPatches, providerControlPatches, providerTestPatches, providerSelectionPatches, providerUnifiedServicesPatches } from "./provider-models.mjs";
import { serviceWorkspacePatches } from "./service-workspace.mjs";
import { historyControlPatches, homeHistoryPatches } from "./home-history.mjs";
import { entrySpacingPatches } from "./entry-spacing.mjs";
import { dividedEntryPatches, interfacePatches, nestedEntrySpacing } from "./interface-patches.mjs";
import { companionReplyPatches, companionRefPatches } from "./companion-reply-patches.mjs";
import { interactionMotionPatches, tooltipTrackingPatches } from "./interaction-motion.mjs";
import { stableSwitchPatches, steadyMotionPatches } from "./steady-motion.mjs";
import { notePanelOnlyPatches, workbenchFinishPatches } from "./workbench-finish.mjs";
import { noteDrawerPatches, noteInteractionPatches } from "./note-interactions.mjs";
import { sharedShellPatches, workbenchContentPatches, workbenchEntries, workbenchPagePatches } from "./workbench-pages.mjs";
import { localLoadingPatches, sectionLoadingPatches } from "./local-loading.mjs";
import { readingInteractionPatches, readingPanelRefinements } from "./reading-interactions.mjs";
import { companionLayoutPatches, companionViewerPatches, readingCompanionPatches } from "./reading-companion.mjs";
import { readingSelectionPatches } from "./reading-selection.mjs";
import { readingTopicDetails, readingTopicPatches } from "./reading-topics.mjs";
import { noteAndMemoryMotionPatches, noteExitPatches, noteMotionRuntimePatches } from "./note-and-memory-motion.mjs";
import { readingAndMemoryRefinements, workbenchMotionPatches } from "./workbench-motion.mjs";
import { owlOnlyLoadingPatches, pageLoadingPatches } from "./page-loading.mjs";
import { conversationHistoryPatches, conversationHistoryRefinements } from "./conversation-history.mjs";
import { noteGenerationCopy, noteGenerationPatches, previousNoteGenerationPatches } from "./note-generation.mjs";
import { chatReplyFooterEdits, replyFooterPatches } from "./reply-footer.mjs";
import { courseDirectoryUsagePatches, courseReceiptPatches } from "./course-directory-usage.mjs";
import { inlineNotePatches, noteConversationPatches, notePanelInteractionPatches, noteQuestionPatches, noteFeedbackPatches, noteLeoIconPatches } from "./inline-note-thread.mjs";
import { settingsAutosaveCopy, settingsAutosavePatches } from "./settings-autosave.mjs";
import { brandLocale, owlAssetEdit, productAssetEdits, productBrandEdits, themeOwlMarkup } from "./product-brand.mjs";
import { settingsDrawerPatches } from "./settings-drawer.mjs";
import { courseReasoningPatches, modelWorkspacePatches } from "./model-workspace.mjs";
import { contextWindowPatches } from "./context-window.mjs";
import { previousUsageSettings, serviceUsagePatches, usageChannelPatches, usageSettingsPatches, usageSettingsPath } from "./usage-settings.mjs";
import { channelSetupPatches, providerChannelPatches } from "./provider-channels.mjs";
import { providerManagerPatches, unifiedProviderPatches } from "./provider-manager.mjs";

export const root = fileURLToPath(new URL("../../", import.meta.url));
export const upstream = resolve(root, ".local/upstream/DeepTutor-product");
const pin = "122cd9846e692fe8e5637815a626e906d4f7dc9c";
const git = (...args) =>
  execFileSync("git", ["-C", upstream, ...args], { encoding: "utf8", maxBuffer: 8_000_000 });
const nativePatches = ["native-study.patch", "course-surfaces.patch", "course-composer-stop.patch"];
const selectorPatches = ["course-model-selector.patch", "model-selector-motion.patch", "model-selector-loading.patch"];
const sharedNativePaths = [
  "features/settings/navigation/settings-pages.ts",
  "components/chat/home/ChatComposer.tsx",
  "components/chat/home/ComposerInput.tsx",
  "components/chat/home/ModelSelector.tsx",
  "components/chat/home/StandaloneComposer.tsx",
  "components/chat/home/StarterSuggestions.tsx",
  "components/chat/space/ChatSpaceMenu.tsx",
  "components/memory/MemorySection.tsx",
  "features/chat/components/ChatWorkspace.tsx",
  "features/settings/navigation/settings-nav.ts",
];
const nativePatchPath = (name) => fileURLToPath(new URL(name, import.meta.url));

function readBaseSources(paths) {
  const data = execFileSync("git", ["-C", upstream, "cat-file", "--batch"], {
    input: Array.from(paths, path => `HEAD:web/${path}\n`).join(""),
    maxBuffer: 64 * 1024 * 1024,
  });
  const sources = new Map();
  let offset = 0;
  for (const path of paths) {
    const newline = data.indexOf(10, offset);
    const header = data.toString("ascii", offset, newline).match(/^\w+ blob (\d+)$/);
    if (!header) throw Error(`Missing DeepTutor source: ${path}`);
    const end = newline + 1 + Number(header[1]);
    sources.set(path, data.toString("utf8", newline + 1, end).replaceAll("\r\n", "\n"));
    offset = end + 1;
  }
  return sources;
}

async function nativeSharedSources(sources) {
  const tempRoot = await realpath(tmpdir());
  const scratch = await mkdtemp(resolve(tempRoot, "leornian-web-overlay-"));
  const paths = sharedNativePaths.map(path => `web/${path}`);
  try {
    for (const path of sharedNativePaths) {
      const file = resolve(scratch, "web", path);
      await mkdir(dirname(file), { recursive: true });
      await writeFile(file, sources.get(path));
    }
    const versions = new Map(sharedNativePaths.map(path => [path, []]));
    for (const name of [...nativePatches, ...selectorPatches]) {
      execFileSync("git", ["apply", ...paths.map(path => `--include=${path}`), nativePatchPath(name)], { cwd: scratch });
      for (const path of sharedNativePaths) {
        versions.get(path).push((await readFile(resolve(scratch, "web", path), "utf8")).replaceAll("\r\n", "\n"));
      }
    }
    return versions;
  } finally {
    const resolved = await realpath(scratch);
    if (resolved !== scratch || dirname(resolved) !== tempRoot) throw Error("Unexpected native patch workspace");
    await rm(resolved, { recursive: true, force: true });
  }
}
const providerServicesPath = "components/settings/ProviderServices.tsx";
const courseServiceImport = ["import { inputClass, selectClass }", "import { ProviderCourseService } from '@/leornian/ProviderCourseService'\nimport { inputClass, selectClass }"];
const previousCourseCard = [courseServiceImport,
  ["        })}\n      </div>", "        })}\n        <ProviderCourseService key={source.id} providerId={source.id} />\n      </div>"],
];
const courseProviderFields = [
  ["export type CatalogProfile = {", "export type CatalogProfile = {\n  leornian_course_connections?: string[];"],
  ["export type CatalogConnection = {", "export type CatalogConnection = {\n  leornian_course_connections?: string[];"],
];
const previousProviderServices = [
  courseServiceImport,
  ["import { useTranslation }", "import { useEffect, useState } from 'react'\nimport { useTranslation }"],
  ["  const overrides =", `  const [course, setCourse] = useState<'llm' | 'embedding' | null>(null)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search), service = params.get('courseService')
    if (params.get('provider') === source.id && (service === 'llm' || service === 'embedding')) setCourse(service)
  }, [source.id])
  const overrides =`],
  ["className={`min-w-0 rounded-xl", "className={`${support.enabled && course === service ? 'sm:col-span-2' : ''} min-w-0 rounded-xl"],
  ["          )}\n            </div>", `          )}
              {support.enabled && (service === 'llm' || service === 'embedding') && (
                <ProviderCourseService providerId={source.id} service={service} open={course === service}
                  toggle={() => setCourse(current => current === service ? null : service)} />
              )}
            </div>`],
];
const materialProviderServices = [
    [courseServiceImport[0], "import { CourseMaterialServices, isCourseService, ProviderCourseService, type CourseService } from '@/leornian/ProviderCourseService'\nimport { inputClass, selectClass }"],
    previousProviderServices[1],
    ["  const overrides =", `  const [course, setCourse] = useState<CourseService | null>(null)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search), service = params.get('courseService')
    if (params.get('provider') === source.id && isCourseService(service)) setCourse(service)
  }, [source.id])
  const overrides =`],
    ...previousProviderServices.slice(3),
    ["        })}\n      </div>", `        })}
        <CourseMaterialServices source={source} open={course} onChange={onChange}
          toggle={service => setCourse(current => current === service ? null : service)} />
      </div>`],
];
const modelServiceLink = [
    ['import { ModelTestPanel }', 'import { CourseModelServiceLink } from "@/leornian/ProviderCourseService";\nimport { ModelTestPanel }'],
    ['{t("Manage provider connection")}\n            </Link>', '{t("Manage provider connection")}\n            </Link>\n            {provider && (service === "llm" || service === "task" || service === "embedding") && <CourseModelServiceLink providerId={provider.id} service={service === "task" ? "llm" : service} />}'],
];
const courseStudyCopy = [
  ["Programming Study", "编程学习"],
  ["Plan a programming route before the first lesson.", "先制定编程学习路线，再开始正式教学。"],
  ["Tell the tutor what you want to build or learn. Confirm the route before you start studying its lessons.", "告诉导师你想学什么或做什么。确认路线后，按节点进入正式教学。"],
  ["Discuss the goal and confirm the route", "讨论学习目标并确认路线"],
  ["Study each node with the programming tutor", "跟随编程导师逐节点学习"],
  ["Practice and run code in the course", "在课程中练习并运行代码"],
];
const embeddingUsageCopy = [
  "Programming courses use the default embedding model for authorized materials. Knowledge bases can select their own models.",
  "编程课程使用默认嵌入模型处理已授权的教材。知识库可各自选择嵌入模型。",
];
const previousStudyCopy = [...courseStudyCopy, ...settingsAutosaveCopy, embeddingUsageCopy];
const courseStudyTranslation = (language, rows = [...previousStudyCopy, ...noteGenerationCopy]) => {
  const anchor = language === "zh" ? '  "Mastery Path": "精通之路",' : '  "Mastery Path": "Mastery Path",';
  return [anchor, `${anchor}\n${rows.map(([en, zh]) => `  ${JSON.stringify(en)}: ${JSON.stringify(language === "zh" ? zh : en)},`).join("\n")}`];
};
const courseModelLink = [modelServiceLink[1][0], `${modelServiceLink[1][0]}\n            {provider && service === "embedding" && <CourseModelServiceLink providerId={provider.id} service="embedding" />}`];
const priorStudyTranslation = language => {
  const [anchor, replacement] = courseStudyTranslation(language);
  return [anchor, replacement.split("\n").slice(0, courseStudyCopy.length + 1).join("\n")];
};
const settingsPagePath = "components/settings/SettingsPageContent.tsx";
const settingsMainPath = "components/settings/SettingsMain.tsx";
const appShellPath = "components/layout/AppShell.tsx";
const workspaceMenuPath = "components/sidebar/WorkspaceMenu.tsx";
const workspaceSettingsLink = ['href="/settings" prefetch={false}', 'href="/settings/general"'];
const courseSettingsPage = [
  [`const VideoLearning = dynamic(
  () => import("@/features/settings/sections/VideoLearningSettingsSection"),
  { loading },
);
`, ""],
  ['  "video-learning": VideoLearning,\n', ""],
];
const providerServiceAddress = [
    ["import { inputClass, selectClass } from './shared'", "import { selectClass } from './shared'\nimport { RegistryField } from './RegistryControls'"],
    [`                    <label className="block space-y-1.5">
                      <span>{t('settings.providerServices.url')}</span>
                      <input
                        className={inputClass}
                        value={overrides[service]?.base_url ?? ''}
                        placeholder={t('settings.providerServices.inheritUrl')}
                        onChange={e =>
                          patch(service, { enabled: true, binding, base_url: e.target.value })
                        }
                      />
                    </label>`, `                    <RegistryField
                      label={t('settings.providerServices.url')}
                      commitOnBlur
                      value={overrides[service]?.base_url ?? ''}
                      placeholder={t('settings.providerServices.inheritUrl')}
                      onChange={base_url => patch(service, { enabled: true, binding, base_url })}
                    />`],
];
const previousEmbeddingProviderServices = materialProviderServices.map(([from, to]) => [
  from, to.replace("support.enabled && (service === 'llm' || service === 'embedding')", "support.enabled && service === 'embedding'"),
]);
const categoryNavigationPath = "components/sidebar/CategoryNavigation.tsx";
const previousCategoryNavigation = [
  ["  PartnersShelfIcon,\n", ""],
  [`const PartnerNavigation = dynamic(() =>
  import('./PartnerNavigation').then(module => module.PartnerNavigation)
)
`, ""],
  ["  { id: 'partners', label: 'navigation.partners', icon: PartnersShelfIcon, href: '/partners', account: true },\n", ""],
  ["['partners', 'learning'].includes(nav.category)", "nav.category === 'learning'"],
  [`      {(nav.category === 'partners' || nav.visited.includes('partners')) && (
        <div hidden={nav.category !== 'partners'} className="dt-category-panel">
          <PartnerNavigation active={nav.category === 'partners'} />
        </div>
      )}
`, ""],
];
const sidebarShellPath = "components/sidebar/SidebarShell.tsx";
const previousSidebarShell = [
  [
    "import { useSidebarResize",
    'import { ProgrammingLinks } from "@/leornian/Programming";\nimport { useSidebarResize',
  ],
  [
    "{homeSlot ? homeSlot(true)",
    "{!bodySlot && <ProgrammingLinks compact />}\n        {homeSlot ? homeSlot(true)",
  ],
  [
    "{homeSlot ? homeSlot(false)",
    "{!bodySlot && <ProgrammingLinks />}\n      {homeSlot ? homeSlot(false)",
  ],
];
const classicSidebarPath = "features/ui-layout/classic/ClassicSidebarShell.tsx";
const previousClassicSidebar = [
  ["import { SidebarHome, SidebarNav }",
    'import { ProgrammingLinks } from "@/leornian/Programming";\nimport { SidebarHome, SidebarNav }'],
  ["<SidebarNav\n            collapsed", "<ProgrammingLinks compact />\n          <SidebarNav\n            collapsed"],
  ["<SidebarNav\n          scrollRef=", "<ProgrammingLinks />\n        <SidebarNav\n          scrollRef="],
];
const previousPageSections = [
  ["import { CalendarDays }", "import { coursePages } from '@/leornian/programming-pages'\nimport { CalendarDays }"],
  ["        ...LEARNING_SURFACES.filter", "        ...(surfaceAllowed('chat') ? coursePages.slice(1) : []),\n        ...LEARNING_SURFACES.filter"],
];
const existingClipRedirects = '      // Existing clips used the singular URL;';
const oldCourseRedirects = `      ...(process.env.LEORNIAN_PROJECT_ROOT ? [
        { source: "/learning/mastery/:path*", destination: "/programming/study", permanent: false },
        { source: "/mastery/:path*", destination: "/programming/study", permanent: false },
      ] : []),
${existingClipRedirects}`;
const migratedSidebarShell = [
  ...previousSidebarShell,
  ['import { isLearningSession } from "@/lib/navigation";\n', ""],
  ['import type { LearningSessions } from "@/components/sidebar/LearningNavigation";\n', ""],
  [`  // The product shell files learning conversations under Learning only; an
  // embedded body (the /preview demo) brings its own lists.
`, ""],
  [`  const visibleSessions = bodySlot ? listed : listed.filter((session) => !isLearningSession(session));

  // Learning conversations are filed under the record they were held in; the
  // learning shelf draws them with the same rows and actions as these.
  const learningSessions: LearningSessions | undefined =
    !bodySlot && showSessions && onSelectSession && onRenameSession && onDeleteSession && onOrganizeSession
      ? {
          rows: listed.filter(isLearningSession),
          activeSessionId,
          render: (rows) => (
            <OrganizedSessionList
              sessions={rows}
              workspaces={workspaces}
              nested={false}
              times
              activeSessionId={activeSessionId}
              liveSessionIds={liveSessionIds}
              onSelect={(sessionId) => {
                drawer?.close();
                return onSelectSession(sessionId);
              }}
              onRename={onRenameSession}
              onDelete={onDeleteSession}
              onOrganize={onOrganizeSession}
            />
          ),
        }
      : undefined;

`, ""],
  ["visibleSessions.length", "listed.length"],
  ["sessions={visibleSessions}", "sessions={listed}"],
  [`      {/* Partner previews stay visible while their conversation list scrolls. */}
      <div
        ref={recentsScrollRef}
        className={\`min-h-0 flex-1 \${!bodySlot && ["partners", "learning"].includes(categoryNav.category) ? "overflow-hidden" : "overflow-y-auto overscroll-contain pb-2"}\`}
      >`, `      <div ref={recentsScrollRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-2">`],
  [" learningSessions={learningSessions}", ""],
];
const chatBubbleEdits = [
  ['import { LearningText } from "@/components/common/LearningText";', 'import { LearningText } from "@/components/common/LearningText";\nimport { ChatUserBubble, ChatUserText } from "@/leornian/ChatUserBubble";'],
  [`          <div
            data-turn-bubble="true"
            className="rounded-2xl bg-[var(--secondary)] px-4 py-2.5 text-[14px] leading-relaxed text-[var(--foreground)] shadow-sm"
          >`, "          <ChatUserBubble>"],
  [`            <div dir="auto" className="whitespace-pre-wrap"><LearningText size={14}>{msg.content}</LearningText></div>
          </div>`, `            <ChatUserText>{msg.content}</ChatUserText>
          </ChatUserBubble>`],
];
const conversationProse = ':where([data-chat-message-role="assistant"]) [role="article"] > .prose.learning-text';
const conversationBodyText = `:where([data-chat-message-role="user"]) [data-turn-bubble] > [dir="auto"] > .learning-text,
${conversationProse} :where(p, li, blockquote, td)`;
const firstConversationTypography = [
  [".learning-text h1 {", `${conversationBodyText} {
  font-weight: 500;
  -webkit-text-stroke-width: 0.15px;
}

${conversationProse} :where(pre, code, .katex) {
  -webkit-text-stroke-width: 0;
}

.learning-text h1 {`],
];
const previousConversationTypography = [
  ...["ja", "ko", "zh-Hant", "zh-TW"].map(language => {
    const sans = `.font-sans:lang(${language})`;
    return [sans, `${conversationProse}:lang(${language}),\n${sans}`];
  }),
  [".learning-text h1 {", `${conversationProse} {
  @apply font-sans;
}

${conversationBodyText} {
  font-weight: 450;
}

.learning-text h1 {`],
];
const layoutIntegration = [
  [
    "import ToastViewport",
    'import { MaterialNoticeBridge } from "@/leornian/Programming";\nimport ToastViewport',
  ],
  ["<ToastViewport />", "<ToastViewport />\n          <MaterialNoticeBridge />"],
];
const traceIntegration = [
  ["  summary,\n  agentName,\n  answerer,", "  summary,\n  statusLabel,\n  agentName,\n  answerer,"],
  ["  summary?: ReactNode;\n  // Who", "  summary?: ReactNode;\n  statusLabel?: string;\n  // Who"],
  ["  const label =\n    getExploreContextStatusLabel", "  const label =\n    statusLabel ??\n    getExploreContextStatusLabel"],
  ["  onTraceToggle,\n  traceBounds,", "  onTraceToggle,\n  traceOpen,\n  statusLabel,\n  traceBounds,"],
  ["  onTraceToggle?: (open: boolean) => void;", "  onTraceToggle?: (open: boolean) => void;\n  traceOpen?: boolean;\n  statusLabel?: string;"],
  ["    expandable && (userOpen ??", "    expandable && (traceOpen ?? userOpen ??"],
  ["        summary={processSummary}\n        agentName", "        summary={processSummary}\n        statusLabel={statusLabel}\n        agentName"],
];
const courseReplyActivityPatches = {
  "features/chat/trace/TracePresentation.tsx": [
    [/statusLabel\?: string;/g, "statusLabel?: string | null;", 2],
    ["    statusLabel ??\n", "    statusLabel === null ? null : statusLabel ??\n"],
  ],
  "components/activity/ActivityHeader.tsx": [
    ['import type { ReactNode } from "react";',
      'import type { ReactNode } from "react";\nimport { useTranslation } from "react-i18next";'],
    ['  const breathing = settled', '  const { t } = useTranslation();\n  const durationOnly = label === null;\n  const breathing = settled'],
    ['      <span className={breathing}>{label}</span>', '      {!durationOnly && <span className={breathing}>{label}</span>}'],
    ['          · {duration}', '          {!durationOnly && "· "}{duration}'],
    ['        aria-live="polite"',
      '        aria-label={durationOnly ? [t("Activity"), duration].filter(Boolean).join(" · ") : undefined}\n        aria-live={durationOnly ? "off" : "polite"}'],
    ['<div role="status" aria-live="polite"',
      '<div role={durationOnly ? undefined : "status"} aria-live={durationOnly ? undefined : "polite"}'],
  ],
};
const replyTimerPatches = {
  "features/chat/trace/TracePresentation.tsx": [
    ["        statusLabel={statusLabel}\n        agentName={agentName}",
      "        statusLabel={statusLabel ?? null}\n        agentName={agentName}"],
    ['        lead={<span className="dt-answerer-name">{answerer.name}</span>}\n        label={doing}',
      '        lead={<span className={label === null ? "sr-only" : "dt-answerer-name"}>{answerer.name}</span>}\n        label={label === null ? null : doing}'],
  ],
  "components/activity/ActivityHeader.tsx": [
    ["      {summary ? (", "      {!durationOnly && summary ? ("],
    ['aria-label={durationOnly ? [t("Activity"), duration]',
      'aria-label={durationOnly && !lead ? [t("Activity"), duration]'],
    ['<div role={durationOnly ? undefined : "status"} aria-live={durationOnly ? undefined : "polite"}',
      '<div role="status" aria-live={durationOnly ? "off" : "polite"}'],
  ],
  "components/quiz/QuizFollowupTabBody.tsx": [
    ["      <StreamingStatus\n        events={message.events ?? []}",
      "      <StreamingStatus\n        statusLabel={null}\n        events={message.events ?? []}"],
  ],
};
const thinkingCardIntegration = [
  ["  closed: boolean;\n}", "  closed: boolean;\n  allowHtml?: boolean;\n}"],
  ["  closed,\n}: ModelThinkingCardProps)", "  closed,\n  allowHtml,\n}: ModelThinkingCardProps)"],
  ['<MarkdownRenderer content={content} variant="trace" />',
    '<MarkdownRenderer content={content} variant="trace" allowHtml={allowHtml} />'],
];
const viewerPath = "components/chat/home/SessionViewerPanel.tsx";
const activityHeaderPatches = {
  [viewerPath]: [
    ["  ArrowLeft,\n", ""],
    ["            onOpenAttachment={openFileTab}\n            onClose={onClose}", "            onOpenAttachment={openFileTab}"],
    ["  onOpenAttachment,\n  onClose,\n}: {", "  onOpenAttachment,\n}: {"],
    ["  onOpenAttachment: (a: MessageAttachment) => void;\n  onClose: () => void;\n}) {\n  const { t } = useTranslation();",
      "  onOpenAttachment: (a: MessageAttachment) => void;\n}) {"],
    [/      <div className="sticky top-0 z-10 -mx-3 flex justify-start [^\n]+>\n        <button[^>]+aria-label=\{t\("Back to conversation"\)\}[\s\S]*?<\/button>\n      <\/div>\n/, ""],
  ],
  "tests/session-viewer-panel.spec.tsx": [
    ["keeps an explicit return to the conversation inside the Activity view", "closes Activity from the viewer header without a second return button"],
    [/  const back = await screen\.findByRole[\s\S]*?  fireEvent\.click\(back\);/, `  const close = await screen.findByRole("button", { name: "Close viewer" });
  expect(screen.queryByRole("button", { name: "Back to conversation" })).toBeNull();
  fireEvent.click(close);`],
  ],
  "tests/viewer-launcher.spec.tsx": [
    ['expect(await screen.findByRole("button", { name: "Back to conversation" })).toBeVisible();',
      'expect(screen.queryByRole("button", { name: "Back to conversation" })).toBeNull();'],
  ],
};
const outlinePath = "components/space/learning/StudyOutline.tsx";
const studySessionViewerEdits = [
  ["  sessionKey?: string;", "  sessionKey?: string;\n  noteScope?: string;\n  allowNewTabs?: boolean;"],
  ["    sessionKey,\n    reboundFromKey", "    sessionKey,\n    noteScope,\n    allowNewTabs = true,\n    reboundFromKey"],
  ["        onNewTab={openNewTab}", "        onNewTab={allowNewTabs ? openNewTab : undefined}"],
  ['            key={`${activeTab.id}:${sessionId ?? "pending"}`}', '            key={`${activeTab.id}:${sessionId ?? "pending"}`}\n            scope={noteScope}'],
  ["  onNewTab: () => void;", "  onNewTab?: () => void;"],
  ['      <Tooltip label={t("New tab")} side="bottom">', '      {onNewTab && <Tooltip label={t("New tab")} side="bottom">'],
  ['      </Tooltip>\n      <Tooltip label={t("Close viewer")}', '      </Tooltip>}\n      <Tooltip label={t("Close viewer")}'],
];
const outlineCollapseEdits = [
  ["  onToggleCollapsed: () => void;", "  onToggleCollapsed?: () => void;"],
  ["  if (collapsed) {", "  if (collapsed && onToggleCollapsed) {"],
  ['          <Tooltip label={t("Hide outline")}>', '          {onToggleCollapsed && <Tooltip label={t("Hide outline")}>'],
  ["          </Tooltip>\n        </div>", "          </Tooltip>}\n        </div>"],
];
const outlineDetailEdits = [
  ['import { ChevronsLeft', 'import type { ReactNode } from "react";\nimport { ChevronsLeft'],
  ["  progressLabel,\n", "  progressLabel,\n  showModuleHeading = true,\n  renderPointDetail,\n"],
  ["  progressLabel?: string;\n", "  progressLabel?: string;\n  showModuleHeading?: boolean;\n  renderPointDetail?: (id: string) => ReactNode;\n"],
  ['            <div className="flex items-baseline gap-2">', '            {showModuleHeading && <div className="flex items-baseline gap-2">'],
  ["                {module.name}\n              </h2>\n            </div>", "                {module.name}\n              </h2>\n            </div>}"],
  ["                          justMastered\n                            ? \"font-medium text-[var(--foreground)]\"\n                            : current",
    "                          renderPointDetail\n                            ? \"font-semibold text-foreground\"\n                            : justMastered\n                              ? \"font-medium text-[var(--foreground)]\"\n                              : current"],
  ["                    </PointRow>\n                  </li>", "                    </PointRow>\n                    {renderPointDetail?.(point.id)}\n                  </li>"],
];
const patches = {
  ...noteGenerationPatches,
  ...replyFooterPatches,
  ...settingsAutosavePatches,
  [settingsPagePath]: [...courseSettingsPage, ...settingsAutosavePatches[settingsPagePath]],
  [settingsMainPath]: [
    ...settingsAutosavePatches[settingsMainPath],
    ["py-1.5 text-[13px] font-medium text-foreground", "py-1.5 text-[length:var(--leornian-sidebar-entry-size)] font-medium text-foreground"],
  ],
  "components/settings/SettingsNav.tsx": [
    ["pr-7 text-[13px]", "pr-7 text-[length:var(--leornian-sidebar-list-size)]"],
    ["pt-5 text-[12px]", "pt-5 text-[length:var(--leornian-sidebar-section-size)]"],
    ["py-2 text-[13px]", "py-2 text-[length:var(--leornian-sidebar-entry-size)]"],
    ["py-5 text-[13px]", "py-5 text-[length:var(--leornian-sidebar-hint-size)]"],
  ],
  [viewerPath]: [
    ...studySessionViewerEdits,
    ["  useImperativeHandle,\n", "  useImperativeHandle,\n  useLayoutEffect,\n"],
    ["  Loader2,\n", "  Loader2,\n  Map as MapIcon,\n"],
    ['  | { kind: "markdown-note"; id: string; label: string }', '  | { kind: "markdown-note"; id: string; label: string; pinned?: true }\n  | { kind: "study-outline"; id: string; label: string; pinned: true }'],
    ["  openMarkdownNoteTab(): void;", "  openMarkdownNoteTab(): void;\n  focusStudyOutline?(): void;"],
    ["  allowNewTabs?: boolean;", `  allowNewTabs?: boolean;
  studyOutline?: { label: string; content: ReactNode; onActiveChange: (active: boolean) => void };`],
    ['const markdownNoteTabId = "markdown-note";', 'const markdownNoteTabId = "markdown-note";\nconst studyOutlineTabId = "study-outline";'],
    ['    case "markdown-note":\n      return NotebookPen;', '    case "markdown-note":\n      return NotebookPen;\n    case "study-outline":\n      return MapIcon;'],
    ["    allowNewTabs = true,\n", "    allowNewTabs = true,\n    studyOutline,\n"],
    ['  const openMarkdownNoteTab = useCallback(() => {\n    setTabs', `  const hasStudyOutline = !!studyOutline;
  const pinStudyNote = hasStudyOutline && sessionId !== null;
  const openMarkdownNoteTab = useCallback(() => {
    if (pinStudyNote) {
      setActiveTabId(markdownNoteTabId);
      onAutoOpen();
      return;
    }
    setTabs`],
    ["  }, [onAutoOpen, t]);\n\n  const openQuizFollowupTab", "  }, [onAutoOpen, pinStudyNote, t]);\n\n  const openQuizFollowupTab"],
    ["  const closeTab = useCallback(", `  const focusStudyOutline = useCallback(() => {
    setActiveTabId(studyOutlineTabId);
    onAutoOpen();
  }, [onAutoOpen]);

  const closeTab = useCallback(`],
    ["      focusActivityHome,\n    }),", "      focusActivityHome,\n      focusStudyOutline: hasStudyOutline ? focusStudyOutline : undefined,\n    }),"],
    ["      focusActivityHome,\n    ],", "      focusActivityHome,\n      focusStudyOutline,\n      hasStudyOutline,\n    ],"],
    ["  const activeTab = tabs.find((tab) => tab.id === activeTabId) ?? null;", `  const outlineTab: ViewerTab | null = studyOutline
    ? { kind: "study-outline", id: studyOutlineTabId, label: studyOutline.label, pinned: true }
    : null;
  const noteTab: ViewerTab | null = pinStudyNote
    ? { kind: "markdown-note", id: markdownNoteTabId, label: t("Markdown note"), pinned: true }
    : null;
  const showActivityHome = !hasStudyOutline || pinStudyNote;
  const panelTabs = outlineTab ? [...(noteTab ? [outlineTab, noteTab] : [outlineTab]), ...tabs] : tabs;
  const activeTab = panelTabs.find((tab) => tab.id === activeTabId) ?? (showActivityHome ? null : outlineTab);
  const outlineActive = activeTab?.kind === "study-outline";
  const onOutlineActiveChange = studyOutline?.onActiveChange;
  useLayoutEffect(() => {
    onOutlineActiveChange?.(outlineActive);
  }, [onOutlineActiveChange, outlineActive]);`],
    ["        tabs={tabs}\n        activeTabId={activeTabId}", "        tabs={panelTabs}\n        activeTabId={activeTab?.id ?? null}\n        showActivityHome={showActivityHome}"],
    ['        {activeTab?.kind === "file" ? (', '        {outlineActive ? (\n          studyOutline?.content\n        ) : activeTab?.kind === "file" ? ('],
    ["  homeActive,\n  onSelectHome,", "  homeActive,\n  showActivityHome,\n  onSelectHome,"],
    ["  homeActive: boolean;\n", "  homeActive: boolean;\n  showActivityHome: boolean;\n"],
    ['        <button\n          type="button"\n          onClick={onSelectHome}', '        {showActivityHome && <button\n          type="button"\n          onClick={onSelectHome}'],
    ['          <span>{t("Activity")}</span>\n        </button>', '          <span>{t("Activity")}</span>\n        </button>}'],
    ["          const Icon = tabIcon(tab);\n", '          const Icon = tabIcon(tab);\n          const pinned = "pinned" in tab && tab.pinned;\n'],
    ['rounded-lg pl-2.5 pr-1 text-left ${TAB_FOCUS}', 'rounded-lg pl-2.5 text-left ${pinned ? "pr-2.5" : "pr-1"} ${TAB_FOCUS}'],
    ['              <Tooltip label={t("Close tab")} side="bottom">', '              {!pinned && <Tooltip label={t("Close tab")} side="bottom">'],
    ["              </Tooltip>\n            </div>", "              </Tooltip>}\n            </div>"],
  ],
  "components/chat/home/LazySessionViewerPanel.tsx": [
    ["      focusActivityHome: () => callPanel((panel) => panel.focusActivityHome()),",
      "      focusActivityHome: () => callPanel((panel) => panel.focusActivityHome()),\n      focusStudyOutline: () => callPanel((panel) => panel.focusStudyOutline?.()),"],
  ],
  "components/chat/home/ChatMarkdownNoteTab.tsx": [
    ["({ sessionId }: { sessionId: string | null })", "({ sessionId, scope }: { sessionId: string | null; scope?: string })"],
    ["  const owner =\n", "  const principal =\n"],
    ["  const [recoverable, setRecoverable]", "  const owner = principal && scope ? `${principal}:${scope}` : principal\n  const [recoverable, setRecoverable]"],
  ],
  "components/notebook/NotebookRecordRow.tsx": [
    ['import { favoriteRecordRoute }', 'import { programmingLabels, studyFavoriteSource } from "@/leornian/programming-pages";\nimport { favoriteRecordRoute }'],
    ["  onOpenSession: (sessionId: string)", "  onOpenSession: (sessionId: string, source: unknown)"],
    ["  const canOpenSession", "  const sessionSource = record.metadata?.source;\n  const canOpenSession"],
    ["onClick={() => onOpenSession(sessionId)}", "onClick={() => onOpenSession(sessionId, sessionSource)}"],
    ['{t("Open chat session")}', '{sessionSource === studyFavoriteSource ? programmingLabels(i18n.language).openStudy : t("Open chat session")}'],
  ],
  "components/notebook/NotebookConsole.tsx": [
    ['import { useRouter }', 'import { useOpenCourseLocation } from "@/leornian/course-navigation";\nimport { studyConversationHref, studyFavoriteSource } from "@/leornian/programming-pages";\nimport { useRouter }'],
    [`  const openSession = useCallback(
    (sessionId: string) =>
      router.push(\`/chat/\${encodeURIComponent(sessionId)}\`),
    [router],
  );`, `  const openStudy = useOpenCourseLocation();
  const openSession = useCallback(
    (sessionId: string, source: unknown) => {
      if (source === studyFavoriteSource) openStudy(studyConversationHref(sessionId));
      else router.push(\`/chat/\${encodeURIComponent(sessionId)}\`);
    },
    [router, openStudy],
  );`],
  ],
  [outlinePath]: [
    ['import type { MapKnowledgePoint, MasteryTopic } from "@/lib/learning-api";', `import type { MapKnowledgePoint, MasteryTopic } from "@/lib/learning-api";

type OutlinePoint = Pick<MapKnowledgePoint, "id" | "name" | "status">;
type OutlineTopic = {
  map: {
    counts: Pick<MasteryTopic["map"]["counts"], "mastered" | "total">;
    modules: { id: string; name: string; knowledge_points: OutlinePoint[] }[];
  };
};`],
    ["  point: MapKnowledgePoint;", "  point: OutlinePoint;"],
    [`  onToggleCollapsed,
}: {
  topic: MasteryTopic;
  /** The waypoint the tutor is on — highlighted, never a link. */`, `  onToggleCollapsed,
  onOpenPoint,
  isPointDisabled,
  progressLabel,
}: {
  topic: OutlineTopic;`],
    ["  onToggleCollapsed: () => void;", `  onToggleCollapsed: () => void;
  onOpenPoint?: (id: string) => void;
  isPointDisabled?: (id: string) => boolean;
  progressLabel?: string;`],
    ['<span className="text-[10.5px] tabular-nums text-[var(--muted-foreground)]/55">',
      '<span title={progressLabel} className="text-[10.5px] tabular-nums text-[var(--muted-foreground)]/55">'],
    ["                const justMastered = point.id === justMasteredId;", `                const justMastered = point.id === justMasteredId;
                const isAction = !!onOpenPoint && !current;
                const PointRow = isAction ? "button" : "div";`],
    ['                    <div\n                      className={`flex items-start gap-2 rounded-md py-[5px] pl-[18px] pr-2 ${',
      `                    <PointRow
                      type={isAction ? "button" : undefined}
                      disabled={isAction && isPointDisabled?.(point.id)}
                      onClick={isAction ? () => onOpenPoint?.(point.id) : undefined}
                      aria-current={current ? "step" : undefined}
                      className={\`flex items-start gap-2 rounded-md py-[5px] pl-[18px] pr-2 \${isAction ? "w-full text-start enabled:hover:bg-[var(--muted)]" : ""} \${`],
    ["                    </div>\n                  </li>", "                    </PointRow>\n                  </li>"],
    ...outlineCollapseEdits,
    ...outlineDetailEdits,
  ],
  "features/chat/messages/ChatMessageList.tsx": [...chatBubbleEdits, ...chatReplyFooterEdits],
  "lib/model-catalog-types.ts": [
    ...courseProviderFields,
    ["Partial<Record<ServiceName, ProviderServiceOverride>>", 'Partial<Record<ServiceName | "ocr" | "rerank", ProviderServiceOverride>>'],
  ],
  [providerServicesPath]: [
    [courseServiceImport[0], "import { CourseMaterialServices, isCourseService, type CourseService } from '@/leornian/ProviderCourseService'\nimport { inputClass, selectClass }"],
    ...materialProviderServices.slice(1, 3),
    materialProviderServices.at(-1),
    ...providerServiceAddress,
  ],
  "features/settings/sections/models/SearchSettingsSection.tsx": [
    ['import { WebFetchBackendCard } from "@/components/settings/WebFetchBackendCard";\n', ""],
    ["      <WebFetchBackendCard />\n", ""],
  ],
  "components/learning/surfaces.ts": [
    ["BOOKS_HOME, MASTERY_HOME, PRACTICE_HOME, READING_HOME", "BOOKS_HOME, PRACTICE_HOME, READING_HOME"],
    ["export interface LearningSurface", "import { studyHref } from '@/leornian/programming-pages'\n\nexport interface LearningSurface"],
    [`    href: MASTERY_HOME,
    title: 'Mastery Path',
    description: 'Learn through a living mastery map',
    intro:
      'Say what you want to master. You and the tutor settle the outline together, and it becomes a map of knowledge points to work through.',
    highlights: [
      'The outline is agreed in conversation before study begins',
      'Each knowledge point tracks its own mastery',
      'Reviews fall due on their own schedule',
    ],`, `    href: studyHref,
    title: '${courseStudyCopy[0][0]}',
    description: '${courseStudyCopy[1][0]}',
    intro: '${courseStudyCopy[2][0]}',
    highlights: [
      '${courseStudyCopy[3][0]}',
      '${courseStudyCopy[4][0]}',
      '${courseStudyCopy[5][0]}',
    ],`],
  ],
  "components/learning/LearningDashboard.tsx": [
    ["map(surface => <button key={surface.kind}", "map(surface => 'href' in surface && surface.kind === 'mastery' ? <Link key={surface.kind} href={scopedUrl(surface.href)} className=\"rounded-full px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-muted/60\">{t(surface.title)}</Link> : <button key={surface.kind}"],
  ],
  "components/learning/NewLearningPage.tsx": [
    ["navigateTask(`${item.href}?create=1`, router.push)", "navigateTask(item.kind === 'mastery' ? `${item.href}#/c/new` : `${item.href}?create=1`, router.push)"],
  ],
  "hooks/useLearningIndex.ts": [
    ["const CACHE_KEY = 'navigation:learning-index'", "const CACHE_KEY = 'navigation:course-learning-index'"],
    ["const rows = payload.sources[kind] ?? []", "const rows = kind === 'mastery' ? [] : payload.sources[kind] ?? []"],
    ["setFailed(payload.failed)", "setFailed(payload.failed.filter(kind => kind !== 'mastery'))"],
    ["setFailed(Object.keys(EMPTY) as LearningKind[])", "setFailed((Object.keys(EMPTY) as LearningKind[]).filter(kind => kind !== 'mastery'))"],
  ],
  "locales/zh/app.json": [courseStudyTranslation("zh")],
  "locales/en/app.json": [courseStudyTranslation("en")],
  "app/(utility)/settings/progress/page.tsx": [
    ["import { FeaturePage,", 'import { CourseProgressPanel } from "@/leornian/CourseSettings";\nimport { FeaturePage,'],
    ["      {error ? (", '      <CourseProgressPanel />\n      <h2 className="mt-8 text-base font-semibold">{t("Reading progress")}</h2>\n      {error ? ('],
  ],
  "features/settings/sections/MemorySettingsSection.tsx": [
    ["import { apiFetch,", 'import { CourseMemoryPanel } from "@/leornian/CourseSettings";\nimport { apiFetch,'],
    ["export default function MemorySettingsPage() {", 'export default function MemorySettingsPage() {\n  return <><CourseMemoryPanel /><DTMemorySettings /></>;\n}\n\nfunction DTMemorySettings() {'],
  ],
  ...usageSettingsPatches,
  "app/(settings)/settings/[section]/page.tsx": [
    ["import SettingsPageContent", 'import { CourseSettingsExtras } from "@/leornian/CourseSettingsExtras";\nimport SettingsPageContent'],
    ["return <SettingsPageContent section={section} />;", "return <><SettingsPageContent section={section} /><CourseSettingsExtras section={section} /></>;"],
  ],
  "features/settings/sections/NetworkSettingsSection.tsx": [
    ["export default function NetworkSettingsPage() {", `import { LeornianNetwork } from "@/leornian/LeornianNetwork";

export default function NetworkSettingsPage() {
  return <LeornianNetwork />;
}

export function UpstreamNetworkSettingsPage() {`],
  ],
  "lib/backend-runtime-config.ts": [
    ["  const privateBase", "  const leornian = nonEmpty(env.LEORNIAN_API_URL);\n  if (leornian) return leornian;\n  const privateBase"],
  ],
  "lib/backend-forward.ts": [
    ["  return headers;", `  headers.delete("x-leornian-workspace");
  const key = process.env.LEORNIAN_WORKSPACE_KEY;
  if (key) headers.set("x-leornian-workspace", key);
  return headers;`],
  ],
  "proxy.ts": [
    ["      new URL(CODEX_CALLBACK_API_PATH + search, API_BASE_URL),", `      new URL(CODEX_CALLBACK_API_PATH + search, API_BASE_URL),
      { request: { headers: prepareBackendForwardHeaders(req.headers) } },`],
  ],
  "components/workspaces/WorkspaceNavigation.tsx": [
    ["  const router = useRouter()\n  const pathname", "  const pathname"],
    ["    router.replace(scopedUrl(", "    if (window.location.pathname !== pathname || workspaceIdOf(new URLSearchParams(window.location.search)) !== null) return\n    window.history.replaceState(null, '', scopedUrl("],
    ["  }, [named, pathname, router])", "  }, [named, pathname])"],
  ],
  "components/sidebar/NavigationPrimitives.tsx": [
    ["        prefetch={false}\n        onClick", "        onClick"],
    ["        prefetch={false}\n        aria-current", "        aria-current"],
  ],
  [appShellPath]: [
    ["max-md:duration-200 max-md:ease-out", "max-md:duration-[var(--viewer-dur)] max-md:ease-[var(--viewer-ease)]"],
  ],
  [workspaceMenuPath]: [
    workspaceSettingsLink,
    ["WorkspaceChoiceList({ onChoose }: { onChoose?: () => void })",
      "WorkspaceChoiceList({ onChoose, showManagement = true }: { onChoose?: () => void; showManagement?: boolean })"],
    [/      <Link role="menuitem" href="\/settings\/workspace"[\s\S]+?<\/Link>/,
      "      {showManagement && (\n$&\n      )}"],
  ],
  "hooks/useModules.ts": [
    ["let pending: Promise<ModuleStatus[]> | null = null", "let lastInventory: ModuleStatus[] | null = null\nlet pending: Promise<ModuleStatus[]> | null = null"],
    ["    pending = apiFetch(", "    const request = apiFetch("],
    ["        return result.modules", "        if (pending === request) lastInventory = result.modules\n        return result.modules"],
    ["      })\n  }\n  return pending", "      })\n      .catch(error => { if (pending === request) { pending = null; lastInventory = null }; throw error })\n    pending = request\n  }\n  return pending"],
    ["useState<ModuleStatus[] | null>(null)", "useState<ModuleStatus[] | null>(() => lastInventory)"],
  ],
  "next.config.js": [
    ["  experimental: {", "  experimental: {\n    // Reuse recently visited route shells. Workspace data and permission checks stay live.\n    staleTimes: { dynamic: 60 },"],
    ['  output: "standalone",', '  output: process.env.LEORNIAN_PROJECT_ROOT ? undefined : "standalone",'],
    ['destination: "/chat", permanent: false', 'destination: process.env.LEORNIAN_PROJECT_ROOT ? "/programming/study" : "/chat", permanent: false'],
    [existingClipRedirects, oldCourseRedirects.replace('        { source: "/learning/mastery', `        { source: "/learning", destination: "/programming/study", permanent: false },
        { source: "/learning/new", destination: "/programming/study#/c/new", permanent: false },
        { source: "/learning/mastery`)],
    ['output: process.env.LEORNIAN_PROJECT_ROOT ? undefined : "standalone"',
      'output: process.env.LEORNIAN_PROJECT_ROOT && !process.env.LEORNIAN_NATIVE_BUILD ? undefined : "standalone"'],
  ],
  "scripts/build.mjs": [
    ["if (status === 0 && !isVercel) packageStandaloneAssets", "if (status === 0 && !isVercel && !process.env.LEORNIAN_PROJECT_ROOT) packageStandaloneAssets"],
    ["!isVercel && !process.env.LEORNIAN_PROJECT_ROOT) packageStandaloneAssets",
      "!isVercel && (!process.env.LEORNIAN_PROJECT_ROOT || process.env.LEORNIAN_NATIVE_BUILD)) packageStandaloneAssets"],
  ],
  "lib/navigation.ts": [
    ["    pathname === '/learning' ||", "    under(pathname, '/programming') ||\n    pathname === '/learning' ||"],
  ],
  "components/sidebar/page-sections.ts": [
    ["import { CalendarDays } from 'lucide-react'\nimport { Columns3, LayoutGrid, MessageCircle, PenLine, Plus, type LucideIcon } from 'lucide-react'",
      "import { Briefcase, Layers, MessageCircle, type LucideIcon } from 'lucide-react'"],
    ["import { LEARNING_SURFACES } from '@/components/learning/surfaces'",
      "import { bankHref, programmingLabels, studyHref, workbenchPages } from '@/leornian/programming-pages'"],
    ["id: 'home' | 'learning' | 'resources' | 'partners' | 'personalization'",
      "id: 'home' | 'workbench' | 'bank' | 'resources' | 'partners' | 'personalization'"],
    [`  const surfaceAllowed = (kind: string) =>
    !allowedSurfaces || allowedSurfaces.includes(kind === 'mastery' || kind === 'practice' ? 'chat' : kind)`,
      `  const chatAllowed = navVisibleUnderPolicy('/chat', allowedSurfaces)
  const language = zh ? 'zh' : 'en'
  const labels = programmingLabels(language)`],
    [`      pages: [
        { href: '/chat', label: t('Chat'), icon: MessageCircle },
        { href: '/calendar', label: t('Calendar'), icon: CalendarDays, account: true },
        { href: '/kanban', label: t('Task Board'), icon: Columns3 },
        { href: '/co-writer', label: t('Co-Writer'), icon: PenLine },
      ].filter(page => navVisibleUnderPolicy(page.href, allowedSurfaces)),
    },
    {
      id: 'learning',
      label: t('navigation.learning'),
      icon: LearningShelfIcon,
      pages: [
        { href: '/learning/new', label: t('navigation.createLearning'), icon: Plus },
        { href: '/learning', label: t('navigation.allLearning'), icon: LayoutGrid },
        ...LEARNING_SURFACES.filter(surface => surfaceAllowed(surface.kind)).map(surface => ({
          href: surface.href,
          label: t(surface.title),
          icon: surface.icon,
        })),
      ],
    },`, `      pages: chatAllowed ? [
        { href: studyHref, label: labels.study, icon: LearningShelfIcon },
        { href: '/chat', label: t('Chat'), icon: MessageCircle },
      ] : [],
    },
    {
      id: 'workbench',
      label: t('navigation.workspace'),
      icon: Briefcase,
      pages: workbenchPages(t, language, allowedSurfaces),
    },
    {
      id: 'bank',
      label: labels.bank,
      icon: Layers,
      pages: chatAllowed ? [{ href: bankHref, label: labels.bank, icon: Layers }] : [],
    },`],
    [`      pages: [
        { href: '/personalization', label: t('navigation.allPersonalization'), icon: PersonalizationShelfIcon },
        ...shelf(PERSONALIZATION_GROUPS).filter(page => page.href !== '/agents' || navVisibleUnderPolicy(page.href, allowedSurfaces)),
      ],`, `      pages: shelf(PERSONALIZATION_GROUPS)
        .filter(page => page.href !== '/agents' || navVisibleUnderPolicy(page.href, allowedSurfaces)),`],
  ],
  "components/sidebar/ResourcesNavigation.tsx": [
    ["import { PersonalizationShelfIcon, ResourcesShelfIcon }", "import { ResourcesShelfIcon }"],
    ["  const { t } = useTranslation()\n  const groups = PERSONALIZATION_GROUPS", "  const groups = PERSONALIZATION_GROUPS"],
    [`  return (
    <>
      <OverviewRow href="/personalization" label={t('navigation.allPersonalization')} icon={PersonalizationShelfIcon} />
      <Shelf groups={groups} titled={false} />
    </>
  )`, "  return <Shelf groups={groups} titled={false} />"],
  ],
  "components/sessions/OrganizedSessionList.tsx": [
    ["  nested?: boolean;\n", "  nested?: boolean;\n  isReadOnly?: (session: SessionSummary) => boolean;\n"],
    ["  nested = true,\n", "  nested = true,\n  isReadOnly,\n"],
    ["          {timeline || times ? (", `          {isReadOnly?.(session) ? (
            (timeline || times) && <RecordTime
              seconds={timeline?.sort === "createdAt" ? session.created_at : session.updated_at}
            />
          ) : timeline || times ? (`],
    ["  onSelect: (sessionId: string)", "  titleBadge?: (session: SessionSummary) => string | undefined;\n  onSelect: (sessionId: string)"],
    ["  nested = true,\n", "  nested = true,\n  titleBadge,\n"],
    ["    const editing = editingId === session.session_id;", "    const editing = editingId === session.session_id;\n    const badge = titleBadge?.(session);"],
    ['          role="button"\n          tabIndex={0}', '          role="button"\n          aria-current={active ? "page" : undefined}\n          tabIndex={0}'],
    ["          {editing ? (", `          {badge && (
            <span className="shrink-0 rounded-full bg-[var(--muted)] px-1.5 text-[10px] font-medium text-[var(--muted-foreground)]">
              {badge}
            </span>
          )}
          {editing ? (`],
    ["dt-breathing-text min-w-0", "min-w-0"],
  ],
  "features/ui-layout/modern/index.ts": [
    ['import { SidebarShell } from "@/components/sidebar/SidebarShell";', 'import { ProductSidebar } from "@/leornian/ProductSidebar";'],
    ["  SidebarShell,", "  SidebarShell: ProductSidebar,"],
  ],
  "features/ui-layout/classic/index.ts": [
    ['import { ClassicSidebarShell } from "./ClassicSidebarShell";', 'import { ProductSidebar } from "@/leornian/ProductSidebar";'],
    ["SidebarShell: ClassicSidebarShell,", "SidebarShell: ProductSidebar,"],
  ],
  "tests/sidebar-recents.spec.tsx": [
    ["it('files every conversation", `it('keeps an idle placeholder conversation title still', () => {
  render(<OrganizedSessionList sessions={[{ ...rows[0], title: 'New conversation' }]} recents
    activeSessionId={null} onSelect={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} onOrganize={vi.fn()} />)
  expect(screen.getByText('New chat', { exact: true })).not.toHaveClass('dt-breathing-text')
})

it('files every conversation`],
  ],
  "tests/page-sections.spec.ts": [
    ["expect(locatePage('/learning', sections())?.section.id).toBe('learning')",
      `expect(locatePage('/programming/study', sections())?.section.id).toBe('home')
    expect(locatePage('/programming/bank', sections())?.section.id).toBe('bank')
    expect(locatePage('/programming/notifications', sections())?.section.id).toBe('workbench')`],
    ["expect(locatePage('/kanban', sections())?.section.id).toBe('home')",
      "expect(locatePage('/kanban', sections())?.section.id).toBe('workbench')"],
    [`    expect(locatePage('/learning/books/b1/pages/p1', sections())?.page.href).toBe('/learning/books')
    expect(locatePage('/learning/mastery/path_1', sections())?.page.href).toBe('/learning/mastery')`,
      `    expect(locatePage('/learning/books/b1/pages/p1', sections())).toBeNull()
    expect(locatePage('/learning/practice', sections())).toBeNull()`],
    ["    expect(locatePage('/learning/mastery/path_1/sessions/s1', sections())?.page.href).toBe('/learning/mastery')",
      "    expect(locatePage('/programming/study', sections())?.page.href).toBe('/programming/study')"],
    [`    expect(switchDestination('/learning/books')).toBe('/learning/books')
    expect(switchDestination('/learning/books/b1')).toBe('/learning/books')`,
      "    expect(switchDestination('/programming/bank')).toBe('/programming/bank')"],
    ["      ['learning', false],", "      ['workbench', false],\n      ['bank', false],"],
    [`    const learning = sections(['books']).find(section => section.id === 'learning')!
    expect(learning.pages.map(page => page.label)).toEqual(['navigation.createLearning', 'navigation.allLearning', 'Books'])`,
      `    expect(locatePage('/programming/study', sections(['reading']))).toBeNull()
    expect(locatePage('/programming/bank', sections(['reading']))).toBeNull()
    expect(locatePage('/learning/reading', sections(['reading']))?.section.id).toBe('workbench')`],
    ["    expect(personalization.pages.map(page => page.href)).toContain('/agents')",
      `    expect(personalization.pages.map(page => page.href)).not.toContain('/personalization')
    expect(personalization.pages.map(page => page.href)).toContain('/agents')`],
  ],
  "tests/ui-layout.spec.tsx": [
    [`vi.mock('@/features/ui-layout/classic/ClassicSidebarShell', () => ({ ClassicSidebarShell: () => <nav>classic sidebar</nav> }))
vi.mock('@/components/sidebar/SidebarShell', () => ({ SidebarShell: () => <nav>modern sidebar</nav> }))`,
      "vi.mock('@/leornian/ProductSidebar', () => ({ ProductSidebar: () => <nav>product sidebar</nav> }))"],
    ["renders the modern UI by default and switches slots and tokens together",
      "shares the product sidebar while switching layout tokens"],
    ["expect(screen.getByText('modern sidebar')).toBeInTheDocument()", "expect(screen.getByText('product sidebar')).toBeInTheDocument()"],
    [`  expect(screen.getByText('classic sidebar')).toBeInTheDocument()
  expect(screen.queryByText('modern sidebar')).not.toBeInTheDocument()`,
      "  expect(screen.getByText('product sidebar')).toBeInTheDocument()"],
  ],
  [categoryNavigationPath]: [
    ...previousCategoryNavigation,
    ["MessageCircle, Search, Columns3, PenLine", "MessageCircle, Search, Columns3, PenLine, LayoutGrid, Plus"],
    ["  LearningShelfIcon,\n", ""],
    ["import type { LearningSessions } from './LearningNavigation'\n", ""],
    [`const LearningNavigation = dynamic(() =>
  import('./LearningNavigation').then(module => module.LearningNavigation)
)
`, ""],
    ["  { id: 'learning', label: 'navigation.learning', icon: LearningShelfIcon, href: '/learning', account: false },\n", ""],
    [`  const categories = CATEGORIES.filter(item =>
    navVisibleUnderPolicy(item.href, learningPolicy?.allowedSurfaces ?? null)
  )`, `  const allowedSurfaces = learningPolicy?.allowedSurfaces ?? null
  const categories = CATEGORIES
    .map(item => item.id === 'home' && !navVisibleUnderPolicy(item.href, allowedSurfaces)
      ? { ...item, href: '/learning' }
      : item)
    .filter(item => navVisibleUnderPolicy(item.href, allowedSurfaces))`],
    ["  const desired = selection?.pathname === pathname ? selection.category : categoryForPath(pathname)",
      `  const routeCategory = categoryForPath(pathname)
  const desired = selection?.pathname === pathname ? selection.category : routeCategory === 'learning' ? 'home' : routeCategory`],
    ["    allowedSurfaces: learningPolicy?.allowedSurfaces ?? null,", "    allowedSurfaces,"],
    ["category: (typeof CATEGORIES)[number]", "category: Navigation['categories'][number]"],
    ["item: (typeof CATEGORIES)[number]", "item: Navigation['categories'][number]"],
    ["  learningSessions,\n", ""],
    [`  /** Learning conversations, filed by the learning shelf under their records. */
  learningSessions?: LearningSessions
`, ""],
    ["  if (collapsed) return null\n",
      "  if (collapsed) return null\n  const learningAllowed = navVisibleUnderPolicy('/learning', nav.allowedSurfaces)\n"],
    ["className={`dt-category-content ${nav.category === 'learning' ? 'dt-category-content-fixed' : ''}`}", 'className="dt-category-content"'],
    [`          {/* The tutor itself leads the shelf; the tools it works with follow. */}
          {navVisibleUnderPolicy('/chat', nav.allowedSurfaces) && (
            <OverviewRow href="/chat" label={t('navigation.chat')} icon={MessageCircle} />
          )}`, `          {learningAllowed && (
            <OverviewRow href="/learning/new" label={t('navigation.createLearning')} icon={Plus} />
          )}
          {navVisibleUnderPolicy('/chat', nav.allowedSurfaces) && (
            <OverviewRow href="/chat" label={t('navigation.chat')} icon={MessageCircle} />
          )}
          {learningAllowed && (
            <OverviewRow href="/learning" label={t('navigation.allLearning')} icon={LayoutGrid} />
          )}`],
    [`      {(nav.category === 'learning' || nav.visited.includes('learning')) && (
        <div hidden={nav.category !== 'learning'} className="dt-category-panel">
          <LearningNavigation active={nav.category === 'learning'} sessions={learningSessions} />
        </div>
      )}
`, ""],
  ],
  [sidebarShellPath]: migratedSidebarShell.slice(previousSidebarShell.length),
  [classicSidebarPath]: [],
  "features/settings/sections/models/TaskModelsSettingsSection.tsx": [
    [
      "import { TaskModelsWorkspace }",
      'import { CourseTaskModels } from "@/leornian/Programming";\nimport { TaskModelsWorkspace }',
    ],
    ["<TaskModelsWorkspace />", "<TaskModelsWorkspace />\n      <CourseTaskModels />"],
  ],
  "features/settings/sections/WorkspaceSettingsSection.tsx": [
    [
      "import Tooltip from",
      'import { InstallLocation } from "@/leornian/Programming";\nimport Tooltip from',
    ],
    ['      {error && <div role="alert"', '      <InstallLocation />\n      {error && <div role="alert"'],
  ],
  "app/globals.css": [],
  "app/layout.tsx": [
    ...layoutIntegration,
    ['import "./globals.css";', 'import "./globals.css";\nimport "@/leornian/fonts.css";'],
    [/\/\/ Geist matches[^\n]+\n\/\/ small UI sizes[^\n]+\nconst fontSans = Geist/, "const reasoningFont = Geist"],
    ['variable: "--font-sans"', 'variable: "--font-reasoning-sans"'],
    ['variable: "--font-serif"', 'variable: "--font-reader-serif"'],
    ["${fontSans.variable}", "${reasoningFont.variable}"],
  ],
  "features/notes/components/notes.css": [
    ["font-family: var(--font-geist-sans), sans-serif;", 'font-family: theme("fontFamily.sans");'],
  ],
  "lib/notifications.ts": [
    [
      "  durationMs: number;",
      '  durationMs: number;\n  action?: { label: string; href: "/programming/notifications" };',
    ],
    ["durationMs?: number } = {}", 'durationMs?: number; action?: Notification["action"] } = {}'],
    ["    id: counter,", "    ...(options.action ? { action: options.action } : {}),\n    id: counter,"],
  ],
  "components/common/ToastViewport.tsx": [
    ["import { X }", 'import Link from "next/link";\nimport { X }'],
    [
      "          <button",
      '          {toast.action && <Link className="shrink-0 text-sm underline" onClick={() => dismiss(toast.id)} href={toast.action.href}>{toast.action.label}</Link>}\n          <button',
    ],
  ],
  "features/chat/trace/TracePresentation.tsx": [
    ...traceIntegration,
    ['<div className={className}>\n      <StreamingStatus', '<div className={`dt-model-trace ${className}`}>\n      <StreamingStatus'],
    [/<ActivityStack className="mb-3">/g, '<ActivityStack className="dt-model-trace mb-3">', 2],
  ],
  "components/common/MarkdownRenderer.tsx": [
    ["  if (!shouldUseRich) {",
      '  const rendererClassName = variant === "trace" ? `dt-model-trace ${className}` : className;\n\n  if (!shouldUseRich) {'],
    [/className=\{className\}/g, "className={rendererClassName}", 2],
  ],
  "components/common/AssistantResponse.tsx": [
    ["  language?: string;\n}", "  language?: string;\n  allowHtml?: boolean;\n}"],
    ["  language,\n}: AssistantResponseProps)", "  language,\n  allowHtml,\n}: AssistantResponseProps)"],
    ["              closed={segment.closed}", "              closed={segment.closed}\n              allowHtml={allowHtml}"],
    ['            variant="prose"', '            variant="prose"\n            allowHtml={allowHtml}'],
  ],
  "components/common/ModelThinkingCard.tsx": [
    ...thinkingCardIntegration,
    ['className="group/think my-3', 'className="dt-model-trace group/think my-3'],
  ],
};
const featurePatches = {
  ...settingsDrawerPatches,
  [viewerPath]: [
    ['import dynamic from "next/dynamic";', 'import dynamic from "next/dynamic";\nimport { SlidingPane } from "@/leornian/SlidingPane";'],
    [`      <div className="relative min-h-0 flex-1 overflow-hidden bg-[var(--card)]">
        {outlineActive ? (`, `      <div className="relative min-h-0 flex-1 overflow-hidden bg-[var(--card)]">
        <SlidingPane paneKey={activeTab?.id ?? "activity"} enabled={visible}
          order={activeTab ? panelTabs.findIndex(tab => tab.id === activeTab.id) + 1 : 0}>
        {outlineActive ? (`],
    ['            onClose={onClose}\n          />\n        )}\n      </div>',
      '            onClose={onClose}\n          />\n        )}\n        </SlidingPane>\n      </div>'],
  ],
};
const previousFeaturePatches = Object.fromEntries(Object.entries(featurePatches).map(([path, edits]) => {
  const previous = patches[path] ?? [];
  patches[path] = [...previous, ...edits];
  return [path, previous];
}));
delete patches[settingsMainPath];

const materialModelNavigation = {
  "features/settings/navigation/settings-nav.ts": [
    ['label: "Embedding models",', 'label: "Material processing and retrieval",'],
    ['blurb: "Embedding models, dimensions, and connection tests.",', 'blurb: "OCR, embedding models, and search reranking.",'],
  ],
  ...Object.fromEntries(["en", "zh"].map(language => [`locales/${language}/app.json`, [
    ['  "Embedding models":', `  "Material processing and retrieval": "${language === "zh" ? "资料处理与检索" : "Material processing and retrieval"}",
  "OCR, embedding models, and search reranking.": "${language === "zh" ? "文字识别、嵌入模型和检索重排。" : "OCR, embedding models, and search reranking."}",
  "Embedding models":`],
  ]])),
};

export async function prepare() {
  await mkdir(resolve(upstream, ".."), { recursive: true });
  if (!existsSync(resolve(upstream, ".git"))) {
    execFileSync("git", ["init", upstream], { stdio: "inherit" });
    git("remote", "add", "origin", "https://github.com/HKUDS/DeepTutor.git");
    git("fetch", "--depth=1", "--filter=blob:none", "origin", pin);
    git("sparse-checkout", "init", "--cone");
    git(
      "sparse-checkout",
      "set",
      "web",
      "deeptutor",
      "config",
      "deeptutor_cli",
      "scripts",
      "requirements",
      "packages",
    );
    git("checkout", "--detach", pin);
  }
  if (git("rev-parse", "HEAD").trim() !== pin)
    throw Error("Unexpected DeepTutor version in managed checkout");
  const locales = new Set(git("ls-files", "web/locales/*/app.json").trim().split("\n").map(path => path.slice(4)));
  const featureLayers = [
    readingInteractionPatches, readingPanelRefinements, readingCompanionPatches, companionViewerPatches, readingSelectionPatches,
    noteAndMemoryMotionPatches, companionLayoutPatches, noteExitPatches, noteMotionRuntimePatches,
    readingAndMemoryRefinements, workbenchMotionPatches, pageLoadingPatches, owlOnlyLoadingPatches,
    conversationHistoryPatches, conversationHistoryRefinements, courseReplyActivityPatches, replyTimerPatches,
    courseDirectoryUsagePatches, courseReceiptPatches, materialModelNavigation, modelWorkspacePatches, activityHeaderPatches,
    inlineNotePatches, noteConversationPatches, notePanelInteractionPatches,
    {
      "features/chat/messages/ChatMessageList.tsx": [
        [`            <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10.5px] text-[var(--muted-foreground)]/80">
                {t("Use the arrows below to switch between branches.")}
              </span>`, '            <div className="mt-1 flex justify-end">'],
      ],
    },
    noteQuestionPatches, noteFeedbackPatches,
    {
      "features/notes/components/NoteWorkspace.tsx": [
        ["import type { NoteCompanionProps }", "import { NoteSubpages } from '@/leornian/NoteSubpages'\nimport type { NoteCompanionProps }"],
        ["                <Editor\n                  key={docId}", `                <NoteSubpages pages={pages} parentId={docId} embedded={embedded} navigate={navigate} />
                <Editor
                  key={docId}`],
      ],
    },
    {
      "features/notes/components/NoteWorkspace.tsx": [
        ["<NoteSubpages pages={pages}", "<NoteSubpages onDeleted={refreshPages} pages={pages}"],
      ],
    },
    interactionMotionPatches, tooltipTrackingPatches, nestedEntrySpacing,
    {
      "components/reading/library/MaterialLibrary.tsx": [
        ["grid-cols-[28px_minmax(0,1fr)_72px_28px]", "grid-cols-[32px_minmax(0,1fr)_72px_28px]"],
      ],
    },
    dividedEntryPatches, noteLeoIconPatches, readingTopicPatches, readingTopicDetails,
    {
      "next.config.js": [
        ["const nextConfig = {", `const nextConfig = {
  onDemandEntries: { maxInactiveAge: 15 * 60 * 1000, pagesBufferLength: 10 },`],
      ],
    },
    {
      ...Object.fromEntries(["MaterialLibrary", "ReadingLibrary"].map(name => [`components/reading/library/${name}.tsx`, [
        ['import { usePageOpening } from "@/leornian/PageStage";\n', ""],
        ["  usePageOpening(loading);\n", ""],
        ["window.setTimeout(() => void refresh(), 140)", "window.setTimeout(() => void refresh(), 0)"],
        ["    <LibraryShell\n", "    <LibraryShell\n      loading={loading}\n"],
        [/(\s+)<span className="text-\[11px\] text-\[var\(--muted-foreground\)\]">(\s+\{t\("\{\{count\}\} (?:materials|collections)")/,
          '$1<span className="text-[11px] text-[var(--muted-foreground)]" style={{ visibility: loading ? "hidden" : undefined }}>$2'],
      ]])),
      "components/reading/library/LibraryShell.tsx": [
        ["  view,\n", "  view,\n  loading,\n"],
        ["  collectionCount?: number", "  loading?: boolean\n  collectionCount?: number"],
        ['<nav className="mt-5 flex gap-1', '<nav aria-busy={loading} className="aria-busy:[&_span]:invisible mt-5 flex gap-1'],
      ],
    },
    {
      "i18n/I18nProvider.tsx": [
        [/  if \(!enabled \|\| readyLanguage !== nextLang\) \{[\s\S]*?  return children;/,
          `  return <StartupOwl pending={!enabled || readyLanguage !== nextLang}
    label={nextLang === "zh" ? "正在加载…" : "Loading…"}>{children}</StartupOwl>;`],
      ],
    },
    {
      "features/chat/components/ChatWorkspace.tsx": [
        ["  const lastMessage = state.messages[state.messages.length - 1];", `  const lastMessage = state.messages[state.messages.length - 1];
  const waitingForTranscript = sessionLoading || sessionLoadFailed || Boolean(sessionIdParam && sessionIdParam !== state.sessionId);`],
        ["  } = useChatAutoScroll({\n    hasMessages,", "  } = useChatAutoScroll({\n    hasMessages: hasMessages && !waitingForTranscript,"],
        ["{sessionLoading || sessionLoadFailed || (sessionIdParam && sessionIdParam !== state.sessionId) ? (", "{waitingForTranscript ? ("],
        [/            \/\/ Settle at the bottom once the transcript is really laid out\.[\s\S]*?(?=\n          \}\n        \}\)\n        \.catch)/,
          "            if (!cached) shouldAutoScrollRef.current = true;"],
        ["[loadSession, showCachedSession, scrollToBottom, shouldAutoScrollRef]", "[loadSession, showCachedSession, shouldAutoScrollRef]"],
      ],
    },
    {
      "app/(workspace)/partners/new/page.tsx": [
        ['<PageContainer key={step} className="animate-fade-in">', '<PageContainer key={step} data-page-layer="content">'],
      ],
      "components/reading/library/MaterialLibrary.tsx": [
        ['<div className="mt-5 flex flex-col gap-3 border-b', '<div data-page-layer="controls" className="mt-5 flex flex-col gap-3 border-b'],
        ['<div className="mt-3 flex flex-wrap items-center gap-1.5">', '<div data-page-layer="controls" className="mt-3 flex flex-wrap items-center gap-1.5">'],
        ['`${filter}:${Boolean(search)}`, "results"', 'filter, "results"'],
      ],
      "components/reading/library/ReadingLibrary.tsx": [
        ['<div className="mt-5 flex flex-col gap-3 border-b', '<div data-page-layer="controls" className="mt-5 flex flex-col gap-3 border-b'],
        ['`${sort}:${Boolean(search)}`, "results"', 'sort, "results"'],
      ],
      "components/learning/LearningShell.tsx": [
        ['<div role="status" aria-label={t(\'Loading…\')}', '<div data-page-layer="content" role="status" aria-label={t(\'Loading…\')}'],
      ],
    },
    steadyMotionPatches,
    workbenchFinishPatches,
    stableSwitchPatches,
    notePanelOnlyPatches,
    workbenchPagePatches,
    noteInteractionPatches,
    workbenchContentPatches,
    noteDrawerPatches,
    localLoadingPatches,
    sectionLoadingPatches,
    {
      [viewerPath]: [
        ["      setActiveTabId(restored?.activeTabId ?? null);",
          `      setActiveTabId(open && studyOutline && activeTabId === studyOutlineTabId
        ? studyOutlineTabId : restored?.activeTabId ?? null);`],
      ],
    },
    {
      "components/layout/AppShell.tsx": [
        [`            {pageBar}
            <div className="min-h-0 flex-1 overflow-hidden">
              <PageStage pageKey={pathname}>{children}</PageStage>
            </div>`,
          `            <PageStage pageKey={pathname} pageBar={pageBar}>{children}</PageStage>`],
      ],
    },
    {
      "features/notes/components/NoteCompanion.tsx": [
        ["import { notePanelTitle, NoteSelection }", "import { NoteHistoryTitle, NotePreviewScope, notePanelTitle, NoteSelection }"],
        ["      <Popup open={open}\n          className=\"dt-popover dt-note-thread-list\"", "      <NotePreviewScope>\n$&"],
        ["      </Popup>\n    </div>\n  )\n}\n\n/** The notebook's composer", "      </Popup>\n      </NotePreviewScope>\n    </div>\n  )\n}\n\n/** The notebook's composer"],
        ["              const line = blockText(thread.block_id)\n", ""],
        ["<strong>{thread.label}</strong>", "<NoteHistoryTitle thread={thread} />"],
        [/                  <span className="dt-note-thread-row-line">\n[^\n]*\n                  <\/span>\n/, ""],
        ["onStop={cancelStreamingTurn}", "onStop={() => cancelStreamingTurn({ silent: true })}"],
      ],
      "features/chat/ChatStateAdapter.tsx": [
        ["cancelStreamingTurn: () => void;", "cancelStreamingTurn: { (): void; (options: { silent: boolean }): void };"],
        ["const cancelStreamingTurn = useCallback(async () => {", "const cancelStreamingTurn = useCallback(async (options?: { silent?: boolean }) => {"],
        ['      notify(i18n.t("Cancelling…"), { tone: "info" });', '      if (!options?.silent) notify(i18n.t("Cancelling…"), { tone: "info" });'],
      ],
    },
    Object.fromEntries(["WorkspaceSidebar", "UtilitySidebar"].map(name => [
      `components/sidebar/${name}.tsx`, [
        ["const [loadingSessions, setLoadingSessions] = useState(false);",
          "const [loadingSessions, setLoadingSessions] = useState(true);"],
      ],
    ])),
    sharedShellPatches,
    courseReasoningPatches,
    {
      "app/layout.tsx": [
        ["        <ThemeScript />", `        <link rel="preload" as="image" type="image/webp" href="/brand/leornian-owl-welcome.webp" crossOrigin="anonymous" />
        <ThemeScript />`],
      ],
    },
    {
      "app/layout.tsx": [
        ["        <ThemeScript />", `        <link rel="preload" as="image" type="image/svg+xml" href="/brand/leornian-wordmark.svg" crossOrigin="anonymous" />
        <ThemeScript />`],
      ],
    },
    {
      "components/chat/home/ChatComposer.tsx": [
        ["  const recorder = useVoiceRecorder(handleTranscript);",
          `$&
  const canRecordVoice = controls?.voice !== false && (editor ? editor.modelReady : llmOptions.length > 0);`],
        ['{(controls?.voice !== false || recorder.state !== "idle") && <Tooltip',
          '{(canRecordVoice || recorder.state !== "idle") && <Tooltip'],
      ],
    },
    {
      "components/access/CapabilityAccessContext.tsx": [
        ['import { listLLMOptions } from "@/lib/llm-options";', `$&
import type { Catalog } from "@/lib/model-catalog-types";
import { sharedSpeechInputConfigured, speechInputConfigured } from "@/leornian/speech-input";`],
        ["  hasLlm: boolean;", "$&\n  hasStt: boolean;"],
        ["  hasLlm: true,", "$&\n  hasStt: false,"],
        ["  const [hasLlm, setHasLlm] = useState(true);", "$&\n  const [hasStt, setHasStt] = useState(false);"],
        ["as { catalog?: unknown }", "as { catalog?: Catalog }"],
        ["      if (payload.catalog) {", "$&\n        setHasStt(speechInputConfigured(payload.catalog));"],
        ["      setIsAdmin(false);", "$&\n      void sharedSpeechInputConfigured().then(setHasStt, () => setHasStt(false));"],
        ['    window.addEventListener("focus", onFocus);', '$&\n    window.addEventListener("leornian:catalog-saved", onFocus);'],
        ['      window.removeEventListener("focus", onFocus);', '$&\n      window.removeEventListener("leornian:catalog-saved", onFocus);'],
        ["value={{ loading, isAdmin, hasLlm, has, refresh }}", "value={{ loading, isAdmin, hasLlm, hasStt, has, refresh }}"],
      ],
      "features/settings/store/SettingsStore.tsx": [
        [/        invalidateLLMOptionsCache\(\);/g, '$&\n        window.dispatchEvent(new Event("leornian:catalog-saved"));', 4],
      ],
      "components/chat/home/ChatComposer.tsx": [
        ['import { useVoiceRecorder } from "@/hooks/useVoiceRecorder";',
          '$&\nimport { useCapabilityAccess } from "@/components/access/CapabilityAccessContext";'],
        ["  const canRecordVoice = controls?.voice !== false && (editor ? editor.modelReady : llmOptions.length > 0);",
          `  const { hasStt } = useCapabilityAccess();
  const canRecordVoice = controls?.voice !== false && hasStt;`],
      ],
    },
    {
      "components/chat/home/ChatComposer.tsx": [
        ["      ref={composerRef}", '      ref={composerRef}\n      data-conversation-composer={!docked || undefined}'],
      ],
      "features/chat/components/ChatWorkspace.tsx": [
        ['                className="shrink-0"\n                style={{\n                  flexGrow: hasMessages',
          '                data-composer-spacer=""\n$&'],
      ],
    },
    settingsTestLocale, settingsRedesignPatches, settingsWorkflow,
    homeHistoryPatches,
    historyControlPatches,
    entrySpacingPatches,
    {
      "features/settings/sections/ToolsSettingsSection.tsx": [
        ["普通聊天和编程课使用的工具", "普通聊天和课程使用的工具"],
        ["Browse chat and programming course tools.", "Browse chat and course tools."],
      ],
    },
    providerChannelPatches,
    usageChannelPatches,
    channelSetupPatches,
    providerManagerPatches,
    {
      "components/settings/ProvidersWorkspace.tsx": [
        ['import { useSettings } from "@/features/settings/store/SettingsStore";',
          'import { useSettings, type CatalogConnection } from "@/features/settings/store/SettingsStore";'],
      ],
    },
    unifiedProviderPatches,
    materialSettingsPatches,
    modelAssignmentPatches,
    providerModelPatches,
    providerRowPatches,
    providerControlPatches,
    providerTestPatches,
    providerSelectionPatches,
    providerUnifiedServicesPatches,
    assignmentPickerPatches,
    serviceUsagePatches,
    serviceWorkspacePatches,
    settingsSectionPatches,
    {
      [viewerPath]: [
        ["  Map as MapIcon,\n", "  Map as MapIcon,\n  FolderOpen as PortfolioIcon,\n"],
        ['  | { kind: "study-outline"; id: string; label: string; pinned: true }',
          '$&\n  | { kind: "study-portfolio"; id: string; label: string; pinned: true }'],
        ["  studyOutline?: { label: string; content: ReactNode; onActiveChange: (active: boolean) => void };",
          "$&\n  studyPortfolio?: { label: string; content: ReactNode };"],
        ['    case "study-outline":\n      return MapIcon;', '$&\n    case "study-portfolio":\n      return PortfolioIcon;'],
        ["    studyOutline,\n", "    studyOutline,\n    studyPortfolio,\n"],
        ["  const panelTabs = outlineTab ? [...(noteTab ? [outlineTab, noteTab] : [outlineTab]), ...tabs] : tabs;",
          `  const portfolioTab: ViewerTab | null = studyPortfolio
    ? { kind: "study-portfolio", id: "study-portfolio", label: studyPortfolio.label, pinned: true }
    : null;
  const panelTabs = [outlineTab, portfolioTab, noteTab, ...tabs].filter((tab): tab is ViewerTab => tab !== null);`],
        ["          studyOutline?.content\n", '          studyOutline?.content\n        ) : activeTab?.kind === "study-portfolio" ? (\n          studyPortfolio?.content\n'],
      ],
    },
    {
      "components/common/AssistantResponse.tsx": [
        ['import MarkdownRenderer from "@/components/common/MarkdownRenderer";',
          'import InlineReply, { type ReplyContext } from "@/leornian/InlineReply";'],
        ["  allowHtml?: boolean;", "$&\n  replyContext?: ReplyContext;"],
        ["  allowHtml,\n}: AssistantResponseProps)", "  allowHtml,\n  replyContext,\n}: AssistantResponseProps)"],
        ["          <MarkdownRenderer\n", "          <InlineReply\n            context={replyContext}\n            streaming={isStreaming}\n"],
      ],
      "features/chat/messages/ChatMessageList.tsx": [
        [/(\s+)content=\{(block\.segment\.text|body)\}(\s+)language=\{turnLanguage\}/g,
          '$1content={$2}$3replyContext={{ sessionId, messageId: msg.id, scope: `chat:${sessionId}:${msg.trace?.turn_id ?? msg.id}` }}$3language={turnLanguage}', 2],
      ],
      [viewerPath]: [
        ['"use client";', '$&\n\nimport { useInlineViewer } from "@/leornian/InlineViewer";'],
        ['  | { kind: "study-portfolio"; id: string; label: string; pinned: true }',
          '$&\n  | { kind: "inline-demo"; id: string; label: string; pinned: true }'],
        ['    case "study-portfolio":', '    case "inline-demo":\n    case "study-portfolio":'],
        ['  const panelTabs = [outlineTab, portfolioTab, noteTab, ...tabs]', `  const inlineViewer = useInlineViewer(sessionId, open, onAutoOpen, activeTabId, setActiveTabId);
  const inlineTab: ViewerTab | null = inlineViewer
    ? { kind: "inline-demo", id: "inline-demo", label: inlineViewer.label, pinned: true } : null;
  const panelTabs = [outlineTab, portfolioTab, noteTab, inlineTab, ...tabs]`],
        ['          studyPortfolio?.content\n', '$&        ) : activeTab?.kind === "inline-demo" ? (\n          inlineViewer?.content\n'],
      ],
    },
    companionReplyPatches,
    companionRefPatches,
    {
      [viewerPath]: [
        ['  focusStudyOutline?(): void;', '$&\n  openInline?(request: import("@/leornian/InlineViewer").ViewerRequest): void;'],
        ['  const inlineViewer = useInlineViewer(sessionId, open, onAutoOpen, activeTabId, setActiveTabId);', ""],
        ['  const focusStudyOutline = useCallback(() => {', `  const { viewer: inlineViewer, openInline } = useInlineViewer(sessionId, open, onAutoOpen, activeTabId, setActiveTabId);
  const focusStudyOutline = useCallback(() => {`],
        ["      focusStudyOutline: hasStudyOutline ? focusStudyOutline : undefined,", "$&\n      openInline,"],
        ["      focusStudyOutline,\n", "$&      openInline,\n"],
      ],
      "components/chat/home/LazySessionViewerPanel.tsx": [
        ["  // Chat events and attachment clicks", `  useEffect(() => {
    const expand = (event: Event) => {
      const request = (event as CustomEvent<import("@/leornian/InlineViewer").ViewerRequest>).detail;
      if (request.sessionId !== props.sessionId || panelRef.current) return;
      callPanel(panel => panel.openInline?.(request));
    };
    window.addEventListener("leornian:expand-inline", expand);
    return () => window.removeEventListener("leornian:expand-inline", expand);
  }, [props.sessionId, callPanel]);

  // Chat events and attachment clicks`],
      ],
    },
    {
      [viewerPath]: [
        ["useInlineViewer(sessionId, open, onAutoOpen, activeTabId, setActiveTabId)",
          "useInlineViewer(sessionId, open, onAutoOpen, activeTabId, setActiveTabId, onClose)"],
      ],
      "features/chat/components/ChatWorkspace.tsx": [
        ["const prefillInputRef = useRef<((text: string) => void) | null>(null);",
          "const prefillInputRef = useRef<((text: string, append?: boolean) => void) | null>(null);"],
        ['  const handlePrefillComposer = useCallback((text: string) => {', `  useEffect(() => {
    const question = (event: Event) => {
      const { sessionId, prompt } = (event as CustomEvent<{ sessionId: string; prompt: string }>).detail;
      if (!sessionId || sessionId !== state.sessionId) return;
      prefillInputRef.current?.(prompt, true);
      focusComposerRef.current?.();
    };
    window.addEventListener("leornian:inline-question", question);
    return () => window.removeEventListener("leornian:inline-question", question);
  }, [state.sessionId]);
  const handlePrefillComposer = useCallback((text: string) => {`],
      ],
      "features/chat/messages/ChatMessageList.tsx": [
        ['import AssistantResponse from "@/components/common/AssistantResponse";',
          '$&\nimport { DialoguePassages } from "@/leornian/DialoguePassages";'],
        ['      {events.some(event => event.type === "sources" &&',
          '      {!isStreaming && <DialoguePassages sessionId={sessionId} events={events} />}\n$&'],
      ],
    },
    contextWindowPatches,
    {
      "components/chat/home/StandaloneComposer.tsx": [
        [/(  const handleSelectPartnerGroup = useCallback\([\s\S]*?\n\n)(  \/\/ Seeded from the configured default;[\s\S]*?  const \[selectedPartnerGroup, setSelectedPartnerGroup\] = [^\n]+\n\n)/,
          "$2$1"],
      ],
    },
    {
      "components/chat/home/StandaloneComposer.tsx": [
        ["  const llmSelection = controlledLLMSelection ?? ownLLMSelection;",
          `  const llmSelection = controlledLLMSelection === undefined
    ? ownLLMSelection ?? activeLLMDefault
    : controlledLLMSelection;`],
        [/  \/\/ Default to the server-side active LLM until the user picks one\.[\s\S]*?  \}, \[activeLLMDefault, controlledLLMSelection, ownLLMSelection\]\);\n\n/, ""],
      ],
      "tests/chat/ChatWorkspace.smoke.spec.tsx": [
        ["// Empty home: greeting heading, starter suggestions, idle composer.",
          "// The product home shows the Leornian wordmark as its accessible heading."],
        [`    expect(heading.textContent).toMatch(
      /What would you like to learn|Good morning|Good afternoon|Good evening|It's late|Morning —|Afternoon —|Evening —|Burning the midnight/
    )`, "    expect(heading).toHaveAccessibleName('Leornian')"],
      ],
    },
  ];
  const paths = new Set([...workbenchEntries.keys(), ...Object.keys(patches), ...Object.keys(productBrandEdits), ...Object.keys(productAssetEdits),
    ...Object.keys(expansionPatches), ...Object.keys(interfacePatches), ...featureLayers.flatMap(Object.keys), ...locales]);
  const sources = readBaseSources(new Set([...paths, ...sharedNativePaths]));
  const nativeSources = await nativeSharedSources(sources);
  for (const path of paths) {
    const sourceFile = resolve(upstream, "web", path);
    const destination = workbenchEntries.get(path);
    const file = destination ? resolve(upstream, "web", destination) : sourceFile;
    const relocating = destination && existsSync(sourceFile);
    if (relocating && existsSync(file)) throw Error(`Conflicting workbench routes: ${path}, ${destination}`);
    const base = sources.get(path);
    let result = base;
    for (const [search, replacement, expected = 1] of patches[path] ?? []) {
      const count = typeof search === "string" ? result.split(search).length - 1
        : [...result.matchAll(search.global ? search : new RegExp(search.source, `${search.flags}g`))].length;
      if (count !== expected) throw Error(`DeepTutor source changed: ${path} (${search})`);
      result = result.replace(search, replacement);
    }
    const unbranded = result;
    for (const [search, replacement] of productBrandEdits[path] ?? []) {
      result = result.replace(search, replacement);
    }
    const originalBrandAssets = result;
    for (const [search, replacement] of productAssetEdits[path] ?? []) {
      result = result.replace(search, replacement);
    }
    const previousAppAssets = result;
    result = result.replace(...owlAssetEdit);
    const previousOwlAssets = result;
    if (path.endsWith(".tsx")) result = themeOwlMarkup(result);
    if (locales.has(path)) result = brandLocale(path, result);
    const beforeExpansion = result;
    const applyEdits = (text, edits = []) => edits.reduce((updated, [search, replacement, expected = 1]) => {
      const count = typeof search === "string" ? updated.split(search).length - 1
        : [...updated.matchAll(search.global ? search : new RegExp(search.source, `${search.flags}g`))].length;
      if (count !== expected) throw Error(`DeepTutor source changed: ${path} (${search})`);
      return updated.replace(search, replacement);
    }, text);
    const beforeInterface = applyEdits(result, expansionPatches[path]);
    const beforeReading = applyEdits(beforeInterface, interfacePatches[path]);
    const nativeVersions = nativeSources.get(path) ?? [];
    const featureVersions = [nativeVersions.at(-1) ?? beforeReading];
    for (const layer of featureLayers) featureVersions.push(applyEdits(featureVersions.at(-1), layer[path]));
    result = featureVersions.at(-1);
    if (path === "features/chat/messages/UsageFooter.tsx") {
      for (const version of featureVersions.slice()) {
        if (!version.includes("import type { ReplyUsage }")) continue;
        const runStops = version.includes("const calculatedMiss") ? " runStops={summary.runStops}" : "";
        featureVersions.push(version
          .replace("import type { ReplyUsage }", "import { CourseCallDetails, type ReplyUsage }")
          .replace("          </Popup>", `            {summary.courseCalls && <CourseCallDetails key={scope} calls={summary.courseCalls}${runStops} />}\n          </Popup>`));
      }
    }
    const current = (await readFile(relocating ? sourceFile : file, "utf8")).replaceAll("\r\n", "\n");
    const previousNote = previousNoteGenerationPatches[path];
    const previousEdits = {
      [providerServicesPath]: [previousCourseCard, previousProviderServices, materialProviderServices,
        previousEmbeddingProviderServices, [...previousEmbeddingProviderServices, ...providerServiceAddress]],
      [settingsPagePath]: [courseSettingsPage],
      [appShellPath]: [productBrandEdits[appShellPath]],
      [workspaceMenuPath]: [[workspaceSettingsLink]],
      [categoryNavigationPath]: [previousCategoryNavigation],
      [sidebarShellPath]: [previousSidebarShell, migratedSidebarShell],
      [classicSidebarPath]: [previousClassicSidebar],
      [usageSettingsPath]: [previousUsageSettings],
      "app/globals.css": [firstConversationTypography, previousConversationTypography],
      "app/layout.tsx": [layoutIntegration, [...layoutIntegration, ...productBrandEdits["app/layout.tsx"]]],
      "components/common/ModelThinkingCard.tsx": [thinkingCardIntegration],
      "features/chat/trace/TracePresentation.tsx": [traceIntegration,
        [...traceIntegration, ...productBrandEdits["features/chat/trace/TracePresentation.tsx"]]],
      "features/chat/messages/ChatMessageList.tsx": [chatBubbleEdits],
      [viewerPath]: [productBrandEdits[viewerPath], studySessionViewerEdits,
        [...studySessionViewerEdits, ...productBrandEdits[viewerPath]]],
      [outlinePath]: [
        patches[outlinePath].slice(0, -outlineDetailEdits.length),
        patches[outlinePath].slice(0, -(outlineDetailEdits.length + outlineCollapseEdits.length)),
      ],
      "components/learning/surfaces.ts": [patches["components/learning/surfaces.ts"].map(
        ([from, to]) => [from, to.replace("import { studyHref }", "import { coursePages }").replace("href: studyHref", "href: coursePages[0].href")],
      )],
      "components/settings/ModelsWorkspace.tsx": [modelServiceLink, [modelServiceLink[0], courseModelLink],
        [modelServiceLink[0], courseModelLink, ...settingsAutosavePatches["components/settings/ModelsWorkspace.tsx"]]],
      "locales/zh/app.json": [[priorStudyTranslation("zh")], [courseStudyTranslation("zh", [...courseStudyCopy, ...settingsAutosaveCopy])]],
      "locales/en/app.json": [[priorStudyTranslation("en")], [courseStudyTranslation("en", [...courseStudyCopy, ...settingsAutosaveCopy])]],
      "lib/model-catalog-types.ts": [courseProviderFields],
      "features/settings/sections/NetworkSettingsSection.tsx": [[
        ["value={draft.public_api_base}", "readOnly disabled value={payload.effective.browser_api_base}"],
        ['"These ports are read during startup. Docker port mappings must match the container-side values."', '"These ports are read during startup."'],
      ]],
      "scripts/build.mjs": [patches["scripts/build.mjs"].slice(0, 1)],
      "next.config.js": [[...patches["next.config.js"].slice(0, -1), ...productBrandEdits["next.config.js"]],
        patches["next.config.js"].slice(0, 2), patches["next.config.js"].slice(0, 3),
        [...patches["next.config.js"].slice(0, 3), [existingClipRedirects, oldCourseRedirects]]],
      "components/sidebar/page-sections.ts": [
        previousPageSections,
        previousPageSections.map(([from, to]) => [from, to.replace("coursePages.slice(1)", "coursePages")]),
        patches["components/sidebar/page-sections.ts"].slice(0, -1),
      ],
      "tests/page-sections.spec.ts": [patches["tests/page-sections.spec.ts"].slice(0, -1)],
      "components/sessions/OrganizedSessionList.tsx": [
        patches["components/sessions/OrganizedSessionList.tsx"].slice(0, 3),
        patches["components/sessions/OrganizedSessionList.tsx"].slice(0, -1),
      ],
    }[path] ?? (previousNote ? [previousNote] : []);
    const previousFeature = previousFeaturePatches[path];
    const previous = [...previousEdits, ...(previousFeature ? [previousFeature, [
      ...previousFeature, ...productBrandEdits[path] ?? [], ...productAssetEdits[path] ?? [], owlAssetEdit,
    ]] : [])].some(history =>
      current === history.reduce((text, [from, to]) => text.replace(from, to), base));
    if (![base, unbranded, originalBrandAssets, previousAppAssets, previousOwlAssets, beforeExpansion, beforeInterface, beforeReading, ...nativeVersions, ...featureVersions].includes(current) && !previous) {
      const language = path.split("/")[1];
      const previousLocale = language === "en" || language === "zh"
        ? base.replace(...courseStudyTranslation(language, previousStudyCopy))
        : unbranded;
      if (!locales.has(path) || ![brandLocale(path, previousLocale), brandLocale(path, previousLocale, "Dito")].includes(current))
        throw Error(`Local edit in managed checkout: ${path}`);
    }
    if (relocating) {
      await mkdir(dirname(file), { recursive: true });
      await rename(sourceFile, file);
    }
    if (current !== result) await writeFile(file, result);
  }
  await syncWebSources();
  const applied = (patch, options = []) => spawnSync("git", ["-C", upstream, "apply", "--reverse", "--check", ...options, patch]).status === 0;
  const exclusions = sharedNativePaths.map(path => `--exclude=web/${path}`);
  for (const name of nativePatches) {
    const patch = nativePatchPath(name);
    if (!applied(patch, exclusions)) git("apply", ...exclusions, patch);
  }
}

async function copyChanged(source, target) {
  const next = await readFile(source);
  const current = await readFile(target).catch(error => {
    if (error.code !== "ENOENT") throw error;
    return null;
  });
  if (current?.equals(next)) return;
  await mkdir(dirname(target), { recursive: true });
  await writeFile(target, next);
}

export async function syncWebSources(changed) {
  const overlay = fileURLToPath(new URL("web/", import.meta.url));
  const web = resolve(upstream, "web");
  for (const entry of await readdir(overlay, { withFileTypes: true, recursive: true })) {
    if (!entry.isFile()) continue;
    const source = resolve(entry.parentPath, entry.name);
    if (changed && !changed.has(relative(overlay, source).replaceAll("\\", "/"))) continue;
    await copyChanged(source, resolve(web, relative(overlay, source)));
  }
  const shared = resolve(web, "leornian/shared");
  await copyChanged(resolve(root, "apps/librechat/NodeTeachingWindow.tsx"), resolve(shared, "NodeTeachingWindow.tsx"));
  await copyChanged(resolve(root, "packages/api-contracts/src/generated.ts"), resolve(shared, "course-contracts.d.ts"));
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await prepare();
