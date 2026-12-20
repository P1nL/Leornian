import type { Catalog, CatalogService, CatalogTaskOverride, TaskKindInfo } from "@/lib/model-catalog-types";
import { stageRegistryAction } from "@/lib/provider-registry";

type Selection = NonNullable<CatalogService["selection"]>;
type CourseGroup = "learning" | "teaching" | "review";
type Groups = NonNullable<CatalogService["leornian_model_groups"]>;
type Choice = CatalogTaskOverride;

export const courseRoles = [
  ["planner.v1", "路线规划", "Route planning", "learning"],
  ["tutor.v1", "节点教学", "Node teaching", "teaching"],
  ["lesson.v1", "课时编写", "Lesson writing", "teaching"],
  ["artifact.v1", "教学工件", "Teaching artifacts", "teaching"],
  ["item_author.v1", "练习与命题", "Practice and questions", "learning"],
  ["evaluation.v1", "学习评价", "Learning evaluation", "learning"],
  ["delivery_review.v1", "交付审核", "Delivery review", "review"],
  ["material_check.v1", "教材检查", "Material checks", "review"],
  ["material_review.v1", "教材审核", "Material review", "review"],
  ["item_blind.v1", "独立盲解", "Blind solving", "review"],
  ["item_review.v1", "审题（六项）", "Question review (six checks)", "review"],
  ["gate_relation.v1", "考核题独立性", "Assessment independence", "review"],
  ["transfer_relation.v1", "迁移题独立性", "Transfer independence", "review"],
] as const;
export type CourseRole = typeof courseRoles[number];

export function choiceKey(choice?: Choice | CatalogService): string {
  if (choice?.mode === "reference") return languageKey(choice.selection);
  if (choice?.mode === "profiles" && choice.active_profile_id && choice.active_model_id) {
    return `task:${choice.active_profile_id}:${choice.active_model_id}`;
  }
  return "inherit";
}

export function languageKey(pin?: Selection) {
  return pin ? `llm:${pin.profile_id}:${pin.model_id}` : "inherit";
}

export function auxiliaryChoice(task: CatalogService): Choice {
  if (task.mode === "reference" && task.selection) return { mode: "reference", selection: task.selection };
  if ((task.mode === "profiles" || (!task.mode && task.profiles.length)) && task.active_profile_id && task.active_model_id) {
    return { mode: "profiles", active_profile_id: task.active_profile_id, active_model_id: task.active_model_id };
  }
  return { mode: "inherit" };
}

function parentGroup(groups: Groups, role: CourseRole) {
  return groups[role[3]] ?? groups.learning;
}

// Only values written by a group follow it. A legacy or independently edited pin stays explicit.
export function courseOverride(llm: CatalogService, role: CourseRole) {
  const pin = llm.course_models?.[role[0]];
  const parent = parentGroup(llm.leornian_model_groups ?? {}, role);
  if (parent?.members.includes(role[0]) && choiceKey(parent.choice) === languageKey(pin)) return;
  return pin;
}

export function setCourseChoice(catalog: Catalog, target: CourseGroup | CourseRole[0], selection?: Selection) {
  const llm = catalog.services.llm;
  const groups = llm.leornian_model_groups ?? {};
  const pins = { ...llm.course_models };
  const explicit = new Set(courseRoles.filter(role => courseOverride(llm, role)).map(role => role[0]));
  if (target === "learning" || target === "teaching" || target === "review") {
    if (selection) groups[target] = { choice: { mode: "reference", selection }, members: [] };
    else delete groups[target];
  } else if (selection) {
    pins[target] = selection;
    explicit.add(target);
  } else {
    explicit.delete(target);
  }
  for (const group of [groups.learning, groups.teaching, groups.review]) {
    if (group) group.members = [];
  }
  for (const role of courseRoles) {
    const id = role[0];
    if (explicit.has(id)) continue;
    const parent = parentGroup(groups, role);
    if (parent?.choice.selection) {
      pins[id] = parent.choice.selection;
      parent.members.push(id);
    } else delete pins[id];
  }
  if (Object.keys(pins).length) llm.course_models = pins;
  else delete llm.course_models;
  if (Object.keys(groups).length) llm.leornian_model_groups = groups;
  else delete llm.leornian_model_groups;
}

export function isReadingTask(kind: TaskKindInfo) {
  return kind.group === "reading" && kind.id !== "reading_ask_hint";
}

export function taskOverride(catalog: Catalog, id: string) {
  const override = catalog.services.task.overrides?.[id];
  const reading = catalog.services.llm.leornian_model_groups?.reading;
  if (reading?.members.includes(id) && choiceKey(reading.choice) === choiceKey(override)) return;
  return override;
}

export function setTaskChoice(catalog: Catalog, kinds: TaskKindInfo[], target: string, choice?: Choice) {
  const { llm, task } = catalog.services;
  const groups = llm.leornian_model_groups ?? {};
  const readingIds = kinds.filter(isReadingTask).map(kind => kind.id);
  const ownReading = new Set(readingIds.filter(id => taskOverride(catalog, id)));
  // Older catalogs used the same global task model for reading and short auxiliary tasks.
  let reading = groups.reading?.choice ?? auxiliaryChoice(task);
  if (target === "reading") {
    reading = choice ?? { mode: "inherit" };
  } else if (target === "auxiliary") {
    stageRegistryAction(catalog, { kind: "task_choice", task: choice ?? { mode: "inherit" } });
    if (task.mode !== "reference") delete task.selection;
  } else {
    stageRegistryAction(catalog, {
      kind: "task_choice", task: { task_kind: target, ...(choice ?? { mode: "global" }) },
    });
    if (!readingIds.includes(target)) return;
    if (choice) ownReading.add(target);
    else ownReading.delete(target);
  }
  const members = readingIds.filter(id => !ownReading.has(id));
  const independent = reading.mode !== "inherit" || auxiliaryChoice(task).mode !== "inherit";
  for (const id of members) {
    stageRegistryAction(catalog, {
      kind: "task_choice", task: { task_kind: id, ...(independent ? reading : { mode: "global" }) },
    });
  }
  if (independent) groups.reading = { choice: reading, members };
  else delete groups.reading;
  if (Object.keys(groups).length) llm.leornian_model_groups = groups;
  else delete llm.leornian_model_groups;
}

export function resetAssignments(catalog: Catalog, kinds: TaskKindInfo[]) {
  const { llm, task } = catalog.services;
  delete llm.leornian_model_groups;
  for (const [id] of courseRoles) delete llm.course_models?.[id];
  if (!Object.keys(llm.course_models ?? {}).length) delete llm.course_models;
  for (const kind of kinds) delete task.overrides?.[kind.id];
  if (!Object.keys(task.overrides ?? {}).length) delete task.overrides;
  task.mode = "inherit";
  delete task.selection;
}
