export const providerModelPatches = {
  "locales/zh/app.json": [
    ["请先在「设置 → 语言模型」配置或选择模型。", "请先在「设置 → 模型与服务」选择默认模型。"],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["function ModelEditor({\n  row,", "export function ModelEditor({\n  embedded = false,\n  row,"],
    ["  row: ModelRow;\n  sources: ProviderSource[];", "  embedded?: boolean;\n$&"],
    ['        <ModelFields>\n          <div className="space-y-2">\n            <label className="block space-y-1.5 text-[13px] font-medium">',
      '        <ModelFields>\n          {!embedded && <div className="space-y-2">\n            <label className="block space-y-1.5 text-[13px] font-medium">'],
    ['              {t("Manage provider connection")}\n            </Link>\n          </div>', '              {t("Manage provider connection")}\n            </Link>\n          </div>}'],
    ['{model && provider && !managed && service !== "search" && (', '{!embedded && model && provider && !managed && service !== "search" && ('],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    ["provider settings add a channel model by alias and retain links to each model page",
      "provider settings add a channel model by alias and edit its parameters in place"],
    [`  expect(
    within(editor).getByRole("link", { name: "Language models" }),
  ).toHaveAttribute("href", expect.stringContaining("/settings/llm?add=1&provider="));`,
    `  expect(within(editor).queryByRole("link", { name: "Language models" })).toBeNull();
  fireEvent.click(within(channel).getByRole("button", { name: "Configure Tutor (gateway/tutor)" }));
  const parameters = within(editor).getByRole("region", { name: "Model settings" });
  expect(within(parameters).getByLabelText("Model ID")).toHaveValue("gateway/tutor");
  expect(within(parameters).queryByLabelText("Configured provider")).toBeNull();`],
  ],
};

// The provider page owns the compact fields. Keep the existing editor for advanced settings.
export const providerRowPatches = {
  "lib/model-catalog-types.ts": [
    ["models: { id: string; services?: ServiceName[] }[];",
      "models: { id: string; services?: ServiceName[]; supported_reasoning_efforts?: string[] }[];"],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    [/export function ModelEditor\(([\s\S]*?)(  const task = draft\.services\.task;\n  const assignedToCourse = [\s\S]*?\n  \)\);)/,
      (_match, editor, rules) => `export function modelAssignments(draft: import("@/lib/model-catalog-types").Catalog, row: ModelRow) {
  const { service, profile, model } = row;
${rules}
  return { assignedToCourse, assignedToTask };
}

export function ModelEditor(${editor}  const { assignedToCourse, assignedToTask } = modelAssignments(draft, row);`],
    ['{model && (\n            <div className="space-y-2">\n              <RegistryModelIdField',
      '{!embedded && model && (\n            <div className="space-y-2">\n              <RegistryModelIdField'],
    ['<ModelParameters binding={speechProvider}', `<ModelParameters embedded={embedded}
            supportedLevels={provider?.source.discovery?.status === "connected"
              ? provider.source.discovery.models.find(item => item.id === model.model)?.supported_reasoning_efforts : undefined}
            binding={speechProvider}`],
    ['function ModelParameters({\n  binding,', 'function ModelParameters({\n  embedded, supportedLevels,\n  binding,'],
    ['  managed: boolean;\n}) {\n  const { t } = useTranslation();\n  const contextId',
      '  embedded?: boolean;\n  supportedLevels?: string[];\n$&'],
    ['<div className="grid gap-x-5 gap-y-4 lg:grid-cols-2">\n            <div className="space-y-2">',
      '<div className="grid gap-x-5 gap-y-4 lg:grid-cols-2">\n            {!embedded && <div className="space-y-2">'],
    ['</div>\n            <ModelReasoningFields binding={binding}',
      '</div>}\n            <ModelReasoningFields variant={embedded ? "course" : "all"} supportedLevels={supportedLevels} binding={binding}'],
    ['<div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4">\n\n          <button',
      '{!embedded && <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] pt-4">\n\n          <button'],
    ['</Tooltip>\n        </div>\n    </ModelEditorSurface>', '</Tooltip>\n        </div>}\n    </ModelEditorSurface>'],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    [/  expect\(screen\.queryByLabelText\("Model ID"\)\)\.toBeNull\(\);\n  const channel = within\(editor\)[\s\S]*?  expect\(within\(parameters\).queryByLabelText\("Configured provider"\)\).toBeNull\(\);/,
      `  const channel = within(within(editor).getByRole("region", { name: "Channel models" }));
  expect(channel.getAllByLabelText("Model ID")).toHaveLength(2);
  expect(channel.getAllByLabelText("Context length")[0]).toHaveValue(64000);
  fireEvent.click(channel.getByRole("button", { name: "Add model row" }));
  const id = channel.getAllByLabelText("Model ID")[2];
  expect(id).toHaveValue("");
  const save = channel.getAllByRole("button", { name: "Save model" })[2];
  expect(save).toBeDisabled();
  fireEvent.change(id, { target: { value: "gateway/tutor" } });
  fireEvent.click(channel.getByRole("button", { name: "Configure gateway/tutor" }));
  fireEvent.change(channel.getByLabelText("Display alias (optional)"), { target: { value: "Tutor" } });
  fireEvent.click(save);
  expect(channel.getByText("Tutor")).toBeTruthy();
  expect(within(editor).queryByRole("link", { name: "Language models" })).toBeNull();
  fireEvent.click(channel.getByRole("button", { name: "Configure Tutor (gateway/tutor)" }));
  const parameters = within(editor).getByRole("region", { name: "Model settings" });
  expect(within(parameters).queryByLabelText("Model ID")).toBeNull();
  expect(within(parameters).queryByLabelText("Configured provider")).toBeNull();
  expect(channel.getAllByLabelText("Model ID")[2]).toHaveValue("gateway/tutor");`],
  ],
};

export const providerControlPatches = {
  "lib/model-catalog-types.ts": [
    ["export type Discovery = {", "$&\n  service_model_ids?: string[];"],
  ],
  "lib/provider-registry.ts": [
    ["export function providerServiceSupport(", `import { detectedServices } from "@/leornian/model-services";\n\n$&`],
    [/  const detected = source\.source\.discovery\?\.status === "connected" && [^\n]+/,
      "  const detected = detectedServices(source.source.discovery).includes(kind);"],
  ],
  "components/settings/ProviderServices.tsx": [
    ["import { ProviderModelPicker }", `import { RotateCcw } from "lucide-react";\n$&`],
    ["  source,\n  onChange,", "  source,\n  onSelectModels,\n  onChange,"],
    ["  source: ProviderSource\n  onChange:", "  source: ProviderSource\n  onSelectModels: (ids?: string[]) => void\n  onChange:"],
    [/\{Object\.keys\(overrides\)\.length > 0 && \([\s\S]*?<\/button>\n        \)\}/,
      `<button type="button" aria-label={t('settings.providerServices.reset')} title={t('settings.providerServices.reset')}
          className="inline-flex size-9 shrink-0 items-center justify-center rounded-lg border border-border text-muted-foreground hover:bg-accent hover:text-foreground disabled:opacity-40"
          disabled={!Object.keys(overrides).length && !source.source.discovery?.service_model_ids}
          onClick={() => {
            if (source.source.discovery?.service_model_ids) onSelectModels(undefined)
            onChange({})
          }}>
          <RotateCcw size={16} aria-hidden />
        </button>`],
    ["<ProviderModelPicker source={source} onChange={onChange} />",
      "<ProviderModelPicker source={source} onChange={onSelectModels} />"],
    ["{t('settings.providerServices.description')}", `{uiLanguage.startsWith("zh")
          ? "根据所选模型和内置适配器识别服务类型。下方手动设置优先。"
          : "Detect services from the selected models and built-in adapters. Manual choices below take priority."}`],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ['import { TeachingCompatibility } from "./TeachingCompatibility";\n', ""],
    ['import { inputClass, selectClass, subPanelClass }', 'import { inputClass, selectClass }'],
    [/          <details className=\{`p-3\.5 \$\{subPanelClass\}`\}>\n[\s\S]*?\{t\("Model capabilities"\)\}[\s\S]*?<\/details>\n/, ""],
    [/<ModelTestPanel service=\{service\} profile=\{profile\} model=\{model\} \/>\}\n        \{service === "llm" && model && <TeachingCompatibility[\s\S]*?\/>\}/,
      `<ModelTestPanel service={service} profile={profile} model={model}
          teaching={service === "llm" ? { saved: Boolean(savedModel) } : undefined} />}`],
  ],
  "components/settings/ModelTestPanel.tsx": [
    ["import { ModelTestSurface }", `import { TeachingCompatibility } from './TeachingCompatibility'\n$&`],
    ["  model,\n}: {", "  model,\n  teaching,\n}: {\n  teaching?: { saved: boolean }"],
    [/  return \(\n(    <ModelTestSurface[\s\S]*?<\/p>)\n(      <div role="status"[\s\S]*?)\n    <\/ModelTestSurface>/,
      (_match, surface, details) => `  const report = <>\n${details}\n  </>
  if (teaching && model) return (
    <TeachingCompatibility key={JSON.stringify([profile.id, model.id])}
      profileId={profile.id} modelId={model.id} model={model.model} saved={teaching.saved}
      connection={current ? result : undefined}
      onTest={() => runDetailedTest(service, { profileId: profile.id, modelId: model.id })}>
      {report}
    </TeachingCompatibility>
  )
  return (
${surface}
      {report}
    </ModelTestSurface>`],
  ],
};

export const providerTestPatches = {
  "features/settings/store/SettingsStore.tsx": [
    [/selection\?: \{ profileId: string; modelId\?: string \},/g,
      "selection?: { profileId: string; modelId?: string; onSuccess?: () => void },", 2],
    ["        update({ state, message });\n        setDiagnosticsResults",
      `        update({ state, message });
        if (state === "success") selection?.onSuccess?.();
        setDiagnosticsResults`],
  ],
  "components/settings/ModelTestPanel.tsx": [
    ["onTest={() => runDetailedTest(service, { profileId: profile.id, modelId: model.id })}",
      "onTest={onSuccess => runDetailedTest(service, { profileId: profile.id, modelId: model.id, onSuccess })}"],
  ],
};

export const providerUnifiedServicesPatches = {
  "components/settings/ProviderServices.tsx": [
    ['import { ProviderModelPicker } from "@/leornian/ModelServiceSuggestions";\n', ""],
    ["      <ProviderModelPicker source={source} onChange={onSelectModels} />\n", ""],
    ["<h4 className=\"text-sm font-medium\">{t('settings.providerServices.title')}</h4>",
      `<h4 className="text-sm font-medium">{uiLanguage.startsWith("zh") ? "服务能力" : "Service capabilities"}</h4>`],
    ["根据所选模型和内置适配器识别服务类型。下方手动设置优先。", "勾选模型后自动识别服务。可在此停用服务或调整接入方式。"],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["function ModelParameters({\n  embedded, supportedLevels,", "export function ModelParameters({\n  embedded, supportedLevels,"],
    ['{fields.map(([field, label]) => (', '{fields.filter(([field]) => !embedded || !["dimension", "size", "resolution"].includes(field)).map(([field, label]) => ('],
  ],
  "components/settings/VoiceModelFields.tsx": [
    ["export function VoiceModelFields({", "$&\n  embedded,"],
    ["  service: 'tts' | 'stt'", "  embedded?: boolean\n$&"],
    ["{(service === 'stt' || Boolean(preset?.languages.length)) && (", "{(!embedded || service !== 'stt') && (service === 'stt' || Boolean(preset?.languages.length)) && ("],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    [/  const save = channel\.getAllByRole\("button", \{ name: "Save model" \}\)\[2\];\n  expect\(save\).toBeDisabled\(\);/,
      '  expect(channel.queryByRole("button", { name: "Save model" })).toBeNull();'],
    ['  fireEvent.change(id, { target: { value: "gateway/tutor" } });', '$&\n  fireEvent.blur(id);'],
    ['  fireEvent.click(save);\n  expect(channel.getAllByLabelText("Model alias")', '  expect(channel.getAllByLabelText("Model alias")'],
  ],
};

export const providerSelectionPatches = {
  "lib/model-catalog-types.ts": [
    ["export type Discovery = {", "$&\n  selected_model_ids?: string[];"],
    [/export type Catalog(?:Connection|Profile) = \{/g, "$&\n  models_enabled?: boolean;", 2],
  ],
  "lib/provider-registry.ts": [
    ['["name", "discovery", "service_overrides"].includes(field)',
      '["name", "discovery", "service_overrides", "models_enabled"].includes(field)'],
  ],
  "lib/reasoning-effort.ts": [
    ['  const modelName = (model ?? "").trim().toLowerCase();', `$&
  const id = modelName.split("/").at(-1) ?? "";
  const highEfforts = ["low", "medium", "high", "xhigh", "max"];
  if (/^gpt-6(?:-astra|\\.1-sol|\\.2-(?:astra|sol)|\\.3-astra)$/.test(id)) {
    return options(highEfforts, current);
  }
  if (/^gpt-6(?:-sol|-luna|\\.1-terra)$/.test(id)) {
    return options(["none", ...highEfforts], current);
  }
  if (/^deepseek-(?:flash|v4(?:\\.1)?-flash|v4-pro)$/.test(id)) {
    return options(["none", "low", "high", "max"], current);
  }`],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    ['name: "Channel models"', 'name: "Model configuration"'],
    ['  fireEvent.click(channel.getByRole("button", { name: "Configure gateway/tutor" }));\n', ""],
    ['channel.getByLabelText("Display alias (optional)")', 'channel.getAllByLabelText("Model alias")[2]'],
    ['expect(channel.getByText("Tutor")).toBeTruthy();', 'expect(channel.getAllByLabelText("Model alias")[2]).toHaveValue("Tutor");'],
  ],
};
