"use client";

import { useRef, useState } from "react";
import type { components } from "@leornian/api-contracts";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { connectLearner, courseHost } from "./course-host";
import { setupRead, setupWrite } from "./first-run-client";
import type { ReplyContext } from "./InlineReply";
import { codeProject, type LocalValues, type Widget } from "./message-blocks";
import { simulationResult } from "./simulation";
import { openWork } from "./WorkSurface";

type Schema = components["schemas"];
type Work = Schema["WorkSummary"];
type Document = Schema["WorkDocument"];
type Props = { block: Widget; state: LocalValues; context: ReplyContext; peer?: Widget };

function capture({ block, state, context, peer }: Props, doc: Document): Schema["WorkSave"] {
  const { id, work_id, revision, ...previous } = doc;
  const source = `${context.scope} / ${block.id} v${block.revision}` +
    (peer ? ` ↔ ${peer.id} v${peer.revision} (${block.link?.join(", ")})` : "");
  const summary = [block.title];
  const { source: edited, edit, ...parameters } = state;
  let project = doc.project;
  if (block.kind === "simulation") {
    summary.push(simulationResult(block, state),
      ...block.steps.map(step => `${step.key} = ${step.op}(${step.args.join(", ")})`));
  } else if (block.kind === "quadratic") {
    const [a, b, c] = block.coefficients.map((value, i) => state[i] ?? value);
    summary.push(`y = ax² + bx + c\na = ${a}, b = ${b}, c = ${c}`);
  } else if (block.kind === "slice") {
    summary.push(`items = ${JSON.stringify(block.items)}`,
      `items[${state.start ?? ""}:${state.stop ?? ""}:${state.step ?? "1"}]`);
  } else if (block.kind === "timeline" || block.kind === "compare") {
    summary.push(...block.rows.map(row => `${row.label} · ${row.text}`));
  } else if (block.kind === "algorithm") {
    summary.push(...block.frames.map(frame => `${frame.label} · ${JSON.stringify(frame.values)}`));
  }
  if ("source" in block && block.source) {
    const text = String(edited ?? block.source);
    if (!project) {
      const example = codeProject(block.language, text);
      project = { ...example, files: example.files.map(file => ({ ...file, read_only: false })) };
    }
    else {
      // Keep the target project's files and entry point intact.
      const fence = "`".repeat(Math.max(3, ...Array.from(text.matchAll(/`+/g), m => m[0].length + 1)));
      summary.push(`${fence}${block.language}\n${text}\n${fence}`);
    }
  }
  if (block.kind !== "simulation" && block.kind !== "quadratic" && Object.keys(parameters).length) {
    summary.push(`当前参数 ${JSON.stringify(parameters)}`);
  }
  return {
    ...previous, project, expected_revision: revision,
    content: [doc.content, summary.join("\n")].filter(Boolean).join("\n\n"),
    sources: [doc.sources, source].filter(Boolean).join("\n"),
    assistance: "ai_assisted",
    assistance_details: [doc.assistance_details, `来自 AI 示例${edited !== undefined ? "，包含学员编辑" : ""}。`]
      .filter(Boolean).join("\n"),
    scope: !revision && ["simulation", "quadratic"].includes(block.kind) ? "simulation" : doc.scope,
  };
}

export default function InlineWorkSave(props: Props) {
  const scope = useActiveWorkspaceId();
  const [options, setOptions] = useState<Work[]>();
  const [selected, select] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [saved, setSaved] = useState<string>();
  const request = useRef("");
  const { block, context } = props;
  async function choose() {
    setBusy(true);
    setStatus("");
    try {
      await connectLearner(courseHost(scope));
      const works = await setupRead<Work[]>("v1/works");
      setOptions(works.filter(work => work.kind === "internal"));
      setSaved(undefined);
    } catch { setStatus("暂时无法读取当前作品。"); }
    finally { setBusy(false); }
  }
  async function save() {
    setBusy(true);
    setStatus("");
    const outline = context.outline;
    const link = outline?.confirmed && outline.planId && outline.currentNode
      ? { plan_id: outline.planId, plan_revision: outline.revision, node_key: outline.currentNode } : null;
    try {
      if (!request.current) request.current = crypto.randomUUID();
      const id = selected || (await setupWrite<Work>("v1/works", "POST",
        { title: block.title, link }, request.current)).id;
      const path = `v1/works/${id}/document`;
      const doc = await setupRead<Document>(path);
      const draft = capture(props, doc);
      if (draft.content.length > 100000 || (draft.sources?.length ?? 0) > 4000 ||
          (draft.assistance_details?.length ?? 0) > 4000) {
        setStatus("作品内容已达到容量上限，请另选作品。");
        return;
      }
      await setupWrite<Document>(path, "PUT", draft);
      request.current = "";
      setSaved(id);
      setOptions(undefined);
      setStatus("已存入作品草稿。");
    } catch (error) {
      setStatus(error instanceof Error && error.name !== "TypeError"
        ? error.message : "保存结果待核对，请先查看作品草稿。");
    } finally { setBusy(false); }
  }
  return <>
    {!options ? <button type="button" disabled={busy} onClick={choose}>存为作品草稿</button> : <>
      <select aria-label="保存到作品" value={selected} onChange={event => select(event.target.value)} disabled={busy}>
        <option value="">{context.outline?.confirmed ? "新建课程作品" : "新建独立作品"}</option>
        {options.map(work => <option key={work.id} value={work.id}>{work.title}</option>)}
      </select>
      <button type="button" disabled={busy} onClick={save}>{selected ? "追加示例" : "保存"}</button>
      <button type="button" disabled={busy} onClick={() => setOptions(undefined)}>取消</button>
    </>}
    {status && <span role="status">{status}</span>}
    {saved && !context.surface && <button type="button" onClick={() => openWork({ id: saved })}>打开作品</button>}
  </>;
}
