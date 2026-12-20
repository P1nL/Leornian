export const modelWorkspacePatches = {
  "components/settings/ModelsWorkspace.tsx": [
    ['import ProviderIcon from "@/components/common/ProviderIcon";',
      'import { AddModelSurface, ModelCard, ModelEditorSurface, ModelFields } from "./ModelWorkspaceViews";'],
    ["  EditableRegistryName,\n", ""],
    ["  workspaceCardClass,\n", ""],
    [/                <button\n                  key=\{row\.key\}[\s\S]*?                <\/button>/,
      `                <ModelCard key={row.key} selected={editing} onSelect={() => selectModel(row.key)}
                  label={label} providerName={providerName} provider={provider?.provider}
                  modelId={row.model?.model} defaultLabel={isDefault ? t(row.service === "search" ? "settings.serviceConfig.defaultSearch" : "Default model") : undefined}
                  badge={page === "voice" || page === "multimodal" || row.service === "task" ? t(SERVICE_TITLES[row.service]) : undefined} />`],
    [/    <section aria-label=\{title\} className=\{`min-w-0 p-5 \$\{subPanelClass\}`\}>[\s\S]*?      <\/div>\n      <div className="grid gap-4 sm:grid-cols-2">/,
      `    <AddModelSurface title={title} onCancel={onCancel} onCreate={onCreate} action={t("Continue")}
      disabled={!provider || !visible.some(source => source.id === provider) || (service !== "search" && !modelId.trim())}>
      <div className="grid gap-4 sm:grid-cols-2">`],
    [/      <div className="mt-5 flex flex-wrap items-center gap-2 border-t [^"]+ pt-4">[\s\S]*?    <\/section>\n  \);\n\}\n\ntype ModelRow/,
      "    </AddModelSurface>\n  );\n}\n\ntype ModelRow"],
    [/    <section\n      aria-label=\{t\("Model settings"\)\}[\s\S]*?      <div className="space-y-6 p-4 sm:p-6">/,
      `    <ModelEditorSurface title={t(SERVICE_TITLES[service])} name={name} modelId={model?.model}
      provider={provider?.provider} providerName={provider ? formatConfiguredProviderName(provider.provider, provider.name, uiLanguage) : t("Provider unavailable")}
      saved={Boolean(savedModel)} renameLabel={t(service === "search" ? "settings.serviceConfig.renameSearch" : "Rename model")}
      onRename={(value) => model ? update("name", value) : updateSearch("display_name", value)}>`],
    ['        <div className="grid gap-x-5 gap-y-4 lg:grid-cols-2">\n          <div className="space-y-2">\n            <label className="block space-y-1.5 text-[13px] font-medium">',
      `        <ModelFields>
          <div className="space-y-2">
            <label className="block space-y-1.5 text-[13px] font-medium">`],
    ['        </div>\n        {model && provider && !managed && service !== "search" && (',
      '        </ModelFields>\n        {model && provider && !managed && service !== "search" && ('],
    ["      </div>\n    </section>\n  );\n}\n\nfunction ModelParameters",
      "    </ModelEditorSurface>\n  );\n}\n\nfunction ModelParameters"],
    ["  registryPrimary,\n", ""],
  ],
  "components/settings/ModelTestPanel.tsx": [
    ["import { CheckCircle2, CircleAlert, FlaskConical, Loader2 }", "import { ModelTestSurface } from './ModelWorkspaceViews'\nimport { CheckCircle2, CircleAlert, Loader2 }"],
    ["import { formatContextWindowSource, subPanelClass }", "import { formatContextWindowSource }"],
    [/    <section aria-label=\{t\('Model connection test'\)\}[\s\S]*?      <\/div>\n      <p className="text-xs leading-relaxed/,
      `    <ModelTestSurface title={service === 'search' ? t('Test search') : t('Test this model')}
      modelId={model?.model || profile.name} disabled={!usable || testRunning !== null}
      running={Boolean(running)} action={current ? t('Test again') : t('Test model')}
      onTest={() => void runDetailedTest(service, { profileId: profile.id, modelId: model?.id })}>
      <p className="text-xs leading-relaxed`],
    ["    </section>\n  )", "    </ModelTestSurface>\n  )"],
  ],
};

export const courseReasoningPatches = {
  "lib/model-catalog-types.ts": [
    ["  reasoning_effort?: string;", "  reasoning_effort?: string;\n  course_reasoning_efforts?: Record<string, string>;"],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["import { AddModelSurface, ModelCard,", "import { ModelReasoningFields } from './ModelReasoningFields';\nimport { AddModelSurface, ModelCard,"],
    ["<ModelParameters service={service}", "<ModelParameters binding={speechProvider} service={service}"],
    ["function ModelParameters({\n  service,", "function ModelParameters({\n  binding,\n  service,"],
    ["  model: CatalogModel;\n  update: (field: keyof CatalogModel, value: unknown) => void;\n  managed: boolean;",
      "  model: CatalogModel;\n  binding: string;\n  update: (field: keyof CatalogModel, value: unknown) => void;\n  managed: boolean;"],
    [/            <div className="space-y-1\.5">\n              <p [^\n]+>\n                \{t\("Reasoning effort"\)\}[\s\S]*?              <\/select>\n            <\/div>/,
      '            <ModelReasoningFields binding={binding} model={model} course={service === "llm"} update={update} />'],
  ],
};
