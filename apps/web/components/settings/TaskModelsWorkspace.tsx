"use client";

import { translate } from "@/i18n/label";
import { useId, useRef, useState, type ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { scrollToSettingsElement } from "@/features/settings/navigation/settings-scroll";
import type { CatalogTaskOverride, TaskKindInfo } from "@/lib/model-catalog-types";
import { flattenModels, modelProvider, providerAdapter, providerRegistry, stageRegistryAction } from "@/lib/provider-registry";
import { useSettingsSectionAddress } from "@/leornian/settings-location";
import { Expand } from "@/leornian/Expand";
import { availableFor } from "@/leornian/service-options";
import { addLanguageModel, listedLanguageModels, newLanguageSelection } from "./ChannelSettings";
import {
  auxiliaryChoice, choiceKey, courseOverride, courseRoles, isReadingTask, languageKey, resetAssignments,
  setCourseChoice, setTaskChoice, taskOverride, type CourseRole,
} from "./model-assignments";
import { AssignmentPicker, assignmentRow, type AssignmentOption } from "./AssignmentPicker";

const TASK_TEXT: Record<string, { label: string; detail: string }> = {
  session_title: {
    label: "Conversation titles",
    detail: "Names a conversation from its opening exchange.",
  },
  chat_starters: {
    label: "Starter suggestions",
    detail: "Writes the openings offered under an empty composer.",
  },
  chat_ask_hint: {
    label: "Composer hint",
    detail: "Predicts the line you are likely to type next.",
  },
  mastery_goal_name: {
    label: "Mastery goal names",
    detail: "Turns what you asked to learn into a short name.",
  },
  mastery_ask_hint: {
    label: "Study composer hint",
    detail: "Offers a question to ask about the current waypoint.",
  },
  reading_ask_hint: {
    label: "Reading composer hint",
    detail: "Offers a question grounded in the page you are on.",
  },
  reading_vocabulary: {
    label: "Vocabulary help",
    detail: "Explains a word or phrase you selected while reading.",
  },
  reading_translation: {
    label: "Translation",
    detail: "Translates a passage you selected while reading.",
  },
  reading_guidance: {
    label: "Study guidance",
    detail: "Suggests how to work through the section you are reading.",
  },
  reading_quiz: {
    label: "Reading questions",
    detail: "Writes practice questions from what you are reading.",
  },
};

const GROUP_TEXT: Record<string, string> = {
  chat: "Conversation",
  mastery: "Learning",
  reading: "Reading",
};

type Choice = CatalogTaskOverride;
type Field = {
  title: string;
  hint?: string;
  detail?: string;
  value: string;
  follow?: string;
  task?: boolean;
  group?: "learning" | "reading" | "auxiliary";
  exceptions?: string[];
  change: (choice?: Choice) => void;
};

export function AssignmentDisclosure({ title, open, toggle, children }: {
  title: string; open: boolean; toggle: () => void; children: () => ReactNode;
}) {
  const id = useId();
  return <div className="border-t border-border/60 py-1">
    <button type="button" aria-controls={id} aria-expanded={open} onClick={toggle}
      className="flex w-full items-center gap-2 rounded-lg px-3 py-3 text-start text-sm font-medium transition-colors hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
      <ChevronRight size={15} aria-hidden className={`dt-nav-disclosure-caret${open ? " rotate-90" : ""}`} />{title}
    </button>
    <Expand id={id} open={open} className="pt-1">{children}</Expand>
  </div>;
}

export function TaskModelsWorkspace() {
  const { t, i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const { draft, taskKinds, catalogEditable, mutateCatalog, applying, saving, connectionTargets, providers: adapters } = useSettings();
  const address = useSettingsSectionAddress();
  const [expanded, setExpanded] = useState(new URLSearchParams(address?.search).get("advanced") === "1");
  const [more, setMore] = useState(false);
  const advanced = useRef<HTMLDivElement>(null);
  if (!catalogEditable) return <p className="text-sm text-muted-foreground">{t("Only administrators can manage models.")}</p>;

  const { llm, task } = draft.services;
  const channels = providerRegistry(draft);
  const groups = llm.leornian_model_groups ?? {};
  const choices = flattenModels(draft, ["llm", "task"]).flatMap(({ key, profile, model, service }) => {
    if (!model?.model.trim()) return [];
    const channel = modelProvider(draft, service, profile, model);
    if (!channel || !availableFor(channel, "llm", model.model)) return [];
    const choice: Choice = service === "llm"
      ? { mode: "reference", selection: { profile_id: profile.id, model_id: model.id } }
      : { mode: "profiles", active_profile_id: profile.id, active_model_id: model.id };
    return [{ key, choice, service, source: channel, name: model.name || model.model, id: model.model }];
  });
  const byKey = new Map(choices.map(row => [row.key, row]));
  const unavailable = t("Selected model is unavailable — choose another");
  const defaultKey = llm.active_profile_id && llm.active_model_id
    ? `llm:${llm.active_profile_id}:${llm.active_model_id}` : "";
  const discovered = channels.filter(channel => channel.source.models_enabled !== false).flatMap(channel => {
    const known = new Set(choices.filter(row => row.service === "llm" && row.source.id === channel.id).map(row => row.id));
    return listedLanguageModels(channel).filter(model => !known.has(model)).map(model => ({
      key: `listed:${JSON.stringify([channel.id, model])}`, channel, model,
    }));
  });
  const learning = choiceKey(groups.learning?.choice);
  const auxiliary = choiceKey(auxiliaryChoice(task));
  const reading = groups.reading ? choiceKey(groups.reading.choice) : auxiliary;
  const actual = (key: string) => key === "inherit" ? defaultKey : key;
  function follow(label: string, key: string) {
    const selection = actual(key);
    const name = byKey.get(selection)?.name ?? (selection ? unavailable : t("No models configured yet."));
    return `${label} · ${name}`;
  }
  const followDefault = follow(zh ? "跟随默认模型" : translate("Use default"), "inherit");
  const followLearning = follow(zh ? "跟随学习模型" : translate("Use learning model"), learning);
  const readingKinds = taskKinds.filter(isReadingTask);
  const auxiliaryKinds = taskKinds.filter(kind => !isReadingTask(kind));
  const overrides = (kinds: TaskKindInfo[]) => kinds.flatMap(kind => {
    const pin = taskOverride(draft, kind.id);
    return pin ? [choiceKey(pin)] : [];
  });
  const coursePins = courseRoles.flatMap(role => {
    const pin = courseOverride(llm, role);
    return pin ? [languageKey(pin)] : [];
  });
  const learningOverrides = [...coursePins, ...[groups.teaching, groups.review].flatMap(group => group ? [choiceKey(group.choice)] : [])];
  const readingOverrides = overrides(readingKinds), auxiliaryOverrides = overrides(auxiliaryKinds);
  const hasCustom = [learning, auxiliary, reading].some(key => key !== "inherit") ||
    learningOverrides.length + readingOverrides.length + auxiliaryOverrides.length > 0;
  const listed = discovered.map(({ key, model, channel }) => ({ key, name: model, source: channel }));
  const languageOptions = [...choices.filter(row => row.service === "llm"), ...listed];
  const taskOptions = [...choices, ...listed];
  const taskChange = (id: string) => (choice?: Choice) =>
    mutateCatalog(next => setTaskChoice(next, taskKinds, id, choice));
  const courseChange = (id: Parameters<typeof setCourseChoice>[1]) => (choice?: Choice) =>
    mutateCatalog(next => setCourseChoice(next, id, choice?.selection));
  function selectListed(key: string, change: Field["change"]) {
    const match = discovered.find(row => row.key === key);
    if (!match) return;
    const { channel, model } = match;
    const ref = providerAdapter(channel, "llm", connectionTargets, adapters);
    const selection = newLanguageSelection();
    mutateCatalog(next => addLanguageModel(next, ref, channel.name, { model, name: "" }, false, selection));
    change({ mode: "reference", selection });
  }

  function revealCustom(group: Field["group"]) {
    setExpanded(true);
    setMore(true);
    requestAnimationFrame(() => {
      const target = advanced.current?.querySelector<HTMLButtonElement>(`[data-custom-group="${group}"]`);
      if (!target) return;
      target.focus({ preventScroll: true });
      scrollToSettingsElement(target.closest("[data-setting-title]"), "auto");
    });
  }
  function field({ title, detail, hint, value, follow: parent, group, task: allowTask, exceptions = [], change }: Field) {
    const inherited = value === "global" || value === "inherit";
    const missing = !inherited && !!value && !byKey.has(value);
    const count = exceptions.length;
    const invalid = exceptions.some(key => key !== "inherit" && !byKey.has(key));
    const options: AssignmentOption[] = [];
    if (parent) options.push({ key: "global", name: parent });
    if (allowTask) options.push({ key: "inherit", name: followDefault });
    if (missing) {
      const previous = flattenModels(draft, ["llm", "task"]).find(row => row.key === value);
      const source = previous && modelProvider(draft, previous.service, previous.profile, previous.model);
      options.push({ key: value, name: [previous?.model?.name, unavailable].filter(Boolean).join(" · "), source, disabled: true });
    }
    options.push(...(allowTask ? taskOptions : languageOptions));
    return <div key={title} data-setting-title={title} className={assignmentRow}>
      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-sm font-medium" title={hint}>{title}</span>
          {count > 0 && <button type="button" className="text-xs text-muted-foreground hover:text-foreground hover:underline"
            onClick={() => revealCustom(group)}>{zh ? `已自定义 ${count} 项` : translate("{{count}} customized", { count })}</button>}
          {(invalid || missing) && <span className="text-xs text-destructive">{zh ? "模型不可用" : translate("Unavailable model")}</span>}
        </div>
        {detail && <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{detail}</p>}
      </div>
      <AssignmentPicker title={title} service="llm" options={options} disabled={applying || saving}
        customGroup={parent && !detail && value !== "global" ? group : undefined}
        value={value} onChange={key => {
          if (key.startsWith("listed:")) selectListed(key, change);
          else if (key === "global") change();
          else if (key === "inherit") change({ mode: "inherit" });
          else if (byKey.has(key)) change(byKey.get(key)!.choice);
        }} />
    </div>;
  }
  function roleField(role: CourseRole) {
    const [id, chinese, english, group] = role;
    const parent = group === "learning" ? followLearning : follow(group === "review"
      ? (zh ? "跟随独立审核" : translate("Use review model")) : (zh ? "跟随课堂教学" : translate("Use teaching model")),
      groups[group] ? choiceKey(groups[group].choice) : learning);
    const pin = courseOverride(llm, role);
    return field({ title: zh ? chinese : english, value: pin ? languageKey(pin) : "global",
      group: "learning", follow: parent, change: courseChange(id) });
  }
  function groupField(group: "teaching" | "review", title: string) {
    const choice = groups[group]?.choice;
    return field({ title, value: choice ? choiceKey(choice) : "global",
      group: "learning", follow: followLearning, change: courseChange(group) });
  }
  function taskFields(kinds: TaskKindInfo[], parent: ReturnType<typeof follow>) {
    return kinds.map(kind => {
      const pin = taskOverride(draft, kind.id);
      const copy = TASK_TEXT[kind.id];
      return field({ title: copy ? t(copy.label) : kind.id, hint: copy && t(copy.detail), value: pin ? choiceKey(pin) : "global",
        task: true, group: isReadingTask(kind) ? "reading" : "auxiliary", follow: parent, change: taskChange(kind.id) });
    });
  }
  const primary = courseRoles.filter(role => role[3] === "learning");
  const hasLanguage = choices.some(row => row.service === "llm") || discovered.length > 0;
  return <div ref={advanced} data-tour="tour-nav-task-models">
    <div className="mb-2 flex flex-wrap items-center justify-between gap-3 px-3">
      <h3 className="text-[15px] font-semibold">{t("Task models")}</h3>
    </div>
    {field({
      title: t("Default model"), detail: zh ? "用于日常对话和跟随默认设置的任务。" : translate("For conversations and tasks using the default."),
      value: defaultKey, change: choice => {
        if (choice?.selection) mutateCatalog(next => stageRegistryAction(next, {
          kind: "default", service: "llm", ...choice.selection,
        }));
      },
    })}
    {(hasLanguage || choices.length > 0 || hasCustom) && <>
      {field({ title: t(GROUP_TEXT.mastery), detail: zh ? "路线规划、教学、练习与考核" : translate("Planning, teaching, practice and assessment"),
        value: groups.learning ? learning : "global", group: "learning", follow: followDefault, exceptions: learningOverrides, change: courseChange("learning") })}
      {field({ title: t(GROUP_TEXT.reading), detail: zh ? "词汇讲解、翻译、阅读指导与练习" : translate("Vocabulary, translation, guidance and practice"),
        value: reading, task: true, group: "reading", exceptions: readingOverrides, change: taskChange("reading") })}
      {field({ title: zh ? "辅助任务" : translate("Auxiliary tasks"), detail: zh ? "对话和学习目标命名、开场建议、输入提示" : translate("Titles, learning goal names, starters and typing hints"),
        value: auxiliary, task: true, group: "auxiliary", exceptions: auxiliaryOverrides, change: taskChange("auxiliary") })}
      <AssignmentDisclosure title={zh ? "高级模型分配" : translate("Advanced assignments")} open={expanded} toggle={() => setExpanded(!expanded)}>
        {() => <>
        {roleField(primary[0])}
        {groupField("teaching", zh ? "课堂教学" : translate("Classroom teaching"))}
        {primary.slice(1).map(roleField)}
        {groupField("review", zh ? "独立审核" : translate("Independent review"))}
        <AssignmentDisclosure title={zh ? "更多任务分配" : translate("Individual tasks")} open={more} toggle={() => setMore(!more)}>
          {() => <>
          {(["teaching", "review"] as const).map(group => <div key={group}>
            <h4 className="px-3 py-3 text-sm font-semibold">{group === "teaching"
              ? (zh ? "课堂教学" : translate("Classroom teaching")) : (zh ? "独立审核" : translate("Independent review"))}</h4>
            {courseRoles.filter(role => role[3] === group).map(roleField)}
          </div>)}
          {!!readingKinds.length && <h4 className="px-3 py-3 text-sm font-semibold">{t(GROUP_TEXT.reading)}</h4>}
          {taskFields(readingKinds, follow(zh ? "跟随阅读模型" : translate("Use reading model"), reading))}
          {!!auxiliaryKinds.length && <h4 className="px-3 py-3 text-sm font-semibold">{zh ? "辅助任务" : translate("Auxiliary tasks")}</h4>}
          {taskFields(auxiliaryKinds, follow(zh ? "跟随辅助任务" : translate("Use auxiliary model"), auxiliary))}
          </>}
        </AssignmentDisclosure>
        {hasCustom && <button type="button" disabled={applying || saving} className="mx-3 mb-4 text-[13px] underline underline-offset-4"
          onClick={() => mutateCatalog(next => resetAssignments(next, taskKinds))}>
          {zh ? "全部恢复跟随默认模型" : translate("Reset all assignments to default")}
        </button>}
        </>}
      </AssignmentDisclosure>
    </>}
  </div>;
}

export default TaskModelsWorkspace;
