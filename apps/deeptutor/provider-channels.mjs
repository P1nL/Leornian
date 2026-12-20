export const channelSetupPatches = {
  "tests/provider-registry-workflow.spec.tsx": [
    ["provider settings contain connections only and direct links to each model page",
      "provider settings add a channel model by alias and retain links to each model page"],
    ['  expect(screen.queryByRole("button", { name: "Add model" })).toBeNull();', `  const channel = within(editor).getByRole("region", { name: "Channel models" });
  const add = within(channel).getByRole("button", { name: "Add model" });
  expect(add).toBeDisabled();
  fireEvent.change(within(channel).getByLabelText("Upstream model ID"), { target: { value: "gateway/tutor" } });
  fireEvent.change(within(channel).getByLabelText("Display alias (optional)"), { target: { value: "Tutor" } });
  fireEvent.click(add);
  expect(within(channel).getByText("Tutor (gateway/tutor)")).toBeTruthy();
  expect(add).toBeDisabled();`],
  ],
  "components/settings/AddProviderPanel.tsx": [
    ["              onVendor('')", `              onVendor(item === 'custom' ? 'custom' : '')
              if (item === 'custom') setQuery('')`],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ["import { ChannelDefault, ChannelRouting }", "import { ChannelDefault, ChannelModels, ChannelRouting }"],
    ["<ChannelRouting connection={connection} change={change} />", `<>
                          <ChannelRouting connection={connection} change={change} />
                          <ChannelModels key={source.id} source={source} />
                        </>`],
  ],
};

export const providerChannelPatches = {
  "tests/provider-registry-workflow.spec.tsx": [
    ['vi.mock("@/lib/api", () => ({', `vi.mock("@/leornian/useCourseRead", () => ({
  useCourseRead: () => ({ data: [], reload: vi.fn() }),
}));
$&`],
    ['it("clears a legacy protocol when the user switches back to Auto", () => {', `it("routes probes through the selected endpoint and clears obsolete custom authentication", () => {
  window.history.replaceState(null, "", "/settings/connections?provider=llm%3Alegacy");
  render(<Harness page="providers" />);
  fireEvent.change(screen.getByLabelText("Endpoint type"), { target: { value: "full" } });
  fireEvent.change(screen.getByLabelText("Authentication"), { target: { value: "custom" } });
  fireEvent.change(screen.getByLabelText("Authentication header name"), { target: { value: "X-Gateway-Key" } });
  const input = () => providerProbeInput(providerRegistry(mocks.settings.draft)[0]);
  expect(input()).toMatchObject({ endpoint_mode: "full", auth_mode: "custom", auth_header: "X-Gateway-Key" });
  fireEvent.change(screen.getByLabelText("Authentication"), { target: { value: "bearer" } });
  expect(input().auth_header).toBeUndefined();
});

$&`],
  ],
  "lib/model-catalog-types.ts": [
    [/  leornian_course_connections\?: string\[\];/g, `$&
  endpoint_mode?: "base" | "full";
  auth_mode?: "auto" | "bearer" | "x-api-key" | "api-key" | "custom";
  auth_header?: string;`, 2],
    ["export type CatalogService = {", `$&
  course_models?: Record<string, { profile_id: string; model_id: string }>;`],
  ],
  "lib/model-settings.ts": [
    ['          "api_format",', `$&
          "endpoint_mode",
          "auth_mode",
          "auth_header",`],
  ],
  "lib/provider-registry.ts": [
    ['    api_format: s.api_format || "auto",', `$&
    endpoint_mode: s.endpoint_mode,
    auth_mode: s.auth_mode,
    auth_header: s.auth_header,`],
    ['  if (field === "api_format") delete source.wire_api;', `$&
  if (field === "auth_mode" && value !== "custom") delete source.auth_header;`],
  ],
  "components/settings/AddProviderPanel.tsx": [
    ["  'custom',\n] as const", "] as const"],
    ["  'all',", "  'all',\n  'custom',"],
    ["            {t(`settings.providerServices.filter.${item}`)}",
      `            {item === 'custom' ? (uiLanguage.startsWith('zh') ? '自定义中转站' : 'Custom gateway') : t(\`settings.providerServices.filter.\${item}\`)}`],
    ["                  {t('settings.providerServices.customHint')}",
      `                  {uiLanguage.startsWith('zh') ? '中转站或私有部署，支持基础地址和完整接口地址。' : 'Gateway or private deployment with a base or full endpoint URL.'}`],
    ["            {t('settings.providerServices.customDescription')}",
      `            {uiLanguage.startsWith('zh') ? '继续后选择协议和认证方式。请确认该渠道可以接收你的密钥和请求内容。' : 'Choose the protocol and authentication next. This gateway receives your API key and request content.'}`],
  ],
  "components/settings/ProvidersWorkspace.tsx": [
    ["import { ProviderServices }", `import { ChannelDefault, ChannelRouting } from "./ChannelSettings";
$&`],
    ["      <WorkspaceSplit", "      <ChannelDefault />\n$&"],
    ["                      <ProviderServices key={source.id}", `                      {providerServiceSupport(source, "llm", connectionTargets, providers).enabled &&
                        <ChannelRouting connection={connection} change={change} />}
$&`],
    ['                              onChange={(v) => change("extra_headers", v)}\n                            />', `$&
                            <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
                              {uiLanguage.startsWith("zh")
                                ? "仅填写非敏感附加头。认证头使用上方的 API 密钥设置，避免重复认证头、Host、Content-Type 和 Content-Length。"
                                : "Use non-sensitive headers only. Set credentials above. Exclude authentication headers, Host, Content-Type and Content-Length."}
                            </p>`],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["import { ModelTestPanel }", `import { TeachingCompatibility } from "./TeachingCompatibility";
$&`],
    ["  const assignedToTask = Boolean(model &&", `  const assignedToCourse = service === "llm" && Object.values(draft.services.llm.course_models ?? {})
    .some(pin => pin.profile_id === profile.id && pin.model_id === model?.id);
$&`],
    ["<Tooltip label={assignedToTask ?", `<Tooltip label={assignedToCourse
            ? (uiLanguage.startsWith("zh") ? "请先在任务模型中调整课程用途分配。" : "Reassign the course model in Task models first.")
            : assignedToTask ?`],
    ["disabled={applying || managed || assignedToTask}", "disabled={applying || managed || assignedToTask || assignedToCourse}"],
    ['        {(service === "search" || service === "imagegen" || service === "videogen") && <p', `        {service === "llm" && model && <TeachingCompatibility key={JSON.stringify([profile.id, model.id])}
          profileId={profile.id} modelId={model.id} model={model.model} saved={Boolean(savedModel)} />}
$&`],
    [`                {t(
                  "The display name is used in chat. Double-click the name above or use the edit button to rename it.",
                )}`, `                {service === "llm" || service === "task"
                  ? (uiLanguage.startsWith("zh") ? "请求使用上游模型 ID。点击上方名称旁的编辑按钮可设置显示别名。"
                    : "Requests use this upstream model ID. Edit the name above to give the model a display alias.")
                  : t("The display name is used in chat. Double-click the name above or use the edit button to rename it.")}`],
  ],
};
