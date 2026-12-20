import type { ContextBudget } from "@/components/chat/home/ContextBudgetChip";
import type { LLMOption } from "@/lib/llm-options";

export function formatContextTokens(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0";
  if (value >= 1_000_000) return `${Math.round(value / 10_000) / 100}M`;
  if (value >= 1_000) return `${Math.round(value / 100) / 10}k`;
  return String(Math.round(value));
}

/** The last request owns the usage breakdown. The selected catalog entry owns the capacity. */
export function composerContext(measured: ContextBudget, option?: LLMOption | null) {
  const capacity = option?.context_window;
  const changedModel = !!option && option.model !== measured.model;
  if (!option || !capacity || !Number.isFinite(capacity) || capacity <= 0) {
    return { budget: measured, previousOnly: changedModel, recalculated: false };
  }

  const recalculated = changedModel || capacity !== measured.window || !!measured.window_estimated;
  const budget = {
    ...measured,
    window: capacity,
    window_estimated: false,
    free_tokens: Math.max(0, capacity - measured.used_tokens),
    model: option.model,
    reasoning_effort: changedModel ? undefined : measured.reasoning_effort,
  };
  return { budget, previousOnly: false, recalculated };
}
