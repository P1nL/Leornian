"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import type { CourseOutline } from "./study-contract";
import type { programmingLabels } from "./programming-pages";
import { LoadProgress } from "./LoadProgress";
import { useCourseRead } from "./useCourseRead";
import styles from "./RouteTimeline.module.css";

type Labels = ReturnType<typeof programmingLabels>["routeOutline"];
type Definition = components["schemas"]["CompetencyDefinition"];
type Target = { id: string; version: string; nodes: Set<string> };

function Standards({ targets, labels }: { targets: Target[]; labels: Labels }) {
  const { data, error, reload } = useCourseRead<Definition[]>("/v1/competency-frameworks");
  const text = labels.standards;
  if (error) return <p role="alert">{text.unavailable} <button className="underline" onClick={reload}>{labels.profile.retry}</button></p>;
  if (!data) return <LoadProgress label={text.loading} />;
  const names = (ids: string[] = []) => ids.map(id => data.find(item => item.id === id)?.title).filter(Boolean).join(" · ");
  return <div className="mb-3 space-y-3 text-[13px]">
    {targets.map(target => {
      const skill = data.find(item => item.id === target.id && item.version === target.version);
      const key = `${target.id}:${target.version}`;
      if (!skill) return <p key={key}>{[...target.nodes].join(" · ")} — {text.unavailable}</p>;
      const facts = [
        [text.area, skill.engineering_dimension && text.areas[skill.engineering_dimension]],
        [text.behavior, skill.behavior], [text.criteria, skill.criteria], [labels.evidence, skill.evidence],
        [text.general, skill.general.join(" · ")], [text.requires, names(skill.prerequisites)],
        [text.related, names(skill.related)],
      ];
      return <details className={styles.record} key={key}>
        <summary>
          <span className="min-w-0">
            <strong className="block font-medium">{skill.title}</strong>
            <span className="text-xs text-muted-foreground">{labels.methods[skill.framework]} · {[...target.nodes].join(" · ")}</span>
          </span>
          <ChevronDown size={14} />
        </summary>
        <dl className={styles.facts}>
          {facts.map(([label, value]) => value && <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
        </dl>
      </details>;
    })}
  </div>;
}

export function CourseCompetencies({ outline, labels }: { outline: CourseOutline; labels: Labels }) {
  const [opened, setOpened] = useState(false);
  const targets = new Map<string, Target>();
  for (const node of outline.document.nodes) {
    for (const { definition_id: id, definition_version: version } of node.competencies ?? []) {
      if (!id || !version || id.startsWith("local.")) continue;
      const key = `${id}:${version}`;
      if (!targets.has(key)) targets.set(key, { id, version, nodes: new Set() });
      targets.get(key)!.nodes.add(node.title);
    }
  }
  if (!targets.size) return null;
  return <details className={styles.requirements} onToggle={event => {
    if (event.currentTarget.open) setOpened(true);
  }}>
    <summary>{labels.standards.title}<ChevronDown size={15} /></summary>
    {opened && <Standards targets={[...targets.values()]} labels={labels} />}
  </details>;
}
