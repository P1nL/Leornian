const wordmark = [
  [/aria-label="DeepTutor"/g, 'aria-label="Leornian"'],
  [/alt="DeepTutor"/g, 'alt=""'],
  [/<Image\s+src="\/brand\/color-word\.png"[\s\S]*?\/>/,
    '<span className="text-base font-semibold tracking-tight">Leornian</span>'],
];
const rename = [/\b(?:Open )?DeepTutor\b/g, "Leornian"];
const assistantName = "Leo";
const assistantNameEdit = [/"Dito"/g, JSON.stringify(assistantName)];
const appIcon = [/\/brand\/(?:black|color)-logo\.png/g, "/brand/leornian-icon.png"];
export const owlAssetEdit = [
  /\/brand\/leornian-(icon|favicon-16|favicon-32|apple-touch-icon)\.png\b/g,
  "/brand/leornian-owl-$1.png",
];

export function themeOwlMarkup(text) {
  const updated = text.replace(
    /<(?:Image|img)\s+src="\/brand\/leornian-owl-icon\.png"([\s\S]*?)\/>/g,
    (_, props) => `<LeornianLogo${props.replace(/ unoptimized\b/g, "")}/>`,
  );
  if (updated === text) return text;
  const importLogo = 'import { LeornianLogo } from "@/leornian/LeornianLogo";';
  return /<Image\b/.test(updated)
    ? updated.replace(/^import /m, `${importLogo}\nimport `)
    : /^import Image from ['"]next\/image['"];?$/m.test(updated)
      ? updated.replace(/^import Image from ['"]next\/image['"];?$/m, importLogo)
      : updated.replace(/^import /m, `${importLogo}\nimport `);
}

export const productAssetEdits = {
  "app/layout.tsx": [
    ["/brand/favicon-16x16.png", "/brand/leornian-favicon-16.png"],
    ["/brand/favicon-32x32.png", "/brand/leornian-favicon-32.png"],
    ["/brand/apple-touch-icon.png", "/brand/leornian-apple-touch-icon.png"],
  ],
  "app/(workspace)/co-writer/sampleTemplate.ts": [appIcon],
  "components/layout/AppShell.tsx": [appIcon],
  "components/sidebar/SidebarShell.tsx": [appIcon],
  "components/sidebar/WorkspaceMenu.tsx": [appIcon],
  "features/ui-layout/classic/ClassicSidebarShell.tsx": [appIcon],
  "components/chat/home/SessionLoadingView.tsx": [appIcon, ["select-none dark:invert", "select-none rounded-md"]],
  "features/notes/components/NoteBlockPreview.tsx": [appIcon],
};

export const productBrandEdits = {
  "app/layout.tsx": [
    ['title: "DeepTutor"', 'title: "Leornian"'],
    ['description: "Agent-native intelligent learning companion"', 'description: "Local workspace for chat, study, and notes"'],
  ],
  "app/(auth)/login/page.tsx": [[/\n( +)DeepTutor\n/, "\n$1Leornian\n"]],
  "app/(auth)/register/page.tsx": [[/\n( +)DeepTutor\n/, "\n$1Leornian\n"]],
  "app/(utility)/avatar-preview/page.tsx": [
    rename, ['"deeptutor.info 文档审查"', '"学习资料审查"'],
  ],
  "app/(workspace)/co-writer/sampleTemplate.ts": [
    ["[DeepTutor Website](https://deeptutor.info)", "[Explore the writing canvas](#leornian-co-writer)"],
    rename,
    [/#deeptutor-(co-writer|learning-note)/g, "#leornian-$1"],
    [/\[deeptutor-doc\]/g, "[learning-note]"],
  ],
  "components/layout/AppShell.tsx": wordmark,
  "components/sidebar/SidebarShell.tsx": wordmark,
  "features/ui-layout/classic/ClassicSidebarShell.tsx": wordmark,
  "components/chat/home/SessionLoadingView.tsx": [['alt="DeepTutor"', 'alt="Leornian"']],
  "components/chat/home/ResponderList.tsx": [
    ['label="Dito"', `label="${assistantName}"`],
  ],
  "components/chat/home/SideChatResponderMenu.tsx": [assistantNameEdit],
  "components/chat/home/SessionViewerPanel.tsx": [
    assistantNameEdit,
    ["function sideChatTabFromPersisted(tab: PersistedSideChatTab): ViewerTab {\n  return {",
      `function sideChatTabFromPersisted(tab: PersistedSideChatTab): ViewerTab {
  const label = tab.sideChat.responder.kind === "dito" ? "${assistantName}" : tab.label;
  return {`],
    ['    label: tab.label,\n    context:', '    label,\n    context:'],
    ['      tabLabel: tab.label,\n      sideChat: tab.sideChat,', '      tabLabel: label,\n      sideChat: tab.sideChat,'],
  ],
  "components/quiz/QuizFollowupTabBody.tsx": [assistantNameEdit],
  "tests/viewer-launcher.spec.tsx": [
    [/\/Ask Dito\//g, `/Ask ${assistantName}/`],
    [/name: "Dito"/g, `name: "${assistantName}"`],
  ],
  "features/chat/trace/TracePresentation.tsx": [['agentName?.trim() || "DeepTutor"', 'agentName?.trim() || "Leornian"']],
  "features/notes/components/NoteBlockPreview.tsx": [
    ['src="/brand/color-full.png" alt="" width={1600} height={313}',
      'src="/brand/color-logo.png" alt="Leornian" width={64} height={64} className="mx-auto max-w-16"'],
  ],
  "features/notes/components/NoteReview.tsx": [["'deeptutor-flashcards.txt'", "'leornian-flashcards.txt'"]],
  "components/settings/ServicePreviewPanel.tsx": [[/deeptutor-preview/g, "leornian-preview"]],
  "lib/codex-oauth.ts": [['"DeepTutor returned an invalid Codex OAuth response."', '"Leornian returned an invalid Codex OAuth response."']],
  "lib/invidious-account-result.ts": [rename],
  "lib/version.ts": [rename],
  "tests/version.test.ts": [rename],
  "lib/settings-extensions.ts": [['  "update-checks": "/api/system/update/settings",\n', ""]],
  "next.config.js": [
    [/\/\/ Resolve the build-time application version[\s\S]*?\n\}\)\(\);/,
      'const APP_VERSION = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../../../..", "package.json"), "utf8")).version;'],
    [/  \/\/ Expose the build-time version to the browser so the sidebar badge\n  \/\/ can compare it against GitHub's latest release\.\n/, ""],
  ],
};

const productCopy = {
  "about.leornianDescription": [
    "Leornian is a local workspace for chat, study, and notes.",
    "Leornian 是用于聊天、学习与笔记的本机工作区。",
  ],
  "about.relatedProjects": ["Related projects", "相关项目"],
  "about.deeptutorAttribution": [
    "The interface and general workspace features build on DeepTutor’s open-source implementation.",
    "界面和通用工作区功能复用了 DeepTutor 的开源实现。",
  ],
  "about.librechatAttribution": [
    "The study workspace reuses selected LibreChat components and styles.",
    "学习工作区复用了 LibreChat 的部分组件和样式。",
  ],
  "Version, updates, and project resources": [
    "Leornian version and project credits",
    "Leornian 版本与相关项目",
  ],
  "usage.scope": ["Usage scope", "用量范围"],
  "usage.learningIncludes": [
    "Includes courses, notes, and immersive reading",
    "包含课程、笔记和沉浸式阅读",
  ],
  "usage.incompleteTokens": [
    "Calls with incomplete token usage: {{count}}. Totals use available counts.",
    "{{count}} 次调用的 token 用量不完整，汇总仅合计可用用量。",
  ],
  "usage.courseMedia": ["Course media generation", "课程图片与视频生成"],
  "usage.mediaCounts": [
    "{{images}} images · {{videos}} videos · {{running}} in progress · {{unknown}} unknown",
    "图片 {{images}} 次 · 视频 {{videos}} 次 · 进行中 {{running}} 次 · 结果未知 {{unknown}} 次",
  ],
  "e.g. HKUDS/DeepTutor": ["e.g. owner/repository", "例如 owner/repository"],
  "https://docs.deeptutor.info/": ["https://docs.example.org/", "https://docs.example.org/"],
  "settings.agentSetup.prompt": [
    "Help me configure this Leornian installation. Read the local README.md for startup and configuration instructions and AGENTS.md before editing the checkout. Identify the running instance and reuse its settings. Help me connect a provider and select the default chat model. Configure other services only if needed. Ask for my model choice or credential source if needed; do not ask me to paste keys into chat or print them. Verify the configuration on this instance and report what changed.",
    "请帮我配置当前安装的 Leornian。先阅读本地 README.md 中的启动与配置说明；如需编辑源码，先阅读 AGENTS.md。确认运行中的实例并保留已有设置。帮我连接提供方、选择默认聊天模型，其他服务按需配置。缺少模型选择或凭据来源时再问我，不要让我在聊天中粘贴密钥，也不要输出密钥。完成后核对当前实例并说明更改。",
  ],
};

export function brandLocale(path, text, companionName = assistantName) {
  const messages = JSON.parse(text);
  for (const [key, copy] of Object.entries(messages)) {
    if (typeof copy === "string") messages[key] = copy.replace(...rename).replace(/\bDito\b/g, companionName);
  }
  const lang = path.split("/")[1];
  for (const [key, [en, zh]] of Object.entries(productCopy)) {
    if (lang === "zh") messages[key] = zh;
    else if (lang === "en") messages[key] = en;
    else if (Object.hasOwn(messages, key)) delete messages[key];
  }
  return `${JSON.stringify(messages, null, 2)}\n`;
}
