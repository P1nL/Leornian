const extensionEditor = (value, start, dependencies, fields) => [
  ["useRef, useState", "useState"],
  [start, `  const save = useCallback(async () => {\n    const current = ${value};`],
  ...fields,
  [`  }, ${dependencies});\n\n  useEffect(() => {\n    registerExtension(`,
    `  }, [${value}${dependencies === "[t]" ? ", t" : ""}]);\n\n  useEffect(() => {\n    registerExtension(`],
];

export const settingsAutosavePatches = {
  "features/settings/store/SettingsStore.tsx": [
    ["  hasUnsavedChanges: boolean;", `  hasUnsavedChanges: boolean;
  autoSaving: boolean;
  autoSavePending: boolean;
  autoSaveBlocked: boolean;
  settingsSaveError: string | null;
  retrySettingsSave: () => Promise<void>;`],
    ["  const [applying, setApplying] = useState(false);", `  const [applying, setApplying] = useState(false);
  const [autoSaving, setAutoSaving] = useState(false);
  const [settingsHydrated, setSettingsHydrated] = useState(false);
  const ownsLoadedSettings = useRef<(() => boolean) | null>(null);
  const [applyFailure, setApplyFailure] = useState<{ signature: string; message: string } | null>(null);
  const extensionWrites = useRef<Map<string, unknown> | null>(null);`],
    ["      if (ext.dirty) {", `      const writing = extensionWrites.current;
      if (ext.dirty || (ext.payload != null && writing?.has(key) &&
        JSON.stringify(writing.get(key)) !== JSON.stringify(ext.payload))) {`],
    ["    setSettingsError(null);\n    let settingsLoaded", `    ownsLoadedSettings.current = null;
    setSettingsHydrated(false);
    setSettingsError(null);
    let settingsLoaded`],
    ["      settingsLoaded = true;", `      ownsLoadedSettings.current = isCurrent;
      setSettingsHydrated(true);
      settingsLoaded = true;`],
    ["  const applyCatalog = useCallback(async () => {", `  const commitSettings = useCallback(async (automatic: boolean) => {
    if (extensionWrites.current || (automatic && !ownsLoadedSettings.current?.())) return;
    const signature = envelopeSignatureRef.current;`],
    ["      setApplying(false);\n      setSaving(false);", `      setApplying(false);
      setAutoSaving(false);
      setSaving(false);`],
    ["    setApplying(true);\n    // Save the payloads", `    setApplyFailure(null);
    setAutoSaving(automatic);
    setApplying(true);
    // Save the payloads`],
    ["    try {\n      const uiPayload = applyingExtensions", `    const writes = new Map(applyingExtensions.map(({ key, payload }) => [key, payload]));
    extensionWrites.current = writes;
    try {
      const uiPayload = applyingExtensions`],
    [`      const draftResponse = await apiFetch(apiUrl("/api/settings/draft"), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draftEnvelope()),
      });

      if (!isCurrent()) return;
      await asJsonOrThrow(draftResponse);
      if (!isCurrent()) return;`, `      if (!automatic) {
        const draftResponse = await apiFetch(apiUrl("/api/settings/draft"), {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(draftEnvelope()),
        });
        if (!isCurrent()) return;
        await asJsonOrThrow(draftResponse);
        if (!isCurrent()) return;
      }`],
    ["        if (key === \"ui\") applyUi(payload as UiSettings);", `        writes.delete(key);
        if (key === "ui") applyUi(payload as UiSettings);`],
    [`      if (catalogEditable) {
        const response = await apiFetch(apiUrl("/api/settings/apply"), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        });`, `      if (catalogEditable && (!automatic || JSON.stringify(catalog) !== JSON.stringify(draft))) {
        const response = await apiFetch(apiUrl(automatic ? "/api/settings/catalog" : "/api/settings/apply"), {
          method: automatic ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: automatic ? JSON.stringify({ catalog: draft }) : undefined,
        });`],
    ["        setDraft(cloneCatalog(payload.catalog));\n        invalidateLLMOptionsCache();", `        setDraft((current) => current === draft ? cloneCatalog(payload.catalog) : current);
        invalidateLLMOptionsCache();`],
    [`      } else {
        const response = await apiFetch(apiUrl("/api/settings/draft"), {
          method: "DELETE",
        });`, `      } else if (!automatic) {
        const response = await apiFetch(apiUrl("/api/settings/draft"), {
          method: "DELETE",
        });`],
    [`      setDraftRevision((value) => value + 1);
      setToast(t("Applied"));
    } catch (err) {
      if (!isCurrent()) return;
      setToast(
        t("Could not apply: {{message}}", {
          message: err instanceof Error ? err.message : String(err),
        }),
      );
    } finally {
      if (isCurrent()) setApplying(false);
    }
  }, [
    captureSettingsOwnership,
    draft,`, `      if (!automatic || applyingExtensions.some(({ key, save }) => !save || !extensionsRef.current.has(key))) {
        setDraftRevision((value) => value + 1);
      }
      setToast(t(automatic ? "Settings saved" : "Applied"));
    } catch (err) {
      if (!isCurrent()) return;
      const message = t(automatic ? "Could not save settings: {{message}}" : "Could not apply: {{message}}", {
        message: err instanceof Error ? err.message : String(err),
      });
      setApplyFailure({ signature, message });
      setToast(message);
    } finally {
      if (extensionWrites.current === writes) extensionWrites.current = null;
      if (isCurrent()) {
        setApplying(false);
        setAutoSaving(false);
      }
    }
  }, [
    captureSettingsOwnership,
    catalog,
    draft,`],
    ["  /** Stage a named preset", `  const applyCatalog = useCallback(() => commitSettings(false), [commitSettings]);
  const retrySettingsSave = useCallback(() => commitSettings(true), [commitSettings]);

  /** Stage a named preset`],
    ["      setToast(t(\"Draft discarded\"));", `      setApplyFailure(null);
      setToast(t("Draft discarded"));`],
    ["  const hasUnsavedChanges = draftState === \"unsaved\";", `  const hasUnsavedChanges = draftState === "unsaved";
  const settingsSaveError = hasUnsavedChanges || storedDraft
    ? applyFailure?.signature === envelopeSignature ? applyFailure.message : null
    : null;
  const autoSaveBlocked = hasUnsavedChanges && !storedDraft &&
    Boolean(catalogEditable && firstIncompleteModel(draft));
  const autoSavePending = settingsHydrated && Boolean(ownsLoadedSettings.current?.()) &&
    hasUnsavedChanges && !storedDraft &&
    !autoSaveBlocked && !settingsSaveError;

  useEffect(() => {
    if (!autoSavePending || saving || applying) return;
    const timer = window.setTimeout(() => void retrySettingsSave(), 500);
    return () => window.clearTimeout(timer);
  }, [autoSavePending, envelopeSignature, applying, saving, retrySettingsSave]);`],
    ["      hasUnsavedChanges,\n      theme:", `      hasUnsavedChanges,
      autoSaving,
      autoSavePending,
      autoSaveBlocked,
      settingsSaveError,
      retrySettingsSave,
      theme:`],
    ["      hasUnsavedChanges,\n      llmContextDetection,", `      hasUnsavedChanges,
      autoSaving,
      autoSavePending,
      autoSaveBlocked,
      settingsSaveError,
      retrySettingsSave,
      llmContextDetection,`],
  ],
  "components/settings/SettingsPageContent.tsx": [
    ["const { settingsLoading, saving, applying }", "const { settingsLoading, saving, applying, autoSaving }"],
    ["<fieldset disabled={saving || applying}", "<fieldset disabled={saving || (applying && !autoSaving)}"],
  ],
  "components/settings/SettingsMain.tsx": [
    ["import { useEffect, useRef, useState }", "import { useCallback, useEffect, useRef, useState }"],
    ["import { SettingsToolbar } from './SettingsToolbar'", "import { SettingsSaveStatus } from '@/leornian/SettingsSaveStatus'"],
    ["const { hasUnsavedChanges, saveDraft, saving, applying, toast, setActiveSection }", "const { hasUnsavedChanges, autoSavePending, saveDraft, saving, applying, toast, setActiveSection }"],
    ["  const [mobileOpen, setMobileOpen]", "  const [returnPending, setReturnPending] = useState(false)\n  const [mobileOpen, setMobileOpen]"],
    ["  const returnToApp = () => {", "  const returnToApp = useCallback(() => {"],
    [`    router.push(destination)
  }
  const returnButton`, `    router.push(destination)
  }, [router])

  useEffect(() => {
    if (!returnPending || autoSavePending || applying) return
    setReturnPending(false)
    if (!hasUnsavedChanges) returnToApp()
  }, [returnPending, autoSavePending, applying, hasUnsavedChanges, returnToApp])

  const returnButton`],
    [`      disabled={saving || applying}
      onClick={() => (hasUnsavedChanges ? setLeaving(true) : returnToApp())}`, `      disabled={saving || returnPending}
      onClick={() => {
        if (autoSavePending || applying) setReturnPending(true)
        else if (hasUnsavedChanges) { setLeaveFailed(false); setLeaving(true) }
        else returnToApp()
      }}`],
    ["        <SettingsToolbar />", "        <SettingsSaveStatus />"],
  ],
  "components/settings/SettingsPresetsPanel.tsx": [
    ["const { stagePreset, saving }", "const { stagePreset, saving, applying }"],
    ["    if (saving) return;", "    if (saving || applying) return;"],
    ["disabled={saving || !enabled}", "disabled={saving || applying || !enabled}"],
  ],
  "features/settings/sections/AttachmentsSettingsSection.tsx": extensionEditor(
    "draft",
    `  // Flush through the global Apply (top toolbar) instead of a local button.
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const save = useCallback(async () => {
    const current = draftRef.current;`,
    "[t]", [["      setDraft(normalizeDraft(next));", "      setDraft(value => value === current ? normalizeDraft(next) : value);"]],
  ),
  "features/settings/sections/StartersSettingsSection.tsx": extensionEditor(
    "draft",
    `  // Flush through the global Apply (top toolbar) instead of a local button.
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const save = useCallback(async () => {
    const current = draftRef.current;`,
    "[t]", [["      setDraft({ ...next.settings });", "      setDraft(value => value === current ? { ...next.settings } : value);"]],
  ),
  "features/settings/sections/MemorySettingsSection.tsx": extensionEditor(
    "settings",
    `  // Latest-save ref so the closure handed to registerExtension always
  // reflects the current settings without re-registering on each render.
  const settingsRef = useRef<MemorySettingsDTO | null>(null);
  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);
  const save = useCallback(async () => {
    const current = settingsRef.current;`,
    "[]", [["    setSettings(data);\n    setServerSnapshot(data);", "    setSettings(value => value === current ? data : value);\n    setServerSnapshot(data);"]],
  ),
  "features/settings/sections/CapabilitiesSettingsSection.tsx": extensionEditor(
    "settings",
    `  const settingsRef = useRef(settings);
  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);
  const save = useCallback(async () => {
    const current = settingsRef.current;`,
    "[t]", [["    setSettings(data);\n    setServerSnapshot(data);", "    setSettings(value => value === current ? data : value);\n    setServerSnapshot(data);"]],
  ),
  "components/settings/WebFetchBackendCard.tsx": [
    ["useRef, useState", "useState"],
    [`  // Flush through the global Apply (top toolbar) instead of a local button.
  // Refs keep the registered \`\`save\`\` closure reading the latest draft.
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const save = useCallback(async () => {
    const current = draftRef.current;`, `  const save = useCallback(async () => {
    const current = draft;`],
    ["      setDraft(next.settings.backend);", "      setDraft(value => value === current ? next.settings.backend : value);"],
    ["  }, [t]);\n\n  useEffect(() => {\n    if (catalogEditable", "  }, [draft, t]);\n\n  useEffect(() => {\n    if (catalogEditable"],
  ],
  "components/settings/ChatResponseTimeoutSection.tsx": [
    ["useRef, useState", "useState"],
    [`  // Flush through the global Apply (top toolbar) instead of a local button.
  const secondsRef = useRef(seconds);
  secondsRef.current = seconds;
`, ""],
    ["      const value = clampChatResponseTimeout(secondsRef.current);", "      const value = clampChatResponseTimeout(seconds);"],
    ["      setSeconds(value);", "      setSeconds(current => current === seconds ? value : current);"],
    ["  }, [t]);", "  }, [seconds, t]);"],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ['                aria-label={t("Provider settings")}', '                key={source.id}\n                aria-label={t("Provider settings")}'],
    ['                            label={t("Provider URL")}', '                            label={t("Provider URL")}\n                            commitOnBlur'],
    ['                              label={t("Extra headers (JSON)")}', '                              label={t("Extra headers (JSON)")}\n                              commitOnBlur'],
    ["                        automatic={Boolean(connection.api_key || (!option?.requires_api_key && (connection.base_url || defaultBaseUrl)))}\n", ""],
    ['                          await stageRegistry({ kind: "provider", ref: source.ref, delete: true });',
      '                          if (!window.confirm(t("Remove this provider?"))) return;\n                          await stageRegistry({ kind: "provider", ref: source.ref, delete: true });'],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ['  const remove = async () => {\n    await stageRegistry({ kind: "model",',
      '  const remove = async () => {\n    if (!window.confirm(t("Remove this model configuration?"))) return;\n    await stageRegistry({ kind: "model",'],
  ],
  "components/settings/RegistryControls.tsx": [
    ['  type = "text",\n  disabled = false,', '  type = "text",\n  disabled = false,\n  commitOnBlur = type === "password",'],
    ["  type?: string;\n  disabled?: boolean;\n}) {\n  const id = useId();", `  type?: string;
  disabled?: boolean;
  commitOnBlur?: boolean;
}) {
  const id = useId();
  const [editingValue, setEditingValue] = useState<string | null>(null);`],
    [`        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}`, `        value={editingValue ?? value}
        onChange={(event) => {
          if (commitOnBlur) setEditingValue(event.target.value);
          else onChange(event.target.value);
        }}
        onBlur={() => {
          if (editingValue !== null && editingValue !== value) onChange(editingValue);
          setEditingValue(null);
        }}
        onKeyDown={(event) => {
          if (commitOnBlur && event.key === "Enter" && !event.nativeEvent.isComposing) event.currentTarget.blur();
        }}
        placeholder={placeholder}`],
  ],
  "features/settings/sections/AppearanceSettingsSection.tsx": [
    ["Customize the visual theme, learning text, and code blocks. Apply changes using the bar below.",
      "Customize the visual theme, learning text, and code blocks."],
  ],
  "components/settings/SettingsOverview.tsx": [
    ["Make DeepTutor feel at home. Apply your preferences using the bar below.",
      "Make DeepTutor feel at home. Changes are saved automatically."],
    ['t("3. Apply and check")', 't("3. Check service status")'],
    ["Apply your changes using the bottom bar, then check service status before starting a conversation.",
      "Check service status before starting a conversation."],
  ],
  "features/settings/sections/DocumentParsingSettingsSection.tsx": [
    ["                  \"Apply pending settings using the bar below.\",", "                  \"Changes are saved automatically.\","],
    ["          {t(\n            \"Apply pending settings using the bar below.\",", "          {t(\n            \"Changes are saved automatically.\","],
  ],
  "components/settings/ServiceConfigEditor.tsx": [
    ['t("Apply pending settings using the bar below.")', 't("Changes are saved automatically.")'],
  ],
};

export const settingsAutosaveCopy = [
  ["Settings saved", "设置已保存"],
  ["Saving settings…", "正在保存设置…"],
  ["Could not save settings: {{message}}", "设置未保存：{{message}}"],
  ["Add the missing model ID to save your changes.", "补全模型标识后自动保存。"],
  ["Review your saved draft before using it.", "请先检查已保存的草稿。"],
  ["Use saved draft", "启用已保存的草稿"],
  ["Customize the visual theme, learning text, and code blocks.", "调整界面主题、学习文字和代码块样式。"],
  ["Make DeepTutor feel at home. Changes are saved automatically.", "按自己的习惯调整界面，设置会自动保存。"],
  ["Changes are saved automatically.", "更改会自动保存。"],
  ["3. Check service status", "3. 检查服务状态"],
  ["Check service status before starting a conversation.", "开始对话前检查服务状态。"],
  ["Remove this provider?", "确定移除此提供方？"],
  ["Remove this model configuration?", "确定移除此模型配置？"],
];
