"use client";

import { Fragment, useCallback, useEffect, useRef, useState, type ComponentProps } from "react";
import { createPortal } from "react-dom";
import { ArrowLeft, ArrowRight, Expand, MessageCircle, Shrink } from "lucide-react";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { useOpenCourseLocation } from "./course-navigation";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { knownCourseHost } from "./course-host";
import { studyConversationHref } from "./programming-pages";
import { expandInline } from "./InlineViewer";
import { codeProject, linkedControls, sliceIndices, splitReply, type LocalValues, type Widget } from "./message-blocks";
import InlineWorkSave from "./InlineWorkSave";
import SimulationPlot from "./SimulationPlot";
import { displayValue, simulationResult } from "./simulation";
import type { components } from "@leornian/api-contracts";
import type { CourseOutline } from "./study-contract";
import styles from "./InlineReply.module.css";

type Schema = components["schemas"];
export type ReplyContext = {
  scope: string;
  sessionId?: string | null;
  messageId?: number;
  course?: boolean;
  surface?: "reading" | "note";
  outline?: CourseOutline;
  prefill?: (text: string) => void;
};

function readValues(key: string): LocalValues {
  if (typeof window === "undefined") return {};
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || "{}");
    return Object.fromEntries(Object.entries(value).filter((pair): pair is [string, number | string] =>
      typeof pair[1] === "number" || typeof pair[1] === "string"));
  } catch { return {}; }
}

function Curve({ coefficients }: { coefficients: number[] }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [a, b, c] = coefficients;
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    ctx.clearRect(0, 0, 960, 480);
    ctx.lineWidth = 1.5;
    ctx.font = "20px system-ui";
    ctx.fillStyle = getComputedStyle(ctx.canvas).color;
    ctx.strokeStyle = ctx.fillStyle;
    for (let i = -10; i <= 10; i++) {
      ctx.globalAlpha = i === 0 ? 0.6 : 0.12;
      ctx.beginPath();
      ctx.moveTo(480 + i * 48, 0);
      ctx.lineTo(480 + i * 48, 480);
      ctx.moveTo(0, 240 + i * 24);
      ctx.lineTo(960, 240 + i * 24);
      ctx.stroke();
    }
    ctx.globalAlpha = 0.8;
    ctx.fillText("0", 459, 263);
    ctx.fillText("5", 718, 263);
    ctx.fillText("5", 459, 127);
    ctx.fillText("x", 939, 229);
    ctx.fillText("y", 491, 20);
    ctx.globalAlpha = 1;
    ctx.lineWidth = 4;
    ctx.strokeStyle = "#0d9488";
    ctx.beginPath();
    for (let px = 0; px <= 960; px++) {
      const x = (px - 480) / 48;
      ctx.lineTo(px, 240 - (a * x * x + b * x + c) * 24);
    }
    ctx.stroke();
  }, [a, b, c]);
  const equation = `y = ${a}x² ${b < 0 ? "−" : "+"} ${Math.abs(b)}x ${c < 0 ? "−" : "+"} ${Math.abs(c)}`;
  return <><canvas ref={canvas} width={960} height={480} role="img" aria-label={equation} />
    <output>{equation}</output>
    <p>{a === 0 ? b === 0 ? "常数函数" : "一次函数" :
      `开口向${a > 0 ? "上" : "下"}，顶点 (${displayValue(-b / (2 * a))}, ${displayValue(c - b * b / (4 * a))})`}</p></>;
}

function Cells({ items, selected }: { items: (string | number)[]; selected?: number[] }) {
  return <div className={styles.cells}>{items.map((value, i) =>
    <span key={i} data-selected={selected?.includes(i)}>
      <small>{i}</small><code>{JSON.stringify(value)}</code>
    </span>)}</div>;
}

function Experiment({ block, state, update }: {
  block: Widget; state: LocalValues; update: (key: string, value: number | string) => void;
}) {
  const index = Number(state.frame ?? 0);
  if (block.kind === "simulation") return <SimulationPlot block={block} state={state} update={update} />;
  if (block.kind === "quadratic") {
    const coefficients = block.coefficients.map((initial, i) => Number(state[i] ?? initial));
    return <>
      <Curve coefficients={coefficients} />
      <div className={styles.parameters}>{coefficients.map((value, i) =>
        <label key={i}>{"abc"[i]} = {value}
          <input type="range" min={-10} max={10} step={0.1} value={value}
            onChange={event => update(String(i), event.target.valueAsNumber)} />
        </label>)}</div>
    </>;
  }
  if (block.kind === "slice") {
    const start = state.start ?? "", stop = state.stop ?? "", step = state.step ?? "1";
    const nums = [start, stop, step].map(v => v === "" ? null : Number(v));
    const valid = nums.every(v => v === null || Number.isSafeInteger(v)) && nums[2] !== 0;
    const selected = valid ? sliceIndices(block.items.length, nums[0], nums[1], nums[2] ?? 1) : [];
    return <>
      <Cells items={block.items} selected={selected} />
      <div className={styles.parameters}>{["start", "stop", "step"].map((key, i) =>
        <label key={key}>{key}<input type="number" step={1} value={[start, stop, step][i]}
          placeholder="默认" onChange={event => update(key, event.target.value)} /></label>)}</div>
      <output>{valid ? `items[${start}:${stop}:${step}] → ${JSON.stringify(selected.map(i => block.items[i]))}`
        : "请使用整数，步长不能为 0。"}</output>
    </>;
  }
  if (block.kind === "compare") {
    const term = String(state.term ?? "");
    return <>
      <input type="search" value={term} aria-label="筛选材料" placeholder="筛选材料"
        onChange={event => update("term", event.target.value)} />
      <div className={styles.compare}>{block.rows.filter(row =>
        `${row.label} ${row.text}`.toLowerCase().includes(term.toLowerCase())).map((row, i) =>
        <div key={i}><strong>{row.label}</strong><p>{row.text}</p></div>)}</div>
    </>;
  }
  if (block.kind === "study") return null;
  const frames = block.kind === "algorithm" ? block.frames : block.kind === "timeline" ? block.rows : [];
  const position = Math.min(frames.length - 1, Math.max(0, Math.floor(index) || 0));
  const frame = frames[position];
  const source = "source" in block ? block.source : null;
  const editing = block.kind === "code" || Boolean(state.edit);
  return <>
    {frame && <>
      <div className={styles.toolbar}>
        <button type="button" aria-label="上一步" disabled={!position} onClick={() => update("frame", position - 1)}><ArrowLeft size={16} /></button>
        <input type="range" min={0} max={frames.length - 1} value={position} aria-label="进度"
          onChange={event => update("frame", event.target.valueAsNumber)} />
        <span>{position + 1} / {frames.length}</span>
        <button type="button" aria-label="下一步" disabled={position + 1 === frames.length}
          onClick={() => update("frame", position + 1)}><ArrowRight size={16} /></button>
      </div>
      <strong>{frame.label}</strong>
      {"text" in frame ? <p>{frame.text}</p> : <Cells items={frame.values} />}
    </>}
    {source && !editing && <button type="button" onClick={() => update("edit", 1)}>打开示例代码</button>}
    {source && editing && <textarea spellCheck={false} aria-label="编辑示例代码" maxLength={12000}
      value={String(state.source ?? source)} onChange={event => update("source", event.target.value)} />}
  </>;
}

function EnterCourse({ block, context }: { block: Schema["StudyBlock"]; context: ReplyContext }) {
  const openCourse = useOpenCourseLocation();
  const workspace = useActiveWorkspaceId();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  async function enter() {
    if (!context.messageId || !context.sessionId || busy) return;
    const controller = new AbortController();
    pending.current = controller;
    const { signal } = controller;
    setBusy(true);
    setProblem("");
    try {
      const session = await fetch("/leornian/session", { method: "POST", signal });
      if (!session.ok) throw new Error("请先恢复当前学习身份。");
      const { actor } = await session.json();
      const body = JSON.stringify({ session_id: context.sessionId, message_id: context.messageId,
        goal: block.goal, confirmed: true });
      while (!signal.aborted) {
        const result = await fetch("/leornian/v1/dialogues/learning", { method: "POST", signal, body,
          headers: { "Content-Type": "application/json" } });
        if (!result.ok) throw new Error("原对话或学习目标暂时不可用。");
        const transition: Schema["TransitionReceipt"] = await result.json();
        if (transition.conversation_id) {
          const id = transition.conversation_id;
          const key = `leornian.native.composer:${actor.id}:${id}`;
          if (!sessionStorage.getItem(key)) sessionStorage.setItem(key, block.goal);
          await knownCourseHost(workspace)?.frame?.syncTransfer?.(actor.id, id);
          if (signal.aborted) return;
          openCourse(studyConversationHref(id));
          return;
        }
        let ready = false;
        for (let poll = 0; poll < 20 && !signal.aborted; poll++) {
          await new Promise(resolve => setTimeout(resolve, 350));
          const job = await fetch(`/leornian/v1/jobs/${transition.job_id}`, { signal, cache: "no-store" });
          if (!job.ok) break;
          const status = (await job.json()).status;
          if (status === "succeeded") { ready = true; break; }
          if (status === "failed") throw new Error("学习目标准备失败，请查看原任务。");
        }
        if (!ready) throw new Error("目标已接收。再次打开可继续查看原任务。");
      }
    } catch (error) {
      if (!signal.aborted) setProblem(error instanceof Error ? error.message : "暂时无法继续。");
    } finally { if (!signal.aborted) setBusy(false); }
  }
  return <><p>{block.goal}</p>
    <button type="button" disabled={busy || !context.messageId || context.messageId < 0} onClick={enter}>
      {busy ? "正在衔接原对话…" : "确认转入系统学习"}</button>
    {problem && <p role="status">{problem}</p>}</>;
}

type WidgetProps = { block: Widget; context: ReplyContext; identity: string; streaming: boolean };

function pairedIdentity(left: Widget, right: Widget) {
  return `${left.id}:${left.revision}:${right.id}:${right.revision}`;
}

function LinkedPair({ left, right, context, streaming }: {
  left: Widget; right: Widget; context: ReplyContext; streaming: boolean;
}) {
  const bindings = linkedControls(left, right);
  const key = `leornian.link.v1:${context.scope}:${pairedIdentity(left, right)}`;
  const [shared, setShared] = useState(() => readValues(key));
  const permanent = !context.surface && !context.course && context.sessionId &&
    context.messageId && context.messageId > 0
    ? `leornian.link.v1:chat:${context.sessionId}:${context.messageId}:${pairedIdentity(left, right)}` : null;
  useEffect(() => {
    if (!bindings.length || !Object.keys(shared).length) return;
    try {
      const json = JSON.stringify(shared);
      sessionStorage.setItem(key, json);
      if (permanent && permanent !== key) sessionStorage.setItem(permanent, json);
    } catch { /* Current controls remain available in memory. */ }
  }, [bindings.length, key, permanent, shared]);
  return <div className={styles.compare}>{[left, right].map((block, side) => {
    const values: LocalValues = {};
    bindings.forEach((pair, i) => {
      if (shared[i] !== undefined) values[pair[side]] = shared[i];
    });
    const identity = `leornian.inline.v1:${context.scope}:${block.id}:${block.revision}`;
    return <WidgetView key={identity} identity={identity} context={context} block={block}
      streaming={streaming} linked={values} peer={bindings.length ? (side ? left : right) : undefined}
      sync={(key, value) => {
        const index = bindings.findIndex(pair => pair[side] === key);
        if (index < 0) return false;
        setShared(previous => ({ ...previous, [index]: value }));
        return true;
      }} />;
  })}</div>;
}

function WidgetView({ block, context, identity, streaming, linked, sync, peer }: WidgetProps & {
  linked?: LocalValues; peer?: Widget; sync?: (key: string, value: number | string) => boolean;
}) {
  const [localState, setState] = useState<LocalValues>(() => readValues(identity));
  const state = { ...localState, ...linked };
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  const [status, setStatus] = useState("");
  const mount = useCallback((element: HTMLDivElement | null) => setTarget(element), []);
  const messageKey = !context.surface && !context.course && context.sessionId &&
    context.messageId && context.messageId > 0
    ? `leornian.inline.v1:chat:${context.sessionId}:${context.messageId}:${block.id}:${block.revision}` : null;
  useEffect(() => {
    if (!messageKey || messageKey === identity) return;
    // A streaming turn gets its permanent message id only when the workspace commits it.
    try {
      const saved = sessionStorage.getItem(identity);
      if (saved) sessionStorage.setItem(messageKey, saved);
    } catch { /* The turn's original draft remains available in memory. */ }
  }, [messageKey, identity]);
  const release = useCallback((user = true) => window.dispatchEvent(
    new CustomEvent("leornian:release-inline", { detail: { id: identity, user } })), [identity]);
  useEffect(() => () => { release(false); }, [release]);
  function update(key: string, value: number | string) {
    if (sync?.(key, value)) return;
    const next = { ...localState, [key]: value };
    setState(next);
    try {
      const saved = JSON.stringify(next);
      sessionStorage.setItem(identity, saved);
      if (messageKey && messageKey !== identity) sessionStorage.setItem(messageKey, saved);
    }
    catch { setStatus("本次编辑仅在当前消息内保留。"); }
  }
  function ask() {
    const selected = Object.fromEntries(Object.entries(state).filter(([key]) => key !== "source"));
    if (block.kind === "quadratic") {
      block.coefficients.forEach((v, i) => {
        selected["abc"[i]] = state[i] ?? v;
        delete selected[i];
      });
    }
    if (block.kind === "timeline" || block.kind === "algorithm") {
      selected["第几步"] = Number(state.frame ?? 0) + 1;
      delete selected.frame;
    }
    const source = typeof state.source === "string"
      ? `\n${state.source.slice(0, 2000)}${state.source.length > 2000 ? "\n（仅附前 2000 字）" : ""}` : "";
    const description = block.kind === "simulation"
      ? simulationResult(block, state) : `当前参数 ${JSON.stringify(selected)}${source}`;
    const paired = peer ? `\n联动「${peer.title}」(${peer.id} v${peer.revision})，共享 ${block.link?.join(", ")}` : "";
    const prompt = `关于「${block.title}」(${block.id} v${block.revision})，${description}${paired}\n我想问：`;
    if (context.prefill) context.prefill(prompt);
    else window.dispatchEvent(new CustomEvent("leornian:inline-question", {
      detail: { sessionId: context.sessionId, prompt },
    }));
  }
  async function saveDraft() {
    const outline = context.outline;
    if (!outline?.confirmed || !outline.planId || !outline.currentNode) return;
    const project = "source" in block && block.source
      ? codeProject(block.language, String(state.source ?? block.source)) : null;
    let content = block.title;
    if (block.kind === "simulation") {
      const steps = block.steps.map(s => `${s.key} = ${s.op}(${s.args.join(", ")})`);
      content = `${block.title}\n${simulationResult(block, state)}\n计算过程\n${steps.join("\n")}`;
    } else if (block.kind === "quadratic") {
      const [a, b, c] = block.coefficients.map((v, i) => state[i] ?? v);
      content = `${block.title}\ny = ax² + bx + c\na = ${a}, b = ${b}, c = ${c}`;
    }
    setStatus("正在保存…");
    try {
      const result = await fetch(`/leornian/v1/plans/${outline.planId}/portfolio/draft`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: 0, plan_revision: outline.revision,
          parent_version_id: null, node_key: outline.currentNode, title: block.title, content,
          scope: project ? "unknown" : "simulation",
          project, assistance: "ai_assisted", assistance_details: "来自对话中的 AI 示例，已由学员选择保存。",
          sources: `${context.scope} / ${block.id} v${block.revision}` }),
      });
      setStatus(result.ok ? "已存入课程作品草稿。" : result.status === 409
        ? "已有作品或草稿，请在课程作品中继续编辑。" : "暂时无法存入作品，请检查工程文件。");
    } catch { setStatus("保存结果待核对，请查看课程作品。"); }
  }
  if (block.kind === "study" && (!context.sessionId || context.course || context.surface || streaming)) return null;
  const local = block.kind !== "study";
  const content = <section className={styles.widget} aria-label={block.title} data-inline-kind={block.kind}>
    <header><strong>{block.title}</strong>
      {local && context.sessionId && <button type="button" aria-label={target ? "返回消息" : "在工作区展开"}
        onClick={() => target ? release() : expandInline({ id: identity, label: block.title,
          sessionId: context.sessionId!, mount })}>{target ? <Shrink size={16} /> : <Expand size={16} />}</button>}
    </header>
    {block.kind === "study" ? <EnterCourse block={block} context={context} /> :
      <Experiment block={block} state={state} update={update} />}
    {local && !streaming && (context.sessionId || context.prefill) && <div className={styles.toolbar}>
      <button type="button" onClick={ask}><MessageCircle size={14} />接着问</button>
      {context.outline?.confirmed && context.outline.currentNode &&
        (block.kind === "quadratic" || block.kind === "simulation" || ("source" in block && block.source)) &&
        <button type="button" disabled={status === "正在保存…" || status === "已存入课程作品草稿。"}
          onClick={saveDraft}>存为作品草稿</button>}
      {(!context.course || !context.outline?.confirmed || !context.outline.currentNode ||
        !("source" in block && block.source) && block.kind !== "simulation" && block.kind !== "quadratic") &&
        <InlineWorkSave block={block} state={state} context={context} peer={peer} />}
    </div>}
    {status && <p role="status">{status}</p>}
  </section>;
  return target ? <><button type="button" onClick={() => release()} className={styles.return}>{block.title} · 返回消息</button>
    {createPortal(content, target)}</> : content;
}

export default function InlineReply({ context, streaming = false, content, ...markdown }:
  ComponentProps<typeof MarkdownRenderer> & { context?: ReplyContext; streaming?: boolean }) {
  if (!context || !content.includes("```leornian-ui")) return <MarkdownRenderer {...markdown} content={content} />;
  const blocks = splitReply(content, streaming);
  const render = (block: Widget) => {
    const identity = `leornian.inline.v1:${context.scope}:${block.id}:${block.revision}`;
    return <WidgetView key={identity} identity={identity} block={block} context={context} streaming={streaming} />;
  };
  const parts = [];
  for (let i = 0; i < blocks.length; i++) {
    const current = blocks[i], next = blocks[i + 1];
    if (current.kind === "markdown") {
      if (current.text.trim()) parts.push(<MarkdownRenderer key={`md-${i}`} {...markdown} content={current.text} />);
      continue;
    }
    const gap = next?.kind === "markdown" && !next.text.trim() ? 1 : 0;
    const peer = blocks[i + 1 + gap];
    if (current.group && peer && peer.kind !== "markdown" && peer.group === current.group &&
        Boolean(current.link) === Boolean(peer.link)) {
      parts.push(<LinkedPair key={`${context.scope}:${pairedIdentity(current, peer)}`}
        left={current} right={peer} context={context} streaming={streaming} />);
      i += 1 + gap;
    } else parts.push(<Fragment key={current.id}>{render(current)}</Fragment>);
  }
  return <>{parts}</>;
}
