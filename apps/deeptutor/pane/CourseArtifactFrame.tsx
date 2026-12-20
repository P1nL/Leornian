import { Braces, CircleAlert, Layers, ListChecks } from "lucide-react";
import type { NativeArtifactFrameProps } from "../../librechat/NativeLearning";
import { StatusChip } from "./dt-ui";

const states = {
  ready: null,
  running: { tone: "info", label: "运行中" },
  completed: { tone: "neutral", label: "已完成" },
  cancelled: { tone: "neutral", label: "已取消" },
  superseded: { tone: "neutral", label: "已被替代" },
  unknown: { tone: "warning", label: "待核对" },
  unavailable: null,
} as const;

export function CourseArtifactFrame({ id, title, kind, state, issue, children }: NativeArtifactFrameProps) {
  const status = states[issue ?? state];
  const Icon = issue === "unavailable" ? CircleAlert : kind === "knowledge_check" ? ListChecks
    : kind === "code_workspace" ? Braces : Layers;
  return <section className="learning-demo demo-artifact course-artifact" aria-label={title}
    data-learning-demo data-artifact-id={id} data-presentation={kind} data-artifact-state={state} data-artifact-issue={issue}>
    <header className="course-artifact-heading">
      <Icon size={17} strokeWidth={1.65} aria-hidden />
      <h3>{title}</h3>
      {status && <StatusChip tone={status.tone}>{status.label}</StatusChip>}
    </header>
    <div className="demo-artifact-body">{children}</div>
  </section>;
}
