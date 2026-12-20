export const settingsTestLocale = {
  "tests/provider-registry-workflow.spec.tsx": [
    ["  useTranslation: () => ({", '$&\n    i18n: { language: "en", resolvedLanguage: "en" },'],
  ],
};

const navigationCopy = {
  en: ["General & appearance", "Learning & chat", "Materials & knowledge", "Tools & agents", "Workspaces & data", "System & about", "Interface language and appearance", "Material processing and retrieval", "OCR, embedding models, and search reranking.", "Version, updates, and project resources"],
  zh: ["通用与外观", "学习与对话", "资料与知识库", "工具与智能体", "工作区与数据", "系统与关于", "界面语言和外观", "资料处理与检索", "文字识别、向量模型与搜索重排。", "版本、更新与项目资源"],
  de: ["Allgemein & Darstellung", "Lernen & Chat", "Materialien & Wissen", "Werkzeuge & Agenten", "Arbeitsbereiche & Daten", "System & Info", "Oberflächensprache und Darstellung", "Materialverarbeitung und Suche", "OCR, Einbettungsmodelle und Neusortierung der Suchergebnisse.", "Version, Updates und Projektressourcen"],
  fr: ["Général et apparence", "Apprentissage et chat", "Documents et connaissances", "Outils et agents", "Espaces et données", "Système et à propos", "Langue et apparence de l’interface", "Traitement et recherche de documents", "OCR, modèles de plongement et reclassement des résultats.", "Version, mises à jour et ressources du projet"],
  ja: ["一般と外観", "学習とチャット", "教材とナレッジ", "ツールとエージェント", "ワークスペースとデータ", "システムとアプリ情報", "表示言語と外観", "教材の処理と検索", "OCR、埋め込みモデル、検索結果の再ランキング。", "バージョン、更新、プロジェクト情報"],
  pl: ["Ogólne i wygląd", "Nauka i czat", "Materiały i wiedza", "Narzędzia i agenci", "Obszary robocze i dane", "System i informacje", "Język i wygląd interfejsu", "Przetwarzanie i wyszukiwanie materiałów", "OCR, modele osadzeń i zmiana kolejności wyników.", "Wersja, aktualizacje i zasoby projektu"],
  pt: ["Geral e aparência", "Aprendizagem e conversa", "Materiais e conhecimento", "Ferramentas e agentes", "Espaços e dados", "Sistema e informações", "Idioma e aparência da interface", "Processamento e busca de materiais", "OCR, modelos de embeddings e reordenação dos resultados.", "Versão, atualizações e recursos do projeto"],
  tr: ["Genel ve görünüm", "Öğrenme ve sohbet", "Materyaller ve bilgi", "Araçlar ve ajanlar", "Çalışma alanları ve veriler", "Sistem ve hakkında", "Arayüz dili ve görünümü", "Materyal işleme ve arama", "OCR, gömme modelleri ve sonuçları yeniden sıralama.", "Sürüm, güncellemeler ve proje kaynakları"],
  uk: ["Загальне й вигляд", "Навчання та чат", "Матеріали та знання", "Інструменти й агенти", "Робочі простори й дані", "Система та відомості", "Мова та вигляд інтерфейсу", "Обробка й пошук матеріалів", "OCR, моделі векторизації та повторне ранжування результатів.", "Версія, оновлення та ресурси проєкту"],
  vi: ["Chung và giao diện", "Học tập và trò chuyện", "Tài liệu và kiến thức", "Công cụ và tác nhân", "Không gian làm việc và dữ liệu", "Hệ thống và giới thiệu", "Ngôn ngữ và giao diện", "Xử lý và tìm kiếm tài liệu", "OCR, mô hình nhúng và xếp hạng lại kết quả.", "Phiên bản, bản cập nhật và tài nguyên dự án"],
};

export const settingsWorkflow = {
  "lib/model-catalog-types.ts": [
    ["  course_reasoning_efforts?: Record<string, string>;", `$&
  course_token_rates?: {
    currency: string;
    input?: number;
    read?: number;
    write?: number;
    output?: number;
  };`],
  ],
  "features/chat/messages/UsageFooter.tsx": [
    ["import type { ReplyUsage } from './CourseCallDetails'",
      "import { courseCostRows, type ReplyUsage } from './CourseCallDetails'"],
    ["  const rows = [", "$&\n    ...courseCostRows(summary.courseCalls, i18n.language),"],
  ],
  "lib/provider-registry.ts": [
    ["  Object.assign(source, { [field]: value });",
      '$&\n  if (field === "api_format") delete source.wire_api;'],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ['  const apiFormat = connection?.api_format ||',
      `  const legacyFormat = connection?.wire_api === "responses" ? "openai_responses"
    : connection?.wire_api === "chat_completions" ? "openai_chat" : undefined;
  const apiFormat = (connection?.api_format !== "auto" && connection?.api_format) || legacyFormat ||`],
  ],
  "components/settings/ServiceConfigEditor.tsx": [
    ['  auto: "Chat Completions for most endpoints; Responses for OpenAI reasoning models, with fallback.",\n', ""],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    ['it("uses live service metadata while manual choices survive reprobes and credential edits", () => {',
      `it("clears a legacy protocol when the user switches back to Auto", () => {
  const source = providerRegistry(live)[0];
  source.source.wire_api = "chat_completions";
  updateProvider(live, source.ref, "api_format", "auto");
  expect(source.source.api_format).toBe("auto");
  expect(source.source.wire_api).toBeUndefined();
});

$&`],
  ],
  ...Object.fromEntries(Object.entries(navigationCopy).map(([language, labels]) => [
    `locales/${language}/app.json`,
    [[/^[\s\S]+$/g, text => {
      const catalog = JSON.parse(text);
      const entries = navigationCopy.en.flatMap((key, index) =>
        key in catalog ? [] : [`  ${JSON.stringify(key)}: ${JSON.stringify(labels[index])},`]);
      return text.replace("{", `{\n${entries.join("\n")}`);
    }]],
  ])),
  "tests/appearance-settings-page.test.ts": [
    ['  "components",\n  "settings",\n  "SettingsOverview.tsx",', '  "leornian",\n  "SettingsPreferences.tsx",'],
    ["language settings live on Overview instead of Appearance", "language settings share a control outside Appearance"],
    ['  assert.match(overview, /title=\\{t\\("Language"\\)\\}/);', '  assert.match(overview, /Interface language/);'],
    [`overview.indexOf('t("Model output language")')`, `overview.indexOf('"Model output language"')`],
  ],
  "components/sidebar/ResourcesNavigation.tsx": [
    ["import { useTranslation }", `import { Archive, ChartColumn, History } from 'lucide-react'
$&`],
    ['  return <Shelf groups={groups} titled={false} />', `  const { i18n } = useTranslation()
  const zh = i18n.language.startsWith('zh')
  return <>
    <Shelf groups={groups} titled={false} />
    <Section title={zh ? '我的记录' : 'My activity'}>
      <div className="dt-entry-stack">
        <NavigationRow href="/settings/progress" label={zh ? '学习进度' : 'Learning progress'} icon={History} />
        <NavigationRow href="/settings/usage" label={zh ? '用量统计' : 'Usage statistics'} icon={ChartColumn} />
        <NavigationRow href="/settings/archive" label={zh ? '已归档的对话' : 'Archived conversations'} icon={Archive} />
      </div>
    </Section>
  </>`],
  ],
  "features/settings/sections/StartersSettingsSection.tsx": [
    ['  const { t } = useTranslation();', '  const { t, i18n } = useTranslation();'],
    ['      <ChatResponseTimeoutSection />', ""],
    [/      \{!loading && payload && draft && \(\n        <SettingSection\n          title=\{t\("Starting points"\)\}[\s\S]*?<\/SettingSection>\n      \)\}\n([\s\S]*?<\/SettingSection>\n      \)\})/g,
      (both, composer) => `${composer}
      <details className="dt-preferences-advanced">
        <summary>{i18n?.language?.startsWith("zh") ? "高级选项" : "Advanced options"}</summary>
        <ChatResponseTimeoutSection />
${both.slice(0, -composer.length)}
      </details>`],
  ],
  "features/settings/sections/AttachmentsSettingsSection.tsx": [
    [/          <SettingSection\n            title=\{t\("Extraction budgets"\)\}[\s\S]*?<\/SettingSection>/g,
      `          <details className="dt-preferences-advanced">
            <summary>{t("Extraction budgets")}</summary>
$&
          </details>`],
  ],
  "features/settings/sections/MemorySettingsSection.tsx": [
    [/      <SettingSection\n        title=\{t\("Update mode"\)\}[\s\S]*?<\/SettingSection>(?=\n    <\/div>)/g,
      `      <details className="dt-preferences-advanced">
        <summary>{t("Advanced settings")}</summary>
$&
      </details>`],
  ],
  "components/settings/SettingsTourOverlay.tsx": [
    [/const el = document\.querySelector\(`\[data-tour="\$\{guideStep.target\}"\]`\);/g, `const view = document.querySelector('[data-settings-view]:not([inert])');
      const el = Array.from(view?.querySelectorAll(\`[data-tour="\${guideStep.target}"]\`) ?? []).find(item => item.getClientRects().length)
        ?? view?.querySelector("h2, h1");`, 2],
    ['if (el) {\n        // Scroll the target', 'if (el && !view?.getAnimations().length) {\n        // Scroll the target'],
    ['el.scrollIntoView({ behavior: "smooth", block: "center" });', 'el.scrollIntoView({ behavior: "instant", block: "center" });'],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ["export function SettingsProvider(", `function autoSavePreference(key: string) {
  return ["ui", "chat-starters", "chat-timeout", "chat-attachments", "capabilities", "tools", "learner-profile", "memory"].includes(key);
}

$&`],
    ["  catalogDirty: boolean;", "$&\n  connectionDirty: boolean;"],
    ["useState<{ signature: string; message: string } | null>(null)", "useState<{ signature: string; message: string; preferencesOnly: boolean } | null>(null)"],
    ["      return { key, payload, save: ext?.dirty ? ext.save : null };\n    },\n    );", `      return { key, payload, save: ext?.dirty ? ext.save : null };
    }).filter(({ key }) => !preferencesOnly || autoSavePreference(key));`],
    ["setApplyFailure({ signature, message });", "setApplyFailure({ signature, message, preferencesOnly });"],
    ["const retrySettingsSave = useCallback(() => commitSettings(true), [commitSettings]);",
      `const retrySettingsSave = useCallback(() => commitSettings(true,
    applyFailure?.signature === envelopeSignatureRef.current && applyFailure?.preferencesOnly === true),
    [commitSettings, applyFailure]);`],
    ["  const differsFromLive = pendingSignature", `  const pendingKeys = useMemo(() => Object.keys(JSON.parse(pendingSignature)), [pendingSignature]);
  const connectionDirty = pendingKeys.some(key => !autoSavePreference(key));
$&`],
    ['    pendingSignature !== "{}" && !settingsSaveError;', "    pendingKeys.some(autoSavePreference) && !settingsSaveError;"],
    [/      catalogDirty,\n/g, "$&      connectionDirty,\n", 2],
    ["              pendingRef.current.set(key, value);", '              if (key !== "ui-layout" && !key.startsWith("guardian:")) pendingRef.current.set(key, value);'],
  ],
  "tests/settings-unified-draft.spec.tsx": [
    ['it("keeps edits across pages, saves a real draft, and applies every page from one toolbar", async () => {',
      `it("saves ordinary preferences without promoting model and connection edits", async () => {
  live.services.llm.profiles.push({ id: "stored", name: "Current", binding: "custom", base_url: "", api_key: "", api_version: "", models: [] });
  render(<App />);
  await ready();
  fireEvent.change(screen.getByLabelText("workspace"), { target: { value: "/pending" } });
  await act(async () => {
    settings.mutateCatalog(next => { next.services.llm.profiles[0].name = "Pending"; });
    await settings.updateLanguage("zh");
  });
  await waitFor(() => expect(writes("/api/settings/ui")).toHaveLength(1), { timeout: 2500 });
  expect(writes("/api/settings/catalog")).toHaveLength(0);
  expect(writes("/api/settings/workspace")).toHaveLength(0);
  expect(settings.catalogDirty && settings.connectionDirty).toBe(true);
  await act(async () => settings.retrySettingsSave());
  expect(writes("/api/settings/workspace")).toHaveLength(1);
  expect(writes("/api/settings/catalog")).toHaveLength(1);
  expect(settings.hasUnsavedChanges).toBe(false);
});

$&`],
  ],
};

export const settingsRedesignPatches = {
  "tests/ui-layout.spec.tsx": [
    ["shares the product sidebar while switching layout tokens", "keeps modern tokens and sidebar even when a legacy client requests classic"],
    ["Learning Space / Chat / Deep Solve", "navigation.resources / Auto / Deep Solve"],
    ["'data-ui-layout', 'classic'", "'data-ui-layout', 'modern'"],
    [/it\('applies a drafted layout[\s\S]+$/g, `it('ignores obsolete layout and guardian settings from saved drafts', async () => {
  await applyExtensionPayload('ui-layout', 'classic')
  await applyExtensionPayload('ui-layout', 'retro')
  await applyExtensionPayload('guardian:materials:previous', [])
  expect(localStorage.getItem(UI_LAYOUT_STORAGE_KEY)).toBeNull()
})
`],
  ],
  "tests/settings-main-save-navigation.spec.tsx": [
    ["@/components/settings/SettingsNav", "@/leornian/SettingsNavigation"],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    ['"/settings/llm?provider="', '"/settings/llm?add=1&provider="'],
    ['  fireEvent.change(url, { target: { value: "https://gateway.test/minimax" } });', "$&\n  fireEvent.blur(url);"],
    ["automatically lists models after key edits settle, using only the latest key", "waits for explicit provider testing and sends only the latest key"],
    ['    await act(async () => { await vi.advanceTimersByTimeAsync(1); });\n    expect(mocks.fetch).toHaveBeenCalledTimes(1);',
      `    fireEvent.blur(key);
    await act(async () => { await vi.advanceTimersByTimeAsync(1500); });
    expect(mocks.fetch).not.toHaveBeenCalled();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Test provider" })); });
    expect(mocks.fetch).toHaveBeenCalledTimes(1);`],
  ],
  "components/settings/ProviderServices.tsx": [
    ["import { useSettingsSectionAddress }", 'import { ProviderModelPicker } from "@/leornian/ModelServiceSuggestions";\n$&'],
    ['      <div className="grid gap-2.5 sm:grid-cols-2">', "      <ProviderModelPicker source={source} onChange={onChange} />\n$&"],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ["`/settings/${path}?provider=", "`/settings/${path}?add=1&provider="],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["import { useSettingsSectionAddress }", `import { useServiceSuggestions } from "@/leornian/ModelServiceSuggestions";
import { withServiceChoices, type ModelService } from "@/leornian/model-services";
import { updateProvider } from "@/lib/provider-registry";
$&`],
    ["const create = (requested?: string[]) => {", "const create = (requested?: string[], choices: ModelService[] = []) => {"],
    ["      for (const { value, profileId, modelId } of entries) {", `      if (choices.length) updateProvider(next, source.ref, "service_overrides",
        withServiceChoices(source.source.service_overrides, choices));
$&`],
    ["                onCreate={() => create()}", "                onCreate={choices => create(undefined, choices)}"],
    ["  onCreate: () => void;\n  onImport: (models: string[]) => void;", "  onCreate: (choices: ModelService[]) => void;\n  onImport: (models: string[], choices: ModelService[]) => void;"],
    ["  const title = t(\n    page === \"search\" ? \"Add search configuration\" : \"Add model\",",
      `  const suggestions = useServiceSuggestions(visible.find(item => item.id === provider), service === "search" ? [] : [modelId]);\n$&`],
    ["onCancel={onCancel} onCreate={onCreate} action=", "onCancel={onCancel} onCreate={() => onCreate(suggestions.choices)} action="],
    ["          {!modelId.trim() && (", "          {suggestions.control}\n$&"],
  ],
  "components/settings/BulkModelImport.tsx": [
    ["import { providerProbeInput,", `import { useServiceSuggestions } from "@/leornian/ModelServiceSuggestions";
import type { ModelService } from "@/leornian/model-services";
$&`],
    ["onImport: (models: string[]) => void;", "onImport: (models: string[], choices: ModelService[]) => void;"],
    ["  const filtered = models.filter", "  const suggestions = useServiceSuggestions(source, selected);\n$&"],
    ["          <div className=\"flex flex-wrap items-center gap-3\">", "          {suggestions.control}\n$&"],
    ["onImport(selected)", "onImport(selected, suggestions.choices)"],
  ],
  "components/settings/SettingsOverview.tsx": [
    [/^[\s\S]+$/g, '"use client";\nexport { LanguageSetting as default } from "@/leornian/SettingsPreferences";\n'],
  ],
  "components/settings/shared.tsx": [
    ['<div className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-6 border-t',
      '<div data-setting-title={title} className="flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-6 border-t'],
  ],
  "components/settings/SettingsPageContent.tsx": [
    [/const Guardian = dynamic\([\s\S]*?(?=const Connections = dynamic)/g, ""],
    ["  guardian: Guardian,\n", ""],
    ["  settingsPageFamily,\n", ""],
    [/  const family = settingsPageFamily\(key\)[\s\S]*?  \);\n/g, ""],
    [/      \{family.length > 1 && \([\s\S]*?<\/nav>\n      \)\}\n/g, ""],
  ],
  "app/(admin)/admin/users/page.tsx": [
    [/import \{ GuardianRelationshipsEditor \} from [^\n]+\n/g, ""],
    [/ +<GuardianRelationshipsEditor[\s\S]*?\/>\n/g, ""],
  ],
  "features/settings/navigation/settings-nav.ts": [
    ['  ShieldCheck,\n', ""],
    [/  \{\n    key: "guardian",[\s\S]*?\n  \},\n/g, ""],
    ['  overview: "general",', '  guardian: "general",\n$&'],
  ],
  "features/settings/navigation/settings-pages.ts": [
    [/\[\n  \{ label: 'Personal', keys:[\s\S]*?\n\]/g, `[
  { label: 'General & appearance', keys: ['general', 'appearance'] },
  { label: 'Learning & chat', keys: ['starters', 'learner-profile', 'memory', 'capabilities', 'progress'] },
  { label: 'Models & services', keys: ['connections', 'llm', 'task-models', 'embedding', 'search', 'voice', 'multimodal'] },
  { label: 'Materials & knowledge', keys: ['attachments', 'knowledge'] },
  { label: 'Tools & agents', keys: ['tools', 'agent-claude-code'] },
  { label: 'Workspaces & data', keys: ['workspace', 'data-migration', 'archive', 'usage'] },
  { label: 'System & about', keys: ['network', 'status', 'about'] },
]`],
    ["Interface language, layout, response language, and setup help", "Interface language and appearance"],
  ],
  "lib/settings-extensions.ts": [
    [/  if \(key === "ui-layout"\) \{[\s\S]*?\n  \}\n/g, '  if (key === "ui-layout" || key.startsWith("guardian:")) return;\n'],
    [/  const guardian = [\s\S]*?let body = guardian[^\n]+/g, `  const endpoint = isExtensionKey(key) ? EXTENSION_ENDPOINTS[key] : null;
  if (!endpoint) throw new Error(\`Unknown settings section: \${key}\`);
  let body = payload;`],
  ],
  "lib/ui-layout.ts": [
    [/^[\s\S]*?export type UiLayout/g, "export type UiLayout"],
    ['= ["classic", "modern"];', '= ["modern"];'],
    [/export function isUiLayout[\s\S]+$/g, `export function isUiLayout(value: unknown): value is UiLayout {
  return value === DEFAULT_UI_LAYOUT;
}
export function readStoredUiLayout(): UiLayout {
  return DEFAULT_UI_LAYOUT;
}
export function applyUiLayoutToDocument(_layout: UiLayout): void {
  if (typeof document !== "undefined") document.documentElement.setAttribute(UI_LAYOUT_ATTRIBUTE, DEFAULT_UI_LAYOUT);
}
export function writeStoredUiLayout(_layout: UiLayout): void {
  applyUiLayoutToDocument(DEFAULT_UI_LAYOUT);
}
`],
  ],
  "hooks/useUiLayout.ts": [
    [/^[\s\S]+$/g, `"use client";
import { DEFAULT_UI_LAYOUT, type UiLayout } from "@/lib/ui-layout";
export function useUiLayout(): UiLayout { return DEFAULT_UI_LAYOUT; }
`],
  ],
  "components/ThemeScript.tsx": [
    ["  UI_LAYOUT_STORAGE_KEY,\n", ""],
    [/      \/\/ UI layout tokens[\s\S]*?\n      \}\n(?=    \}\)\(\);)/g,
      "      document.documentElement.setAttribute('${UI_LAYOUT_ATTRIBUTE}', '${DEFAULT_UI_LAYOUT}');\n"],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ["  autoSavePending: boolean;", "  catalogDirty: boolean;\n$&"],
    ["const commitSettings = useCallback(async (automatic: boolean)", "const commitSettings = useCallback(async (automatic: boolean, preferencesOnly = false)"],
    ["if (catalogEditable) {\n      const incomplete = firstIncompleteModel(draft);",
      "if (!preferencesOnly && catalogEditable) {\n      const incomplete = firstIncompleteModel(draft);"],
    ["if (catalogEditable && (!automatic || JSON.stringify(catalog)", "if (!preferencesOnly && catalogEditable && (!automatic || JSON.stringify(catalog)"],
    [/  const differsFromLive = useMemo\([\s\S]*?\n  \);/g, `  const catalogDirty = useMemo(() => catalogEditable === true &&
    JSON.stringify(catalog) !== JSON.stringify(draft), [catalogEditable, catalog, draft]);
  const differsFromLive = pendingSignature !== "{}" || catalogDirty;`],
    ["    !autoSaveBlocked && !settingsSaveError;", '    pendingSignature !== "{}" && !settingsSaveError;'],
    ["window.setTimeout(() => void retrySettingsSave(), 500)", "window.setTimeout(() => void commitSettings(true, true), 500)"],
    ["[autoSavePending, envelopeSignature, applying, saving, retrySettingsSave]", "[autoSavePending, envelopeSignature, applying, saving, commitSettings]"],
    [/      autoSavePending,\n/g, "      catalogDirty,\n$&", 2],
  ],
};
