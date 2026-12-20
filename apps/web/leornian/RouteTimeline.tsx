import { Check, ChevronDown } from "lucide-react";
import type { CourseOutline } from "./study-contract";
import type { programmingLabels } from "./programming-pages";
import { CourseCompetencies } from "./CourseCompetencies";
import styles from "./RouteTimeline.module.css";

type Labels = ReturnType<typeof programmingLabels>["routeOutline"];

function Facts({ entries }: { entries: [string, string | undefined][] }) {
  const visible = entries.filter(([, value]) => value?.trim());
  if (!visible.length) return null;
  return <dl className={styles.facts}>
    {visible.map(([label, value]) => <div key={label}>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>)}
  </dl>;
}

export function RouteTimeline({ outline, labels }: { outline: CourseOutline; labels: Labels }) {
  const { document, points, confirmed, revision, currentNode } = outline;
  const { curriculum } = document;
  const design = curriculum?.learning_design;
  const nodes = new Map(document.nodes.map(node => [node.key, node]));
  const passed = points.filter(point => point.status === "mastered").length;
  const total = document.nodes.reduce((sum, node) => sum + node.estimated_minutes, 0);
  const minutes = (value: number) => labels.minutes.replace("{count}", String(value));
  const duration = [
    total >= 60 ? labels.hours.replace("{count}", String(Math.floor(total / 60))) : "",
    total < 60 || total % 60 ? minutes(total % 60) : "",
  ].filter(Boolean).join(" ");
  const schedule = `${labels.nodes.replace("{count}", String(points.length))} · ${labels.estimate.replace("{duration}", duration)}`;
  return <div className={styles.route}>
    <header>
      <h2 className="text-lg font-semibold leading-snug">{document.title}</h2>
      <p className="mt-1.5 text-xs text-muted-foreground">
        {(confirmed ? labels.confirmed : labels.draft).replace("{revision}", String(revision))} · {schedule}
      </p>
      <p className="mt-3 whitespace-pre-line text-sm leading-relaxed">{document.summary}</p>
      {design && design.outcome.trim() !== document.summary.trim() && <div className="mt-3">
        <Facts entries={[[labels.outcome, design.outcome]]} />
      </div>}
    </header>
    {confirmed && points.length > 0 && (!design || design.mode === "exam" || passed > 0) && <div className="mt-5">
      <div className="mb-2 flex items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">{labels.progress}</span>
        <span className="text-xs tabular-nums text-muted-foreground">{labels.passed} {passed} / {points.length}</span>
      </div>
      <div className={styles.track} role="progressbar" aria-label={labels.mastery}
        aria-valuemin={0} aria-valuemax={points.length} aria-valuenow={passed}>
        <div style={{ width: `${100 * passed / points.length}%` }} />
      </div>
    </div>}
    <CourseCompetencies key={`skills:${outline.revisionId}`} outline={outline} labels={labels} />
    <details className={styles.requirements}>
      <summary>{labels.requirements}<ChevronDown size={15} /></summary>
      <Facts entries={[
        [labels.request, outline.request],
        [labels.mode, design ? labels.modes[design.mode] : undefined],
        [labels.framework, design ? labels.methods[design.framework] : undefined],
        [labels.task.local, design?.local_framework ? [
          design.local_framework.name, design.local_framework.method, design.local_framework.criteria,
        ].join("\n") : undefined],
        [labels.supporting, design?.supporting_frameworks?.map(method => labels.methods[method]).join(" · ")],
        [labels.schedule, schedule],
        [labels.technologies, curriculum?.technologies?.map(item => [item.name, item.version].filter(Boolean).join(" ")).join(", ")],
        [labels.materials, curriculum?.texts.map(item =>
          `${item.role === "primary" ? labels.primaryText : labels.referenceText} · ${item.title}${item.edition ? ` (${item.edition})` : ""}`).join("\n")],
        [labels.project, curriculum?.project ? `${curriculum.project.title} — ${curriculum.project.outcome}` : undefined],
        [labels.conventions, curriculum?.project?.conventions?.join("\n")],
        [labels.environment, document.environment_dependencies?.map(env =>
          [env.title, ...env.dependencies.map(dep => `${dep.name} ${dep.version}`)].join(" · ")).join("\n")],
        [labels.gaps, document.environment_gaps?.join("\n")],
        [labels.assumptions, document.assumptions.join("\n")],
      ]} />
    </details>
    <ol className={styles.timeline}>
      {points.map((point, index) => {
        const node = nodes.get(point.id);
        if (!node) return null;
        const current = confirmed && point.id === currentNode;
        const mastered = confirmed && point.status === "mastered";
        return <li key={point.id} aria-current={current ? "step" : undefined} data-passed={mastered || undefined}>
          <details>
            <summary>
              <span className={styles.marker} aria-hidden>{mastered && <Check size={12} strokeWidth={3} />}</span>
              <span className="min-w-0 flex-1">
                <span className="flex items-baseline gap-2 font-medium">
                  <span className="text-xs tabular-nums text-muted-foreground">{String(index + 1).padStart(2, "0")}</span>
                  {point.name}
                </span>
                <span className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                  {current && <span className="font-medium text-[var(--primary)]">{labels.current}</span>}
                  {mastered ? <span>{labels.passed}</span> : !current && confirmed && point.status === "learning" && <span>{labels.studied}</span>}
                  <span>{minutes(node.estimated_minutes)}</span>
                </span>
              </span>
              <ChevronDown size={15} />
            </summary>
            <div className="pb-3 ps-8">
              <p className="whitespace-pre-line leading-relaxed">{node.objective}</p>
              <Facts entries={[
                [labels.framework, node.framework ? labels.methods[node.framework] : undefined],
                [labels.topics, node.material_plan?.topics?.join(" · ")],
                [labels.prerequisites, node.prerequisite_keys?.map(key => nodes.get(key)?.title).filter(Boolean).join(" · ")],
                [labels.chapters, node.curriculum_chapters?.map(chapter => chapter.title).join("\n")],
                [labels.milestone, node.project_milestone ?? undefined],
              ]} />
              {node.competencies?.map(skill => (
                <div key={skill.name} className="mt-3 border-s border-[var(--border)] ps-3">
                  <p className="font-medium">{skill.name}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {labels.priorities[skill.priority]} · {labels.depths[skill.depth - 1]}
                    {skill.definition_id?.startsWith("local.") && ` · ${labels.task.local} v${skill.definition_version}`}
                  </p>
                  <Facts entries={[
                    [labels.task.scenario, skill.task?.scenario],
                    [labels.division, labels.responsibilities[skill.responsibility]],
                    [labels.task.learner, skill.task?.learner],
                    [labels.task.ai, skill.task?.ai ?? undefined],
                    [labels.standards.criteria, skill.task?.criteria],
                    [labels.profile.verification, skill.task?.verification ? labels.profile.checks[skill.task.verification] : undefined],
                    [labels.evidence, skill.evidence],
                    [labels.task.transfer, skill.task?.transfer ?? undefined],
                  ]} />
                </div>
              ))}
            </div>
          </details>
        </li>;
      })}
    </ol>
  </div>;
}
