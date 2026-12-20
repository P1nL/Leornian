// Upgrade the previous split editor before mounting the shared add/edit form.
export const unifiedProviderPatches = {
  "components/settings/ProvidersWorkspace.tsx": [
    [/import Tooltip from[\s\S]*?export function ProvidersWorkspace\(\)/, `import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { REGISTRY_SERVICES, PROVIDER_SERVICES } from "@/lib/provider-registry";

export function ProvidersWorkspace()`],
    [/  return <ProviderManager options=\{options\} signIn=[\s\S]*$/, `  return <ProviderManager options={options} />;
}\n`],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    [/  fireEvent.click\(screen.getByRole\("button", \{ name: "Add" \}\)\);\n  expect\(mocks.settings.draft.connections\?\.at\(-1\)\).*\n(  const protocol = [\s\S]*?"Anthropic Messages" \}\)\).toBeTruthy\(\);)/,
      `$1
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(mocks.settings.draft.connections?.at(-1)).toMatchObject({ provider: "minimax", api_format: "auto", base_url: "" });`],
    [/it\("switches MiniMax default endpoints[\s\S]*?\n\}\);|it\("waits for explicit provider testing[\s\S]*?\n\}\);/g,
      block => block.replaceAll('name: "Test provider"', 'name: "Get model list"'), 2],
    ['  fireEvent.click(screen.getByRole("button", { name: "Rename provider" }));\n  fireEvent.change(screen.getByLabelText("Rename provider"),',
      '  fireEvent.change(screen.getByLabelText("settings.providerServices.name"),'],
    ['      screen.getByRole("region", { name: "Provider settings" }),', '      screen.getByRole("button", { name: /My gateway/ }),'],
    ['  fireEvent.change(screen.getByLabelText("Endpoint type"), { target: { value: "full" } });',
      '  fireEvent.click(screen.getByLabelText("Use the full endpoint URL"));'],
  ],
  "tests/e2e/settings-navigation.audit.ts": [
    ['  await page.getByRole("button", { name: "Add", exact: true }).click();',
      `  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByRole("article").filter({ hasText: "OpenAI" }).last().getByRole("button", { name: "Edit provider" }).click();`],
    ['.fill("new-key");\n  await page.getByRole("button", { name: "Test provider", exact: true }).click();',
      '.fill("new-key");\n  await page.getByRole("button", { name: "Get model list", exact: true }).click();'],
  ],
};

export const providerManagerPatches = {
  "features/settings/sections/models/ConnectionsSettingsSection.tsx": [
    [/import \{ useTranslation \}[\s\S]*?import \{ ProvidersWorkspace \}/, "import { ProvidersWorkspace }"],
    [/import \{ SettingsPageHeader \}[\s\S]*$/, `\nexport default function ConnectionsSettingsPage() {
  return <ProvidersWorkspace />;
}\n`],
  ],
  "components/settings/AddProviderPanel.tsx": [
    [/import \{ useId, useState \}[\s\S]*?const PROTOCOLS =/, `import { useTranslation } from 'react-i18next'
import type { ApiFormat } from '@/lib/model-catalog-types'
import { selectClass } from './shared'
export { AddProviderPanel } from './ProviderPresets'
const PROTOCOLS =`],
    [/export function AddProviderPanel\(\{[\s\S]*$/, ""],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    [/import \{ useSettingsSectionAddress \}[\s\S]*?import Tooltip/, `import { ProviderManager } from "./ProviderManager";
import Tooltip`],
    ['import { useEffect, useRef, useState } from "react";\n', ""],
    ["ArrowRight, Cable, Plus, Trash2", "ArrowRight, Trash2"],
    ["formatConfiguredProviderName, formatProviderLabel", "formatProviderLabel"],
    [/import ProviderIcon [\s\S]*?import \{\n  useSettings,[\s\S]*?\} from "@\/features\/settings\/store\/SettingsStore";/,
      `import { useSettings } from "@/features/settings/store/SettingsStore";`],
    ["  registryButton,\n", ""],
    ["  registryPrimary,\n", ""],
    ["ChannelDefault, ChannelModels, ChannelRouting", "ChannelModels, ChannelRouting"],
    ["AddProviderPanel, ProviderProtocol, type CustomProviderInput", "ProviderProtocol"],
    [/import \{\n  WorkspaceDetailEmpty,[\s\S]*?  const options = \[/, `
export function ProvidersWorkspace() {
  const { t } = useTranslation();
  const { providers, connectionTargets, catalogEditable } = useSettings();
  if (!catalogEditable) return <p>{t("Only administrators can manage providers.")}</p>;
  const options = [`],
    [/  \/\/ Protocol-specific aliases[\s\S]*?  const optionLabel =/, `  return <ProviderManager options={options} signIn={<CodexOAuthCard />}
    editor={(id, close) => <ProviderEditor key={id} id={id} close={close}
      options={options} />} />;
}

function ProviderEditor({ id, close, options }: {
  id: string; close: () => void; options: import("./ProviderPresets").Preset[];
}) {
  const { t, i18n } = useTranslation();
  const uiLanguage = i18n?.resolvedLanguage ?? i18n?.language ?? "en";
  const { draft, catalog, mutateCatalog, applying, providers, connectionTargets } = useSettings();
  const stageRegistry = (edit: RegistryEdit) => mutateCatalog(next => stageRegistryAction(next, edit));
  const sources = providerRegistry(draft);
  const selected = id;
  const optionLabel =`],
    [/  const create = \(custom\?: CustomProviderInput\) => \{[\s\S]*?  const savedIds =/, "  const savedIds ="],
    [/  const filtered = sources\.filter[\s\S]*?  const hints =/, "  const hints ="],
    [/  if \(adding\)[\s\S]*?\) : source && connection \? \(\s*<section/, `  if (!source || !connection) return null;
  return (
              <section`],
    ["                          setSelected(null);\n                          syncQuery({ provider: null });", "                          close();"],
    [/<\/section>\s*\) : \(\s*<WorkspaceDetailEmpty[\s\S]*$/, `</section>
  );
}\n`],
  ],
  "tests/provider-registry-workflow.spec.tsx": [
    [/getByRole\("radio", \{ name: "(MiniMax|Custom)" \}\)/g, 'getByRole("button", { name: "$1" })', 2],
    ['  expect(screen.getAllByRole("radio")).toHaveLength(1);\n  fireEvent.click(screen.getByRole("button", { name: "MiniMax" }));\n  fireEvent.click(screen.getByRole("button", { name: "Continue" }));',
      `  expect(within(screen.getByRole("group", { name: "Provider type" })).getAllByRole("button")).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "MiniMax" }));
  fireEvent.click(screen.getByRole("button", { name: "Add" }));`],
    ['    fireEvent.change(screen.getByLabelText("Provider URL"), { target: { value: "http://gateway.test/v1" } });\n    fireEvent.click(screen.getByRole("button", { name: "Continue" }));',
      `    fireEvent.change(screen.getByLabelText("Provider URL"), { target: { value: "https://gateway.test/v1" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));`],
    ['name: "My gateway", base_url: "http://gateway.test/v1"', 'name: "My gateway", base_url: "https://gateway.test/v1"'],
    [/  fireEvent\.click\(screen\.getByRole\("button", \{ name: "settings\.providerServices\.filter\.multi"[\s\S]*?(?=\n\}\);)/,
      `  const services = screen.getByRole("combobox", { name: "Service type" });
  fireEvent.change(services, { target: { value: "multi" } });
  expect(screen.getByRole("button", { name: "Aggregate" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Search only" })).toBeNull();
  fireEvent.change(services, { target: { value: "" } });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "Search only" } });
  expect(within(screen.getByRole("group", { name: "Provider type" })).getAllByRole("button")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Search only" })).toBeTruthy();`],
    [/queryByRole\("radio", \{ name: "(MiniMax|Custom) \(Anthropic(?: API)?\)" \}\)/g,
      value => value.replace('"radio"', '"button"'), 2],
  ],
  "tests/provider-branding-locale.spec.tsx": [
    [/getByRole\('radio'/g, "getByRole('button'", 4],
    [' vendor="" onVendor={vi.fn()} onCreate={vi.fn()} onCancel={vi.fn()}', ' onVendor={vi.fn()}'],
  ],
  "tests/e2e/settings-navigation.audit.ts": [
    [/  const providerType = page\.getByRole\("radiogroup"[\s\S]*?  await expect\(page.getByLabel\("Provider URL"/,
      `  const providerType = page.getByRole("group", { name: "Provider type", exact: true })
    .getByRole("button", { name: "OpenAI", exact: true });
  await providerType.focus();
  await page.keyboard.press("Space");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByLabel("Provider URL"`],
  ],
};
