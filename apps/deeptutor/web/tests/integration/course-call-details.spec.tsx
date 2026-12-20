import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReplyFooter } from "@/features/chat/messages/ReplyFooter";
import { CourseCallDetails } from "@/features/chat/messages/CourseCallDetails";
import { initI18n } from "@/i18n/init";

const { read } = vi.hoisted(() => ({ read: vi.fn() }));
vi.mock("@/leornian/useCourseRead", () => ({ useCourseRead: read }));
initI18n("en");

it("shows only aggregate usage for both scopes without reading call details", () => {
  const call = { call_id: "author", run_id: "run", step: 1, stage: "tutor.v1",
    status: "result_recorded", estimated_total: null, tokens: { total: 900 },
    estimated_cost: { currency: "CNY", amount: 0.00216 } };
  const session = vi.fn(() => ({ total_tokens: 950, courseCalls: [
    call, { ...call, call_id: "other", estimated_cost: { currency: "USD", amount: 0.001 } },
    { ...call, call_id: "old", estimated_cost: null },
  ] }));
  render(<ReplyFooter usage={{ turn: { total_tokens: 900, courseCalls: [call] }, session }} />);
  fireEvent.click(screen.getByRole("button", { name: /900 tokens/ }));
  const panel = within(screen.getByRole("dialog"));
  expect(panel.getByText("900")).toBeVisible();
  expect(panel.getByText("Estimated cost · CNY")).toBeVisible();
  expect(panel.getByText("0.00216")).toBeVisible();
  expect(panel.queryByText(/Model calls/)).toBeNull();
  expect(session).not.toHaveBeenCalled();
  fireEvent.click(panel.getByRole("button", { name: "This session" }));
  expect(panel.getByText("950")).toBeVisible();
  expect(panel.getByText("Estimated cost (2/3) · CNY")).toBeVisible();
  expect(panel.getByText("Estimated cost (2/3) · USD")).toBeVisible();
  expect(panel.queryByText(/Model calls/)).toBeNull();
  expect(read).not.toHaveBeenCalled();
});

it("reads estimates only for the selected call in the standalone details component", () => {
  read.mockImplementation((path: string) => ({ data: { estimated_context_tokens:
    path.endsWith("/author") ? { materials: 40, history: 60 } : null } }));
  const author = { call_id: "author", run_id: "run", step: 1, stage: "tutor.v1",
    status: "result_recorded", estimated_total: null, tokens: { total: 900, input: 800, output: 100, cached_input: 320 } };
  const review = { ...author, call_id: "review", stage: "delivery_review.v1", status: "unknown", tokens: {} };
  const { container } = render(<CourseCallDetails calls={[author, review]} />);
  const panel = within(container);
  fireEvent.click(panel.getByRole("button", { name: "Model calls (2)" }));
  expect(read).not.toHaveBeenCalled();
  fireEvent.click(panel.getByRole("button", { name: /Teaching.*Input 800/ }));
  expect(read).toHaveBeenCalledWith("/v1/call-receipts/author");
  expect(panel.getByText("Input breakdown (estimated) · 100 tokens")).toBeVisible();
  expect(panel.getByText("40 · 40%")).toBeVisible();
  expect(read).not.toHaveBeenCalledWith("/v1/call-receipts/review");
  fireEvent.click(panel.getByRole("button", { name: /Reply review.*Input —/ }));
  expect(panel.getByText("Call outcome unknown")).toBeVisible();
  expect(panel.getByText("No saved request breakdown is available.")).toBeVisible();
});

it("separates observed reviews, tool guards and provider cost in standalone details", () => {
  read.mockReturnValue({ data: {} });
  const noTools = { attempts: 0, denied: 0, invalid_arguments: 0, stale_source: 0, unclassified: 0 };
  const author = { call_id: "a", run_id: "r", step: 1, stage: "tutor.v1", phase: "scope",
    status: "result_recorded", estimated_total: null, tokens: { input: 200, output: 10, uncached_input: 70 },
    tool_boundaries: { ...noTools, attempts: 3, denied: 1, unclassified: 1 } };
  const review = { ...author, call_id: "b", step: 2, phase: "review", stage: "delivery_review.v1",
    review_verdict: "changes_required" as const, tool_boundaries: noTools };
  const incomplete = { ...review, call_id: "c", step: 3, phase: "re_review", status: "unknown",
    review_verdict: null, tokens: {} };
  const { container } = render(<CourseCallDetails calls={[author, review, incomplete]} runStops={["stale_version"]} />);
  const panel = within(container);
  fireEvent.click(panel.getByRole("button", { name: "Model calls (3)" }));
  const stages = within(panel.getByRole("table", { name: "Tokens by stage" }));
  expect(stages.getByRole("row", { name: /Scope decision.*200.*70.*10/ })).toBeVisible();
  expect(stages.getByRole("row", { name: /Re-review.*—.*—.*—/ })).toBeVisible();
  expect(panel.getByText(/Revision rate 1 \/ 1 \(100.0%\).*No recorded verdict 1/)).toBeVisible();
  expect(panel.getByText(/Blocked \/ classified attempts 1 \/ 2 \(50.0%\)/)).toBeVisible();
  expect(panel.getByText(/Visible runs stopped.*1/)).toBeVisible();
  expect(panel.getByText(/Input and output reported.*2 \/ 3.*Unknown outcome 1/)).toBeVisible();
  fireEvent.click(panel.getByRole("button", { name: /Independent review.*Input 200/ }));
  expect(panel.getByText(/Recorded review verdict.*Changes required/)).toBeVisible();
});

it("labels the input-minus-cache-read difference without inventing a provider miss receipt", () => {
  render(<ReplyFooter usage={{ turn: { courseCalls: [], cache_input_tokens: 100,
    cache_read_input_tokens: 65, cache_reported_calls: 1, total_tokens: 111 } }} />);
  fireEvent.click(screen.getByRole("button", { name: /111 tokens/ }));
  const label = screen.getByText("Not read from cache (calculated)");
  expect(label.parentElement).toHaveTextContent("35");
});
