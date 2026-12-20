export const serviceWorkspacePatches = {
  "lib/model-catalog-types.ts": [
    [/  models_enabled\?: boolean;/g, `$&
  model_services?: Record<string, (keyof ProviderServiceOverrides)[]>;
  material_models?: { service: "ocr" | "rerank"; model: string; name: string }[];
  service_rates?: import("@/leornian/service-pricing").ServiceRates;`, 2],
  ],
  "lib/provider-registry.ts": [
    ['"service_overrides", "models_enabled"].includes(field)',
      '"service_overrides", "models_enabled", "model_services", "material_models", "service_rates"].includes(field)'],
    ["detectedServices(source.source.discovery).includes(kind)", "detectedServices(source.source.discovery, source).includes(kind)"],
  ],
  "tests/settings-unified-draft.spec.tsx": [
    ["saves ordinary preferences without promoting model and connection edits",
      "automatically saves models and preferences while unrelated workspace edits stay staged"],
    [`  expect(writes("/api/settings/catalog")).toHaveLength(0);
  expect(writes("/api/settings/workspace")).toHaveLength(0);
  expect(settings.catalogDirty && settings.connectionDirty).toBe(true);`,
      `  await waitFor(() => expect(writes("/api/settings/catalog")).toHaveLength(1));
  expect(writes("/api/settings/workspace")).toHaveLength(0);
  expect(settings.catalogDirty).toBe(false);
  expect(settings.connectionDirty).toBe(true);`],
  ],
  "lib/model-settings.ts": [
    ["  response?: string;", `$&
  sample?: import("@/leornian/ServiceSample").Sample;`],
  ],
  "tests/model-settings-workflow.spec.tsx": [
    ["  useTranslation: () => ({", '$&\n    i18n: { language: "en" },'],
    ['{ name: "Test model" }', '{ name: "Start test (charges may apply)" }'],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ["pendingKeys.some(autoSavePreference) && !settingsSaveError;",
      "(pendingKeys.some(autoSavePreference) || (catalogDirty && !autoSaveBlocked)) && !settingsSaveError;"],
    ["if (!preferencesOnly && catalogEditable && (!automatic || JSON.stringify(catalog)",
      "if (catalogEditable && (!preferencesOnly || !firstIncompleteModel(submittedCatalog)) && (!automatic || JSON.stringify(catalog)"],
    ['} from "@/lib/model-settings";', '$&\nimport { serviceSample } from "@/leornian/ServiceSample";'],
    ["      target.active_profile_id = runProfileId;", `      // A candidate can be tested before assignment. Only the diagnostic copy is activated.
      delete profile.provider_only;
      target.active_profile_id = runProfileId;`],
    ['            if (entry.type === "response" && entry.snippet)\n              update({ response: entry.snippet });',
      `            if (entry.type === "response") {
              update({ response: entry.snippet, sample: serviceSample(service, entry) });
            }`],
  ],
  "components/settings/ModelTestPanel.tsx": [
    ["import { TeachingCompatibility }", `import { ServiceSample } from '@/leornian/ServiceSample'
import { useCopy } from '@/leornian/CourseSettings'
import { TeachingCompatibility }`],
    ["  const { t } = useTranslation()", "  const { t } = useTranslation()\n  const c = useCopy()"],
    ["            {result.response && (", `            {result.sample && <ServiceSample sample={result.sample} />}
            {result.response && (`],
    ["running={Boolean(running)} action={current ? t('Test again') : t('Test model')}",
      `running={Boolean(running)} action={current ? c('重新测试（可能计费）', 'Retest (charges may apply)') : c('开始测试（可能计费）', 'Start test (charges may apply)')}`],
    ["        {service === 'llm' || service === 'task'", `        {service === 'stt' ? c('转写内置语音样例 “Welcome to the classroom.”', 'Transcribes “Welcome to the classroom.”')
          : service === 'videogen' ? c('生成一段海浪短片并检查返回的视频文件。', 'Generates a short ocean clip and checks the returned file.')
          : service === 'llm' || service === 'task'`],
  ],
};
