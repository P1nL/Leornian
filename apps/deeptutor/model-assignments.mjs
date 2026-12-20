export const modelAssignmentPatches = {
  "features/settings/sections/models/TaskModelsSettingsSection.tsx": [
    [/import \{ useTranslation \}[\s\S]*<TaskModelsWorkspace \/>\s*<CourseTaskModels \/>[\s\S]*$/, 'export { default } from "@/leornian/ModelServices";\n'],
  ],
  "lib/model-catalog-types.ts": [
    ["export type CatalogService = {", `$&
  leornian_model_groups?: Partial<Record<"learning" | "teaching" | "review" | "reading", {
    choice: CatalogTaskOverride;
    members: string[];
  }>>;`],
  ],
  "components/settings/ModelsWorkspace.tsx": [
    ["[task, ...Object.values(task.overrides ?? {})].some", `[task, ...Object.values(task.overrides ?? {}),
    ...Object.values(draft.services.llm.leornian_model_groups ?? {}).map(group => group.choice)].some`],
    ["请先在任务模型中调整课程用途分配。", "请先在「模型与服务」中调整学习模型分配。"],
    ["Reassign the course model in Task models first.", "Reassign the learning model in Models & services first."],
  ],
  "features/settings/sections/DataMigrationSettingsSection.tsx": [
    ["reading: ['Immersive Reading', '沉浸式阅读']", "reading: ['Reading', '阅读']"],
  ],
  "tests/task-models-workflow.spec.tsx": [
    ['  return render(<TaskModelsWorkspace />);', `  const view = render(<TaskModelsWorkspace />);
  if (mocks.settings.catalogEditable) {
    expect(screen.getAllByRole("combobox")).toHaveLength(4);
    fireEvent.click(screen.getByText("Advanced assignments"));
    fireEvent.click(screen.getByText("Individual tasks"));
  }
  return view;`],
    [/"Background task model"/g, '"Auxiliary tasks"', 3],
    ['name: "Immersive reading"', 'name: "Reading"'],
    ["parks a pointer at a deleted model on the default instead of showing a blank select",
      "keeps a deleted model visibly unavailable until the user chooses a replacement"],
    ['expect(select).toHaveValue("global");', 'expect(select).toHaveValue("task:cheap:deleted");'],
  ],
  "locales/zh/app.json": [
    [/沉浸式阅读/g, "阅读", 8],
    ['"Task models": "后台任务模型"', '"Task models": "模型分配"'],
    ['"Background task models": "后台任务模型"', '"Background task models": "模型分配"'],
    ['"Background task model": "后台任务模型"', '"Background task model": "辅助任务"'],
    ["Leornian 自己发起的调用使用的模型。", "为学习、阅读和辅助任务分配模型。"],
  ],
  "locales/en/app.json": [
    [/(: "[^"\n]*)Immersive [Rr]eading/g, "$1Reading", 8],
    ['"Task models": "Task models"', '"Task models": "Model assignments"'],
    ['"Background task models": "Background task models"', '"Background task models": "Model assignments"'],
    ['"Background task model": "Background task model"', '"Background task model": "Auxiliary tasks"'],
    ["The model behind the calls Leornian makes on its own.", "Choose models for learning, reading and auxiliary tasks."],
  ],
};

export const assignmentPickerPatches = {
  "tests/task-models-workflow.spec.tsx": [
    ["let live: Catalog;", `let live: Catalog;
function chooseAssignment(title: string, value: string) {
  fireEvent.click(screen.getByRole("combobox", { name: title }));
  const option = screen.getAllByRole("option").find(row => row.getAttribute("value") === value);
  expect(option).toBeDefined();
  fireEvent.click(option!);
}`],
    [/fireEvent\.change\(screen\.getByLabelText\(("[^"]+")\), \{\s*target: \{ value: ("[^"]+") \},\s*\}\);/g,
      "chooseAssignment($1, $2);", 4],
    ['expect(select).toHaveValue("task:cheap:deleted");', '$&\n  fireEvent.click(select);'],
  ],
};
