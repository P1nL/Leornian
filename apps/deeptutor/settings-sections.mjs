export const settingsSectionPatches = {
  ...Object.fromEntries(["en", "zh"].map(language => {
    const copy = [
      ["Advanced settings", "高级设置"],
      ["Browse chat and course tools. Each has its own permissions.", "查看聊天和课程工具。各工具按自身权限使用。"],
      ["Dimensions", "向量维度"],
      ["Resolution", "分辨率"],
    ];
    const entries = copy.map(([key, translation]) =>
      `  ${JSON.stringify(key)}: ${JSON.stringify(language === "zh" ? translation : key)},`).join("\n");
    return [`locales/${language}/app.json`, [['  "Mastery Path":', `${entries}\n$&`]]];
  })),
  "features/settings/sections/WorkspaceSettingsSection.tsx": [
    ['import { InstallLocation } from "@/leornian/Programming";\n', ""],
    ["      <InstallLocation />\n", ""],
  ],
  "components/settings/Toggle.tsx": [
    ["  checked,\n  onChange,", "  checked,\n  label,\n  onChange,"],
    ["  checked: boolean;", "  checked: boolean;\n  label?: string;"],
    ['      role="switch"', '$&\n      aria-label={label}'],
  ],
  "tests/workspace-navigation.spec.tsx": [
    ["  expect(fixture.replace).toHaveBeenCalledWith('/learning/books?dt_workspace=first')",
      "  expect(window.location.pathname + window.location.search).toBe('/learning/books?dt_workspace=first')\n  expect(fixture.replace).not.toHaveBeenCalled()"],
  ],
  "tests/settings-unified-draft.spec.tsx": [
    ['  resources["document-parsing"] = parserResource("text_only");',
      '  resources["document-parsing"] = { ...parserResource("docling", true), engine: "text_only" };'],
    ['  fireEvent.click(await screen.findByRole("button", { name: /^markitdown\\s*Not installed/ }));',
      `  const active = await screen.findByLabelText("Workspace document parser");
  expect(active.querySelector('option[value="markitdown"]')).toBeDisabled();
  fireEvent.change(active, { target: { value: "docling" } });
  fireEvent.change(screen.getByLabelText("Inspect parser options"), { target: { value: "markitdown" } });`],
    ['  expect(settings.pendingExtensionPayload("document-parsing")).toHaveProperty("engine", "markitdown");\n  expect(screen.getByRole("button", { name: /^markitdown\\s*Active/ })).toBeInTheDocument();',
      `  expect(settings.pendingExtensionPayload("document-parsing")).toHaveProperty("engine", "docling");
  const current = screen.getByLabelText("Workspace document parser");
  expect(current).toHaveValue("docling");
  expect(current.querySelector('option[value="markitdown"]')).toBeEnabled();`],
  ],
  "features/settings/store/SettingsStore.tsx": [
    ['  return ["ui", "chat-starters",', '  return key.startsWith("workspace-fields:") || ["ui", "chat-starters",'],
    ['"chat-attachments", "capabilities", "tools"', '"chat-attachments", "document-parsing", "capabilities", "tools"'],
  ],
  "lib/settings-extensions.ts": [
    ['  if (key === "codex-reasoning") {', `  if (key.startsWith("workspace-fields:")) {
    const id = key.slice("workspace-fields:".length);
    if (!id) throw new Error("Missing workspace ID");
    const { saveWorkspace } = await import("@/lib/workspaces-api");
    const { name, instructions, resources } = payload as Parameters<typeof saveWorkspace>[0];
    await saveWorkspace({ name, instructions, resources }, id);
    return;
  }
$&`],
  ],
  "components/chat/home/StarterSuggestions.tsx": [
    ['import { usePageCustomization }', 'import { useStarterVisibility } from "@/leornian/starter-visibility";\n$&'],
    ["  personalAdvice = true,", "  personalAdvice: allowAdvice = true,"],
    ["  const { value: { chat } } = usePageCustomization();", `$&
  const { starters, recent } = useStarterVisibility();
  const personalAdvice = allowAdvice && starters && recent;`],
    ["  const guides = GUIDES.filter", "  if (!starters) return null;\n$&"],
  ],
  "features/settings/sections/DataMigrationSettingsSection.tsx": [
    ["const labels: Record<string, [string, string]>", "export const labels: Record<string, [string, string]>"],
    ["export default function DataMigrationSettingsSection()", `export function discoverWorkspaceData(source: string) {
  return request<Discovery>(\`/discover?source_workspace_id=\${encodeURIComponent(source)}\`)
}

$&`],
    ["    request<Discovery>(`/discover?source_workspace_id=${encodeURIComponent(source)}`)", "    discoverWorkspaceData(source)"],
    ["await request<Discovery>(`/discover?source_workspace_id=${encodeURIComponent(source)}`)", "await discoverWorkspaceData(source)"],
  ],
  "features/settings/sections/StartersSettingsSection.tsx": [
    [/import Link from "next\/link";[\s\S]*?import \{ useTranslation \}/,
      'import { ConversationOptions } from "@/leornian/SettingsConversation";\nimport { useTranslation }'],
    [/import \{\s+SettingRow,[\s\S]*?import \{ Toggle \} from "@\/components\/settings\/Toggle";/, ""],
    ["const { t, i18n } = useTranslation();", "const { t } = useTranslation();"],
    ["      setPayload(next);\n      setDraft(value =>", `      setPayload(next);
      window.dispatchEvent(new CustomEvent("leornian:input-hints", { detail: next.settings.ask_hint_enabled }));
      setDraft(value =>`],
    [/  const bounds = payload\?\.bounds\.trace_count;[\s\S]*$/, `  return <ConversationOptions draft={draft} setDraft={setDraft} loading={loading}
    error={error} bounds={payload?.bounds.trace_count} />;
}
`],
  ],
  "features/settings/sections/DocumentParsingSettingsSection.tsx": [
    ["  SettingsPageHeader,", "  selectClass,"],
    [/\/\/ Engine names and descriptions[\s\S]*?export default function DocumentParsingSettingsPage\(\) \{\n  const \{ t \} = useTranslation\(\);/,
      `export default function DocumentParsingSettingsPage() {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [preview, setPreview] = useState("");`],
    [/      <SettingsPageHeader[\s\S]*?\/>\n\n      \{loading/, "      {loading"],
    [/          <ImageDescriptionModelSetting[\s\S]*?<\/section>\n\n          \{data.engine === "text_only"/,
      `          <SettingRow title={zh ? "工作区文档解析器" : "Workspace document parser"}
            description={zh ? "用于工作区文档和知识库导入。" : "Used for workspace documents and knowledge base imports."}
            control={<select className={selectClass} aria-label={zh ? "工作区文档解析器" : "Workspace document parser"}
              value={data.engine} disabled={busy} onChange={event => {
                setPreview("");
                void putDocumentParsing({ engine: event.currentTarget.value });
              }}>
              {!availableEngines.some(engine => engine.id === data.engine) && <option disabled value={data.engine}>{data.engine} · {zh ? "不可用" : "Unavailable"}</option>}
              {availableEngines.map(engine => <option key={engine.id} value={engine.id}
                disabled={!engine.available && !readiness[engine.id]?.ready}>
                {engine.id === "text_only" ? t("Text-only") : engine.name}
                {!engine.available && !readiness[engine.id]?.ready ? " · " + t("Not installed") : ""}
              </option>)}
            </select>} />
          <details className="dt-preferences-advanced">
            <summary>{zh ? "工作区解析器与安装选项" : "Workspace parser options and installation"}</summary>
            <ImageDescriptionModelSetting
              value={data.image_description_model ?? null}
              disabled={busy}
              onChange={selection => putDocumentParsing({ image_description_model: selection })}
            />
            <SettingRow title={zh ? "查看解析器选项" : "Inspect parser options"}
              control={<select className={selectClass} aria-label={zh ? "查看解析器选项" : "Inspect parser options"}
                value={preview || data.engine} onChange={event => setPreview(event.currentTarget.value)}>
                {availableEngines.map(engine => <option key={engine.id} value={engine.id}>
                  {engine.id === "text_only" ? t("Text-only") : engine.name}
                </option>)}
              </select>} />
          {(preview || data.engine) === "text_only"`],
    [/\{data\.engine === "(mineru|docling|markitdown|pymupdf4llm|liteparse|tika)"/g, '{(preview || data.engine) === "$1"', 6],
    ["        </>\n      )}\n    </div>\n  );\n}\n\nfunction TextOnlyPanel", "          </details>\n$&"],
    ["const { applying: busy, draftRevision } = useSettings();",
      "const { applying, autoSaving, draftRevision } = useSettings();\n  const busy = applying && !autoSaving;"],
  ],
};
