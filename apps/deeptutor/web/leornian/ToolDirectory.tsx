"use client";
import { LoadProgress } from "./LoadProgress";

import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import type { components } from "./shared/course-contracts";
import { useCourseRead } from "./useCourseRead";

type Entry = components["schemas"]["CourseToolEntry"];
type Scope = "all" | "chat" | "course";

const titles: Record<string, string> = {
  learning_get_context: "读取当前学习上下文",
  list_artifacts: "查找教学文档",
  read_artifact: "读取教学文档",
  request_teaching_artifact: "请求编写教学文档",
  request_artifact_revision: "请求修订教学文档",
  list_learning_artifact_candidates: "查找节点练习",
  get_learning_component_contracts: "读取互动组件说明",
  prepare_learning_composition: "准备互动学习内容",
  prepare_learning_template: "准备示例与教学模板",
  prepare_learning_practice_composition: "准备互动练习",
  list_learning_response_candidates: "查找作答题目",
  prepare_learning_response_composition: "准备作答工作区",
  prepare_learning_code_review_composition: "准备代码评审",
  prepare_learning_code_review_composition_v2: "准备带完成记录的代码评审",
  list_learning_program_candidates: "查找编程练习",
  prepare_learning_program_composition: "准备编程练习工作区",
  prepare_learning_assisted_composition: "准备辅助练习",
  prepare_learning_hint_composition: "准备分步提示",
  prepare_learning_demo_composition: "准备可播放演示",
  request_learning_practice_supply: "请求补充练习",
  get_learning_practice_supply: "读取练习准备状态",
  get_execution_environments: "查看课程执行环境",
  request_execution_environment: "请求准备课程环境",
  request_learning_program_supply: "请求补充编程题",
  get_learning_program_supply: "读取编程题准备状态",
  lookup_public_teaching_fact: "核对公开资料",
};

export function ToolDirectory({ query, language, chatMatches, chatError, children }: {
  query: string; language: string; chatMatches?: number; chatError: boolean; children: ReactNode;
}) {
  const { t } = useTranslation();
  const [scope, setScope] = useState<Scope>("all");
  const course = useCourseRead<Entry[]>("/v1/course-tools");
  const zh = language === "zh";
  const labels = { all: zh ? "全部" : t("All"), chat: zh ? "聊天可用" : t("Chat tools"),
    course: zh ? "课程可用" : t("Course tools") };
  const effect = (tool: Entry) => tool.effect === "read"
    ? (zh ? "读取" : t("Read")) : (zh ? "提交准备请求" : t("Request preparation"));
  const needle = query.trim().toLocaleLowerCase();
  const matches = course.data?.filter(tool => [tool.name, titles[tool.name], tool.description, effect(tool)]
    .filter(Boolean).join(" ").toLocaleLowerCase().includes(needle));
  const showChat = scope !== "course", showCourse = scope !== "chat";
  const empty = (!showChat || (chatMatches === 0 && !chatError)) && (!showCourse || matches?.length === 0);

  return <div className="space-y-6">
    <div role="group" aria-label={zh ? "工具适用范围" : t("Tool scope")} className="flex flex-wrap gap-1">
      {(Object.keys(labels) as Scope[]).map(key =>
        <button key={key} type="button" aria-pressed={key === scope} onClick={() => setScope(key)}
          className={`rounded-md px-3 py-1.5 text-xs ${key === scope ? "bg-[var(--muted)] font-medium" : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50"}`}>
          {labels[key]}
        </button>)}
    </div>
    {empty && <p role="status" className="text-sm text-muted-foreground">
      {needle ? t("No tools match “{{query}}”.", { query: query.trim() }) : (zh ? "此范围内没有工具。" : t("No tools in this scope."))}
    </p>}
    {showChat && (chatMatches !== 0 || chatError) && <section aria-label={labels.chat} className="space-y-4">
      <h2 className="text-base font-semibold">{labels.chat}</h2>
      {children}
    </section>}
    {showCourse && matches?.length !== 0 && <section aria-label={labels.course}>
      <h2 className="text-base font-semibold">{labels.course}</h2>
      <p className="mt-1 mb-3 text-xs text-muted-foreground">{zh
        ? "仅供查阅。每次教学可调用哪些工具，由课程角色、节点和已授予的权限决定。"
        : t("Read-only directory. Each teaching turn uses only tools permitted by its role, node and existing permissions.")}</p>
      {matches ? <div className="divide-y divide-[var(--border)] border-y border-[var(--border)]">
        {matches.map(tool => <details key={tool.name} className="px-2 py-3">
          <summary className="dt-divided-entry cursor-pointer break-words text-sm">
            <span className="dt-entry-highlight inline-block align-top">
              {zh && titles[tool.name] ? <>{titles[tool.name]} <code className="text-xs text-muted-foreground">{tool.name}</code></> : <code>{tool.name}</code>}
              <span className="ml-2 text-xs text-muted-foreground">{effect(tool)}</span>
            </span>
          </summary>
          <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{tool.description}</p>
        </details>)}
      </div> : course.error ? <p role="alert" className="text-xs">
        {zh ? "未能读取课程工具。" : t("Could not load course tools.")}{" "}
        <button type="button" onClick={course.reload} className="underline">{zh ? "重试" : t("Retry")}</button>
      </p> : <LoadProgress label={t("Loading...")} />}
    </section>}
  </div>;
}
