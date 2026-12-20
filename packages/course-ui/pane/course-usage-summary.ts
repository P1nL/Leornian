import type { UsageSummary } from "@/features/chat/messages/usage-summary";
import type { ReplyUsage } from "@/features/chat/messages/CourseCallDetails";
import type { components } from "@leornian/api-contracts";

type Call = components["schemas"]["CourseCallUsage"];
type Run = Pick<components["schemas"]["Run"], "id" | "turn_id" | "created_at" | "error_code">;
const boundaryStops = new Set(["unauthorized", "stale_version", "source_not_current", "tool_not_allowed"]);

export async function readCourseCallPages(read: (before?: string) => Promise<Call[]>) {
  const calls: Call[] = [];
  let before: string | undefined;
  for (;;) {
    const page = await read(before);
    calls.push(...page);
    if (page.length < 100) return { calls, complete: true };
    const oldest = page[page.length - 1];
    if (!oldest.turn_id) return { calls, complete: false };
    before = oldest.call_id;
  }
}

export function courseUsageByTurn({ calls, complete }: { calls: Call[]; complete: boolean }, runs: Run[]) {
  const byRun = new Map(runs.map(run => [run.id, run]));
  const groups = new Map<string, { started: string; run: string; calls: Call[]; stops: string[] }>();
  const cutoff = !complete && calls.at(-1)?.run_id;
  let fullHistory = complete;
  for (const call of [...calls].reverse()) {
    if (["prepared", "not_sent"].includes(call.status) || call.run_id === cutoff) continue;
    const run = byRun.get(call.run_id);
    const turn = call.turn_id ?? run?.turn_id;
    const started = call.run_created_at ?? run?.created_at;
    if (!turn || !started) {
      fullHistory = false;
      continue;
    }
    const group = groups.get(turn) ?? { started, run: call.run_id, calls: [], stops: [] };
    group.calls.push(call);
    groups.set(turn, group);
  }
  for (const run of runs) {
    if (!run.error_code || !boundaryStops.has(run.error_code) || run.id === cutoff) continue;
    const group = groups.get(run.turn_id) ?? { started: run.created_at, run: run.id, calls: [], stops: [] };
    group.stops.push(run.error_code);
    groups.set(run.turn_id, group);
  }
  const usage = new Map<string, ReplyUsage>();
  const history: Call[] = [];
  const stops: string[] = [];
  const measured = (courseCalls: Call[], runStops: string[]) => ({ ...summarizeCourseUsage(courseCalls), courseCalls, runStops });
  for (const [turn, group] of [...groups].sort(([, first], [, second]) =>
    Date.parse(first.started) - Date.parse(second.started) || first.started.localeCompare(second.started)
    || first.run.localeCompare(second.run))) {
    const end = history.push(...group.calls);
    const stopEnd = stops.push(...group.stops);
    usage.set(turn, { turn: measured(group.calls, group.stops),
      session: fullHistory ? () => measured(history.slice(0, end), stops.slice(0, stopEnd)) : undefined });
  }
  return usage;
}

export function summarizeCourseUsage(calls: Call[]): (UsageSummary & { courseUncachedInput?: number }) | undefined {
  if (!calls.length) return;
  const sum = (read: (call: Call) => number | null | undefined) => {
    let total = 0;
    for (const call of calls) {
      const value = read(call);
      if (value == null) return undefined;
      total += value;
    }
    return total;
  };
  const total = sum(call => call.tokens.total ?? call.estimated_total);
  const input = sum(call => call.tokens.input);
  const cacheRead = ({ tokens }: Call) => tokens.cached_input <= tokens.input &&
    (tokens.uncached_input == null || tokens.cached_input + tokens.uncached_input === tokens.input ||
      tokens.cached_input + tokens.uncached_input + tokens.cache_write === tokens.input)
    ? tokens.cached_input : undefined;
  const cached = sum(cacheRead);
  const knownCache = cached != null && input != null;
  let reasoning: number | undefined, written: number | undefined, writeCalls = 0;
  let ttft = 0, ttftCalls = 0, generation = 0, timedTokens = 0;
  for (const { timing, tokens } of calls) {
    if (tokens.reasoning != null) reasoning = (reasoning ?? 0) + tokens.reasoning;
    if (tokens.cache_write != null) {
      written = (written ?? 0) + tokens.cache_write;
      writeCalls++;
    }
    if (timing?.ttft_seconds != null) {
      ttft += timing.ttft_seconds;
      ttftCalls++;
    }
    if (timing?.generation_seconds && tokens.output != null) {
      generation += timing.generation_seconds;
      timedTokens += tokens.output;
    }
  }
  return {
    total_tokens: total,
    courseUncachedInput: sum(({ tokens }) => tokens.uncached_input != null &&
      (tokens.input == null || tokens.uncached_input <= tokens.input) ? tokens.uncached_input : undefined),
    total_calls: calls.length,
    prompt_tokens: input,
    completion_tokens: sum(call => call.tokens.output),
    reasoning_tokens: reasoning,
    cache_reported_calls: knownCache ? calls.length : undefined,
    cache_input_tokens: knownCache ? input : undefined,
    cache_read_input_tokens: knownCache ? cached : undefined,
    cache_hit_rate: knownCache && input > 0 ? cached / input : null,
    cache_write_reported_calls: writeCalls,
    cache_creation_input_tokens: written,
    duration_seconds: sum(call => call.timing?.duration_seconds),
    ttft_seconds: ttftCalls ? ttft / ttftCalls : null,
    ttft_calls: ttftCalls,
    generation_seconds: generation || null,
    timed_completion_tokens: timedTokens,
    tokens_per_second: generation ? timedTokens / generation : null,
  };
}
