export const materialSettingsPatches = {
  "locales/zh/app.json": [
    ['"guidedLearning.title": "精通之路"', '"guidedLearning.title": "学习"'],
    ['"Mastery Path": "精通之路"', '"Mastery Path": "学习"'],
    ['"Mastery path": "精通之路"', '"Mastery path": "学习"'],
    ["新建精通之路", "新建学习"],
    ["全部精通之路", "全部学习"],
    [/开始精通之路/g, "开始学习", 3],
    [/精通之路/g, "学习路线", 8],
    [/精通目标/g, "学习目标", 9],
    ["精通大纲", "学习大纲"],
    ["精通会话", "学习会话"],
    ["你想精通什么？", "你想学什么？"],
  ],
  "locales/en/app.json": [
    ['"Mastery Path": "Mastery Path"', '"Mastery Path": "Learning"'],
    ['"Mastery path": "Mastery path"', '"Mastery path": "Learning"'],
    ['"Mastery goal names": "Mastery goal names"', '"Mastery goal names": "Learning goal names"'],
  ],
  "features/settings/sections/ToolsSettingsSection.tsx": [
    ['mastery: { zh: "精通路径", en: "Mastery Path" }', 'mastery: { zh: "学习", en: "Learning" }'],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ["  retrySettingsSave: () => Promise<void>;", "$&\n  saveModelCatalog: (next: Catalog) => Promise<boolean>;"],
    ["const commitSettings = useCallback(async (automatic: boolean, preferencesOnly = false) => {",
      `const commitSettings = useCallback(async (automatic: boolean, preferencesOnly = false, modelUpdate?: Catalog) => {
    if (modelUpdate && (!catalogEditable || pendingRef.current.size || JSON.stringify(catalog) !== JSON.stringify(draft))) return;
    const submittedCatalog = modelUpdate ?? draft;`],
    ["const incomplete = firstIncompleteModel(draft);", "const incomplete = firstIncompleteModel(submittedCatalog);"],
    ["(!automatic || JSON.stringify(catalog) !== JSON.stringify(draft))",
      "(!automatic || JSON.stringify(catalog) !== JSON.stringify(submittedCatalog))"],
    ["body: automatic ? JSON.stringify({ catalog: draft })", "body: automatic ? JSON.stringify({ catalog: submittedCatalog })"],
    [`      setToast(t(automatic ? "Settings saved" : "Applied"));
    } catch (err) {`, `      if (modelUpdate) return true;
      setToast(t(automatic ? "Settings saved" : "Applied"));
    } catch (err) {
      if (modelUpdate) throw err;`],
    [`  const applyCatalog = useCallback(() => commitSettings(false), [commitSettings]);
  const retrySettingsSave = useCallback(() => commitSettings(true,
    applyFailure?.signature === envelopeSignatureRef.current && applyFailure?.preferencesOnly === true),
    [commitSettings, applyFailure]);`,
    `  const applyCatalog = useCallback(async () => { await commitSettings(false); }, [commitSettings]);
  const retrySettingsSave = useCallback(async () => {
    await commitSettings(true, applyFailure?.signature === envelopeSignatureRef.current && applyFailure?.preferencesOnly === true);
  }, [commitSettings, applyFailure]);
  const saveModelCatalog = useCallback(async (next: Catalog) =>
    (await commitSettings(true, false, next)) === true, [commitSettings]);`],
    [/      retrySettingsSave,\n/g, "$&      saveModelCatalog,\n", 2],
  ],
};
