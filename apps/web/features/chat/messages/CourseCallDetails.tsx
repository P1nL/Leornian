"use client";

import { translate } from "@/i18n/label";
import { useState } from "react";
import { LoadProgress } from "@/leornian/LoadProgress";
import { ChevronDown } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { components } from "@leornian/api-contracts";
import { useCourseRead } from "@/leornian/useCourseRead";
import type { UsageSummary } from "./usage-summary";

type Schema = components["schemas"];
type Call = Schema["CourseCallUsage"];
type Context = Schema["ContextTokenEstimate"];
type CourseUsage = UsageSummary & {
  courseCalls?: readonly Call[]; courseUncachedInput?: number; runStops?: readonly string[];
};
export type ReplyUsage = { turn: CourseUsage; session?: CourseUsage | (() => CourseUsage) };

export function courseCostRows(calls: readonly Call[] | undefined, locale: string) {
  if (!calls?.length) return [];
  const totals = new Map<string, number>();
  let priced = 0;
  for (const { estimated_cost: cost } of calls) {
    if (!cost) continue;
    totals.set(cost.currency, (totals.get(cost.currency) ?? 0) + cost.amount);
    priced++;
  }
  const label = locale.startsWith("zh") ? "预估费用" : translate("Estimated cost");
  const coverage = priced < calls.length ? ` (${priced}/${calls.length})` : "";
  return [...totals].map(([currency, amount]) => [
    `${label}${coverage} · ${currency}`,
    amount.toLocaleString(locale, { maximumSignificantDigits: 5 }),
  ]);
}

const sections = {
  instructions: ["教学与检查指令", "Instructions"],
  tool_definitions: ["工具定义", "Tool definitions"],
  materials: ["教材与来源", "Learning materials"],
  history: ["历史对话", "Conversation history"],
  current_input: ["本轮输入", "Current input"],
  tool_exchange: ["工具调用与结果", "Tool exchanges"],
  other: ["其他上下文", "Other context"],
} satisfies Record<keyof Context, [string, string]>;

const stages: Record<string, [string, string]> = {
  "tutor.v1": ["教学", "Teaching"],
  "planner.v1": ["路线规划", "Planning"],
  "lesson.v1": ["课时编写", "Lesson writing"],
  "delivery_review.v1": ["回复检查", "Reply review"],
  "node_web_lookup.v1": ["公开资料核对", "Public source check"],
  scope: ["范围判断", "Scope decision"],
  scope_repair: ["范围修正", "Scope correction"],
  checkpoint: ["历史摘录", "History excerpt"],
  debug_admission: ["偏好核验", "Preference check"],
  author: ["授课", "Teaching"],
  continued_author: ["分段续讲", "Continued reply"],
  tool_followup: ["工具续答", "After tool use"],
  author_repair: ["回复修订", "Reply revision"],
  handoff_repair: ["交接修订", "Handoff repair"],
  operation_repair: ["操作说明修订", "Direction repair"],
  review: ["独立审核", "Independent review"],
  re_review: ["复审", "Re-review"],
  review_format_repair: ["审核格式修复", "Review format repair"],
};

const verdictLabel = {
  accepted: ["通过", "Accepted"], changes_required: ["需修改", "Changes required"], needs_input: ["需补充信息", "Needs input"],
};

function CourseOutcomes({ calls, runStops, language, locale }: {
  calls: readonly Call[]; runStops?: readonly string[]; language: 0 | 1; locale: string;
}) {
  const zh = language === 0;
  const byPhase = new Map<string, Call[]>();
  const reviews = { accepted: 0, changes_required: 0, needs_input: 0, missing: 0 };
  let attempts = 0, denied = 0, invalid = 0, stale = 0, unclassified = 0;
  let unknownCalls = 0, reported = 0, boundariesKnown = true;
  for (const call of calls) {
    const phase = call.phase ?? call.stage;
    const group = byPhase.get(phase) ?? [];
    group.push(call);
    byPhase.set(phase, group);
    if (call.review_verdict) reviews[call.review_verdict]++;
    else if (call.stage === "delivery_review.v1" && phase !== "debug_admission") reviews.missing++;
    if (call.status === "unknown") unknownCalls++;
    if (call.tokens.input != null && call.tokens.output != null) reported++;
    if (call.tool_boundaries) {
      attempts += call.tool_boundaries.attempts ?? 0;
      denied += call.tool_boundaries.denied ?? 0;
      invalid += call.tool_boundaries.invalid_arguments ?? 0;
      stale += call.tool_boundaries.stale_source ?? 0;
      unclassified += call.tool_boundaries.unclassified ?? 0;
    } else boundariesKnown = false;
  }
  const column = (group: Call[], key: string) => group.some(call => call.tokens[key] == null) ? "—"
    : group.reduce((total, call) => total + call.tokens[key], 0).toLocaleString(locale);
  const ratio = (count: number, base: number) => base ? `${count} / ${base} (${(100 * count / base).toFixed(1)}%)` : "—";
  const decisions = reviews.accepted + reviews.changes_required + reviews.needs_input;
  return <div className="my-2 space-y-3 text-[11px]">
    <table className="w-full text-right tabular-nums">
      <caption className="pb-1 text-left font-medium">{zh ? "各阶段用量（token）" : translate("Tokens by stage")}</caption>
      <thead className="text-[var(--muted-foreground)]"><tr>
        <th scope="col" className="text-left">{zh ? "阶段 · 次数" : translate("Stage · calls")}</th>
        <th scope="col">{zh ? "输入" : translate("Input")}</th><th scope="col">{zh ? "未缓存" : translate("Uncached")}</th><th scope="col">{zh ? "输出" : translate("Output")}</th>
      </tr></thead>
      <tbody>{[...byPhase].map(([phase, group]) => <tr key={phase}>
        <th scope="row" className="py-0.5 text-left font-normal">{stages[phase]?.[language] ?? phase} · {group.length}</th>
        {["input", "uncached_input", "output"].map(key => <td key={key}>{column(group, key)}</td>)}
      </tr>)}</tbody>
    </table>
    <p className="text-[var(--muted-foreground)]">{zh ? "输入、输出均有回执" : translate("Input and output reported")}：{reported} / {calls.length}
      {unknownCalls > 0 && ` · ${zh ? "结果未知" : translate("Unknown outcome")} ${unknownCalls}`}</p>
    <dl className="space-y-1">
      <div><dt className="font-medium">{zh ? "教学质量审核" : translate("Teaching quality review")}</dt>
        <dd>{zh ? "通过" : translate("Accepted")} {reviews.accepted} · {zh ? "需修改" : translate("Changes required")} {reviews.changes_required} · {zh ? "需补充信息" : translate("Needs input")} {reviews.needs_input}</dd>
        <dd>{zh ? "要求修改率" : translate("Revision rate")} {ratio(reviews.changes_required, decisions)}
          {reviews.missing > 0 && ` · ${zh ? "未形成结论" : translate("No recorded verdict")} ${reviews.missing}`}</dd>
      </div>
      <div><dt className="font-medium">{zh ? "工具边界" : translate("Tool boundaries")}</dt>
        <dd>{zh ? "拦截 / 已分类调用" : translate("Blocked / classified attempts")} {boundariesKnown ? ratio(denied + invalid + stale, attempts - unclassified) : "—"}</dd>
        {attempts > 0 && <dd>{zh ? "权限" : translate("Permission")} {denied} · {zh ? "参数" : translate("Arguments")} {invalid} · {zh ? "来源或版本失效" : translate("Stale source or version")} {stale} · {zh ? "未分类" : translate("Unclassified")} {unclassified}</dd>}
        {!!runStops?.length && <dd>{zh ? "因权限或版本边界停止的可见运行" : translate("Visible runs stopped at a permission or version boundary")}：{runStops.length}</dd>}
      </div>
    </dl>
    <p className="text-[var(--muted-foreground)]">{zh ? "未缓存量取供应商回执。审核和工具拦截不计为缓存命中；无人工标注，不能计算误拦率。"
      : translate("Uncached counts come from provider receipts. Reviews and tool blocks are not cache hits. False positives require labeled outcomes.")}</p>
  </div>;
}

function ContextBreakdown({ id, language, locale }: { id: string; language: 0 | 1; locale: string }) {
  const read = useCourseRead<Schema["CallSummary"]>(`/v1/call-receipts/${id}`);
  const zh = language === 0;
  if (read.error) return <p role="alert">{zh ? "读取请求明细失败。" : translate("Could not load the breakdown.")}{" "}
    <button type="button" onClick={read.reload} className="underline">{zh ? "重试" : translate("Retry")}</button>
  </p>;
  if (!read.data) return <LoadProgress label={zh ? "正在读取请求明细…" : translate("Loading breakdown…")} />;
  const context = read.data.estimated_context_tokens;
  if (!context) return <p className="text-[var(--muted-foreground)]">{zh
    ? "没有可用于估算的请求明细。" : translate("No saved request breakdown is available.")}</p>;
  const total = Object.values(context).reduce((sum, value) => sum + value, 0);
  return <>
    <p className="font-medium">{zh ? "输入构成（估算）" : translate("Input breakdown (estimated)")} · {total.toLocaleString(locale)} tokens</p>
    <dl className="space-y-1">
      {(Object.keys(sections) as (keyof Context)[]).map(key => {
        const count = context[key] ?? 0;
        return <div key={key} className="flex justify-between gap-2">
          <dt className="text-[var(--muted-foreground)]">{sections[key][language]}</dt>
          <dd className="tabular-nums">{count.toLocaleString(locale)} · {total ? Math.round(100 * count / total) : 0}%</dd>
        </div>;
      })}
    </dl>
    <p className="text-[var(--muted-foreground)]">{zh
      ? "按保存的请求内容估算，不是计费 token，也不代表各项缓存命中量。"
      : translate("Estimated from the saved request, not billed tokens or cache hits per section.")}</p>
  </>;
}

export function CourseCallDetails({ calls, runStops }: { calls: readonly Call[]; runStops?: readonly string[] }) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const language = zh ? 0 : 1;
  const number = (value?: number | null) => value == null ? "—" : value.toLocaleString(i18n.language);
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  return (
    <div className="mt-3 border-t border-[var(--border)] pt-2">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}
        className="flex w-full items-center justify-between gap-2 rounded py-1 text-left font-medium">
        {zh ? `模型调用明细（${calls.length} 次）` : translate("Model calls ({{count}})", { count: calls.length })}
        <ChevronDown size={13} className={expanded ? "rotate-180" : ""} />
      </button>
      {expanded && <><CourseOutcomes calls={calls} runStops={runStops} language={language} locale={i18n.language} />
        <ol className="mt-1 divide-y divide-[var(--border)]">
        {calls.map((call, index) => {
          const open = selected === call.call_id;
          return <li key={call.call_id}>
            <button type="button" aria-expanded={open} onClick={() => setSelected(open ? null : call.call_id)}
              className="dt-divided-entry flex w-full items-baseline justify-between gap-2 rounded px-1.5 py-2 text-left text-[11px]">
              <span className="dt-entry-highlight">{index + 1}. {stages[call.phase ?? call.stage]?.[language] ?? call.phase ?? call.stage}</span>
              <span className="text-[var(--muted-foreground)]">
                {zh ? "输入" : translate("Input")} {number(call.tokens.input)} <ChevronDown size={11} className={`inline ${open ? "rotate-180" : ""}`} />
              </span>
            </button>
            {open && <div className="space-y-2 pb-3 text-[11px]">
              <p className="font-medium">{zh ? "供应商回执" : translate("Provider receipt")}</p>
              <dl className="space-y-1">
                {([[zh ? "输入" : translate("Input"), "input"], [zh ? "输出" : translate("Output"), "output"],
                  [zh ? "缓存读取" : translate("Cache read"), "cached_input"],
                  [zh ? "未缓存输入" : translate("Uncached input"), "uncached_input"]] as const).map(([label, key]) =>
                  <div key={key} className="flex justify-between gap-2">
                    <dt className="text-[var(--muted-foreground)]">{label}</dt>
                    <dd className="tabular-nums">{number(call.tokens[key])}</dd>
                  </div>)}
              </dl>
              {call.status === "unknown" && <p>{zh ? "调用结果未知" : translate("Call outcome unknown")}</p>}
              {call.status === "failed_known" && <p>{zh ? "调用失败" : translate("Call failed")}</p>}
              {call.status === "dispatching" && <p>{zh ? "正在等待回执" : translate("Awaiting receipt")}</p>}
              {call.review_verdict && <p>{zh ? "已记录审核结论" : translate("Recorded review verdict")}：{verdictLabel[call.review_verdict][language]}</p>}
              <ContextBreakdown id={call.call_id} language={language} locale={i18n.language} />
            </div>}
          </li>;
        })}
      </ol></>}
    </div>
  );
}
