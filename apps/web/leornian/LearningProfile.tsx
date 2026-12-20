"use client";

import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import { selectClass } from "@/components/settings/shared";
import { Expand } from "./Expand";
import { LoadProgress } from "./LoadProgress";
import type { programmingLabels } from "./programming-pages";
import type { components } from "@leornian/api-contracts";
import { useCourseRead } from "./useCourseRead";

type Schema = components["schemas"];
type Labels = ReturnType<typeof programmingLabels>["routeOutline"]["profile"];
type ProfileProps = { plan: Schema["CourseProgress"]; labels: Labels };

type NodeRecord = Schema["NodeLearningProfile"];
type Preferences = Pick<Schema["UpdateNodeLearningProfile"], "use_prior" | "disputed_prior">;

function Evidence({ node, labels, save, busy }: {
  node: NodeRecord; labels: Labels; save: (edit: Preferences) => void; busy: boolean;
}) {
  const receipt = "mt-2 space-y-1 border-s border-[var(--border)] ps-3 text-xs text-muted-foreground";
  const disputed = node.disputed_prior ?? [];
  return <div className="space-y-3">
    {node.dimensions.map(({ dimension, summary, evidence }) => {
      const description = <>
        <span className="font-medium">{labels.dimensions[dimension]}</span>
        <span className="block whitespace-pre-line text-muted-foreground">{summary || labels.unknownEvidence}</span>
      </>;
      if (!evidence.length) return <div key={dimension}>{description}</div>;
      return <details key={dimension}>
        <summary className="cursor-pointer">{description}</summary>
        {evidence.map(item => <div key={`${item.source}:${item.receipt_id}`} className={receipt}>
          <p className="whitespace-pre-line text-sm text-foreground">{item.detail}</p>
          <p>{labels.sources[item.source]} · <time dateTime={item.occurred_at}>{new Date(item.occurred_at).toLocaleString()}</time></p>
          <p>{labels.receipt} · {item.receipt_id}</p>
        </div>)}
      </details>;
    })}
    {(!!node.prior_evidence.length || node.use_prior === false) && <details>
      <summary className="cursor-pointer font-medium">{labels.prior}</summary>
      <label className="mt-2 flex items-center gap-2">
        <input type="checkbox" checked={node.use_prior !== false} disabled={busy}
          onChange={event => save({ use_prior: event.currentTarget.checked })} />
        {labels.usePrior}
      </label>
      {node.prior_evidence.map(item => <div key={`${item.competency}:${item.dimension}:${item.receipt_id}`} className={receipt}>
        <p className="text-sm text-foreground">{item.competency} · {item.detail}</p>
        <p>{labels.checks[item.dimension]} · {labels.priorStatus[item.status]}</p>
        <p>{item.course} · {labels.revision.replace("{revision}", String(item.revision))} · {item.node}</p>
        <p><time dateTime={item.occurred_at}>{new Date(item.occurred_at).toLocaleString()}</time> · {labels.receipt} · {item.receipt_id}</p>
        <label className="flex items-center gap-2">
          <input type="checkbox" disabled={busy} checked={disputed.includes(item.receipt_id)}
            onChange={event => save({ disputed_prior: event.currentTarget.checked
              ? [...disputed, item.receipt_id] : disputed.filter(id => id !== item.receipt_id) })} />
          {labels.dispute}
        </label>
      </div>)}
    </details>}
  </div>;
}

function ProfileContent({ plan, labels }: ProfileProps) {
  const path = `/v1/plan-revisions/${encodeURIComponent(plan.revision_id)}/learning-profile`;
  const { data, error, reload, update } = useCourseRead<Schema["LearningProfile"]>(path);
  const [selected, setSelected] = useState(plan.nodes[0].key);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<Schema["LearningProfile"]>();
  const node = data?.revision_id === plan.revision_id
    ? data.nodes.find(item => item.node_key === selected) : undefined;
  const acceptance = node && data?.acceptance;
  async function save(edit: Preferences) {
    if (!node || !data || busy || failed === data) return;
    setBusy(true);
    try {
      const response = await fetch(`/leornian${path}/${encodeURIComponent(node.node_key)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: node.version, help_policy: node.help_policy, reflection: node.reflection, ...edit,
        }),
      });
      if (!response.ok) throw Error();
      const saved: NodeRecord = await response.json();
      if (saved.node_key !== node.node_key) throw Error();
      update({ data: { ...data, nodes: data.nodes.map(item => item === node ? saved : item) } });
    } catch {
      setFailed(data);
    } finally {
      setBusy(false);
    }
  }
  return <div className="space-y-3 pb-4 text-sm leading-relaxed [overflow-wrap:anywhere]">
    {acceptance && <details>
      <summary className="cursor-pointer font-medium">
        {labels.acceptance} · {labels.statuses[acceptance.status]}
      </summary>
      {acceptance.criteria.map(item => <div key={`${item.node_key}:${item.competency}`}
        className="mt-2 border-s border-[var(--border)] ps-3">
        <p>{item.competency} · {labels.statuses[item.status]}</p>
        <p className="text-xs text-muted-foreground">
          {plan.nodes.find(entry => entry.key === item.node_key)?.title}
          {item.verification && ` · ${labels.checks[item.verification]}`}
        </p>
        <p className="whitespace-pre-line">{item.criterion}</p>
        <p className="text-xs text-muted-foreground">{item.detail}</p>
        {item.receipt_id && <p className="text-xs text-muted-foreground">{labels.receipt} · {item.receipt_id}</p>}
      </div>)}
    </details>}
    <label className="block">{labels.selectNode}
      <select className={`${selectClass} mt-1`} value={selected} onChange={event => setSelected(event.currentTarget.value)}>
        {plan.nodes.map(item => <option key={item.key} value={item.key}>{item.title}</option>)}
      </select>
    </label>
    {error || (data && !node) ? <p role="alert">
      {labels.unavailable} <button type="button" className="underline" onClick={reload}>{labels.retry}</button>
    </p> : node ? <Evidence key={selected} node={node} labels={labels} save={save} busy={busy || failed === data} /> : <LoadProgress label={labels.load} />}
    {data && failed === data && <p role="alert">{labels.saveError} <button type="button" className="underline" onClick={reload}>{labels.retry}</button></p>}
  </div>;
}

export function LearningProfile(props: ProfileProps) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return <>
    <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(value => !value)}
      className="flex w-full items-center justify-between gap-2 py-3 text-sm font-medium hover:text-primary">
      {props.labels.title}
      <ChevronDown size={15} className={`motion-safe:transition-transform ${open ? "rotate-180" : ""}`} />
    </button>
    <Expand id={id} open={open}><ProfileContent {...props} /></Expand>
  </>;
}
