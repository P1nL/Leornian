"use client";
import { LoadProgress } from "./LoadProgress";

import { useTranslation } from "react-i18next";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { SettingRow, SettingSection } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { useCourseRead } from "./useCourseRead";
import { Frame } from "./Programming";
import { LearningProfile } from "./LearningProfile";
import { RouteHandbook } from "./RouteHandbook";
import { programmingLabels } from "./programming-pages";
import type { components } from "./shared/course-contracts";

export { useCourseRead };
type S = components["schemas"];
export function useCopy() {
  const { i18n } = useTranslation();
  return (zh: string, en: string) =>
    (i18n?.resolvedLanguage || i18n?.language || "zh").startsWith("zh") ? zh : en;
}

export function ReadState({
  error,
  reload,
}: {
  error?: string;
  reload: () => void;
}) {
  const c = useCopy();
  return error ? (
    <InlineAlert
      tone="danger"
      action={
        <Button size="sm" variant="secondary" onClick={reload}>
          {c("重新读取", "Retry")}
        </Button>
      }
    >
      {error}
    </InlineAlert>
  ) : (
    <LoadProgress label={c("正在读取课程记录…", "Loading course records…")} />
  );
}

export function CourseMemoryPanel() {
  const c = useCopy();
  const scope = useActiveWorkspaceId();
  return <>
    <RouteHandbook key={scope} copy={c} />
    <SettingSection
      title={c("全局教学偏好", "General teaching preferences")}
      description={c(
        "可按学科或课程调整讲解偏好。当轮对话中的要求优先。",
        "Choose preferences by subject or course. Your current request takes priority.",
      )}
    >
      <Frame view="memory" />
    </SettingSection>
  </>;
}

export function CourseProgressPanel() {
  const { i18n } = useTranslation();
  const labels = programmingLabels(i18n.resolvedLanguage || i18n.language || "zh").routeOutline;
  const c = useCopy(),
    read = useCourseRead<S["CourseProgress"][]>("/v1/course-progress");
  return (
    <SettingSection
      title={c("课程进度", "Course progress")}
      description={c(
        "展开课程，查看各节点的学习记录和考核结果。",
        "Expand a course to see learning records and assessment results for each step.",
      )}
    >
      {!read.data ? (
        <ReadState {...read} />
      ) : !read.data.length ? (
        <p className="text-sm text-muted-foreground">
          {c("还没有学习路线。", "No course routes yet.")}
        </p>
      ) : (
        read.data.map((plan) => {
          const passed = plan.nodes.filter((n) => n.concept_passed_at).length;
          const showConcept = !plan.mode || plan.mode === "exam" || passed > 0;
          const showExecution = plan.nodes.some(node => node.execution_passed_at);
          const results = (node: S["CourseNodeResult"]) => [
            node.study_status === "studied" && c("已参与学习", "Studied"),
            node.study_status === "finished" && c("已结束本节点", "Step finished"),
            showConcept && `${c("概念考核", "Concept check")}：${node.concept_passed_at ? c("已通过", "Passed") : c("无通过记录", "No pass recorded")}`,
            showExecution && `${c("编程考核", "Execution check")}：${node.execution_passed_at ? c("已通过", "Passed") : c("无通过记录", "No pass recorded")}`,
          ].filter(Boolean).join(" · ");
          return (
            <details
              key={plan.revision_id}
              className="border-b border-[var(--border)] py-3"
            >
              <summary className="cursor-pointer text-sm font-medium">
                {plan.title}{" "}
                <span className="text-xs text-muted-foreground">
                  {" "}
                  · {c("版本", "v")}
                  {plan.revision} ·{" "}
                  {!plan.confirmed ? c("待确认路线", "Draft route")
                    : plan.mode && !showConcept ? `${labels.modes[plan.mode]} · ${labels.nodes.replace("{count}", String(plan.nodes.length))}`
                    : `${c("概念考核", "Concept checks")} ${passed}/${plan.nodes.length}`}
                </span>
              </summary>
              {plan.confirmed && plan.nodes.length > 0 && (
                <LearningProfile plan={plan} labels={labels.profile} />
              )}
              {plan.nodes.map((node) => (
                <SettingRow
                  key={node.key}
                  title={node.title}
                  control={null}
                  description={plan.confirmed ? results(node) : undefined}
                />
              ))}
            </details>
          );
        })
      )}
    </SettingSection>
  );
}
