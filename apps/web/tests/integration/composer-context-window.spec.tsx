import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import StandaloneComposer from "@/components/chat/home/StandaloneComposer";
import ContextBudgetChip, { type ContextBudget } from "@/components/chat/home/ContextBudgetChip";
import { initI18n } from "@/i18n/init";
import { invalidateLLMOptionsCache, listLLMOptions, type LLMOption } from "@/lib/llm-options";

initI18n("en");
vi.mock("@/lib/llm-options", async original => ({
  ...await original<typeof import("@/lib/llm-options")>(),
  listLLMOptions: vi.fn(),
}));
vi.mock("@/lib/workspace-drafts", () => ({
  currentWorkspaceDraftLocation: () => ({ workspaceId: "", pathname: "/chat" }),
  readWorkspaceDraft: async () => null,
  saveWorkspaceDraft: async () => undefined,
}));
vi.mock("@/features/knowledge/api/catalog", async original => ({
  ...await original<typeof import("@/features/knowledge/api/catalog")>(),
  listKnowledgeBases: async () => [],
}));
vi.mock("@/lib/api", async original => ({
  ...await original<typeof import("@/lib/api")>(),
  apiFetch: async () => Response.json({}),
}));

const selected = { profile_id: "custom", model_id: "sol" };
const sol: LLMOption = {
  ...selected, model: "gpt-6.1-sol", model_name: "Sol", provider: "custom", profile_name: "Custom",
  context_window: 1_050_000, is_active_default: true,
};
const lastRequest: ContextBudget = Object.freeze({
  model: sol.model, window: 1_050_000, used_tokens: 8300, free_tokens: 1_041_700,
  segments: [{ key: "messages", tokens: 8300 }],
});

it("follows a changed workspace default until the learner selects a model", async () => {
  const next = { ...sol, profile_id: "second", profile_name: "Second", context_window: 512_000 };
  const list = vi.mocked(listLLMOptions);
  list.mockResolvedValue({ active: selected, options: [sol, { ...next, is_active_default: false }] });
  await act(async () => {
    render(<StandaloneComposer hasMessages isStreaming={false} onSubmit={vi.fn()} onCancelStreaming={vi.fn()}
      contextBudget={lastRequest} />);
  });
  const refresh = async () => {
    await act(async () => {
      invalidateLLMOptionsCache();
      window.dispatchEvent(new Event("leornian:catalog-saved"));
    });
  };
  expect(screen.getByRole("button", { name: "Context window: 1% used" })).toBeVisible();
  list.mockResolvedValue({
    active: { profile_id: next.profile_id, model_id: next.model_id },
    options: [{ ...sol, is_active_default: false }, next],
  });
  await refresh();
  expect(screen.getByRole("button", { name: "Context window: 2% used" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Select model" }));
  fireEvent.click(screen.getByRole("button", { name: "Sol | Custom" }));
  await refresh();
  expect(screen.getByRole("button", { name: "Context window: 1% used" })).toBeVisible();
});

it("updates an open breakdown and the picker after saving a matching profile without sending a turn", async () => {
  const other = { ...sol, profile_id: "other", profile_name: "Other", is_active_default: false };
  const list = vi.mocked(listLLMOptions);
  list.mockResolvedValue({ active: selected, options: [other, sol] });
  const send = vi.fn();
  await act(async () => {
    render(<StandaloneComposer hasMessages isStreaming={false} onSubmit={send} onCancelStreaming={vi.fn()}
      contextBudget={lastRequest} />);
  });
  fireEvent.click(screen.getByRole("button", { name: "Context window: 1% used" }));
  const panel = within(screen.getByRole("dialog", { name: "Context window" }));
  expect(panel.getByText("8.3k / 1.05M (1%)")).toBeVisible();

  list.mockResolvedValue({ active: selected, options: [other, { ...sol, context_window: 512_000 }] });
  await act(async () => {
    invalidateLLMOptionsCache();
    window.dispatchEvent(new Event("leornian:catalog-saved"));
  });
  expect(panel.getByText("8.3k / 512k (2%)")).toBeVisible();
  expect(panel.getByText("503.7k")).toBeVisible();
  expect(panel.getByText("1.6%")).toBeVisible();
  expect(panel.getByText(/last request/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Context window: 2% used" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Select model" }));
  expect(within(screen.getByRole("button", { name: "Sol | Custom" })).getByText("512k ctx")).toBeVisible();
  expect(within(screen.getByRole("button", { name: "Sol | Other" })).getByText("1.05M ctx")).toBeVisible();
  expect(send).not.toHaveBeenCalled();
});

it("retains the original usage after switching models and treats unknown capacities as historical", () => {
  const next = { ...sol, model: "other-model", context_window: 8_000 };
  const original = { ...lastRequest, reasoning_effort: "high" };
  const view = render(<ContextBudgetChip budget={original} option={next} />);
  fireEvent.click(screen.getByRole("button", { name: /Context window:/ }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText("other-model")).toBeVisible();
  expect(panel.getByText("8.3k / 8k (104%)")).toBeVisible();
  expect(panel.getByText("0")).toBeVisible();
  expect(panel.queryByText(/high/)).toBeNull();

  view.rerender(<ContextBudgetChip budget={original} option={{ ...next, context_window: undefined }} />);
  expect(panel.getByText("8.3k / 1.05M (1%)")).toBeVisible();
  expect(panel.getByText(/window is unknown/)).toBeVisible();
  view.rerender(<ContextBudgetChip budget={original} option={sol} />);
  expect(panel.queryByText(/last request/)).toBeNull();
});
