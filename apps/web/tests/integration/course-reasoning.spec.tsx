import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ModelReasoningFields, modelEfforts } from "@/components/settings/ModelReasoningFields";
import { supportedReasoningEffortValues } from "@/lib/reasoning-effort";
import { initI18n } from "@/i18n/init";

initI18n("en");

it("uses the same per-model presets in settings and chat, with the channel declaration first", () => {
  const model = { id: "m", model: "gateway/gpt-6.1-sol", name: "Tutor" };
  const preset = ["low", "medium", "high", "xhigh", "max"];
  expect(modelEfforts("custom", model)).toEqual(preset);
  expect(supportedReasoningEffortValues({ ...model, provider: "custom" })).toEqual(preset);
  expect(modelEfforts("custom", model, ["none", "high"])).toEqual(["none", "high"]);
  expect(modelEfforts("custom", model, [])).toEqual([]);
  expect(supportedReasoningEffortValues({ provider: "deepseek", model: "deepseek-flash" }))
    .toEqual(["none", "low", "high", "max"]);
});

it("keeps the provider default separate from course overrides and inherited effort", () => {
  const update = vi.fn();
  const model = {
    id: "flash", name: "Flash", model: "deepseek-flash", reasoning_effort: "high",
    course_reasoning_efforts: { "delivery_review.v1": "max", "planner.v1": "none" },
  };
  const { rerender } = render(
    <ModelReasoningFields binding="deepseek" model={model} course update={update} />,
  );
  const picker = (name: string) => screen.getByRole<HTMLSelectElement>("combobox", { name });
  expect(within(picker("Reasoning effort")).getAllByRole<HTMLOptionElement>("option")
    .map(option => option.value)).toEqual(["", "none", "low", "high", "max"]);
  expect(picker("Reasoning effort").value).toBe("high");
  expect(within(picker("Reasoning effort")).getByRole("option", { name: "none (off)" })).toHaveValue("none");
  fireEvent.change(picker("Reasoning effort"), { target: { value: "none" } });
  expect(update).toHaveBeenLastCalledWith("reasoning_effort", "none");
  expect(picker("Node teaching").value).toBe("");
  expect(picker("Independent review").value).toBe("max");
  fireEvent.change(picker("Node teaching"), { target: { value: "adaptive" } });
  expect(update).toHaveBeenLastCalledWith("course_reasoning_efforts", {
    ...model.course_reasoning_efforts, "tutor.v1": "adaptive",
  });
  fireEvent.change(picker("Route planning"), { target: { value: "" } });
  expect(update).toHaveBeenLastCalledWith("course_reasoning_efforts", { "delivery_review.v1": "max" });
  fireEvent.change(picker("Node teaching"), { target: { value: "low" } });
  expect(update).toHaveBeenLastCalledWith("course_reasoning_efforts", {
    ...model.course_reasoning_efforts, "tutor.v1": "low",
  });
  for (const [label, role, effort] of [
    ["Question generation", "item_author.v1", "low"],
    ["Blind solving", "item_blind.v1", "none"],
    ["Question review (six checks)", "item_review.v1", "high"],
  ]) {
    expect(picker(label).value).toBe("");
    fireEvent.change(picker(label), { target: { value: effort } });
    expect(update).toHaveBeenLastCalledWith("course_reasoning_efforts", {
      ...model.course_reasoning_efforts, [role]: effort,
    });
  }
  fireEvent.change(picker("Reasoning effort"), { target: { value: "" } });
  expect(update).toHaveBeenLastCalledWith("reasoning_effort", "");
  rerender(<ModelReasoningFields binding="deepseek" course update={update}
    model={{ ...model, reasoning_effort: "" }} />);
  expect(picker("Reasoning effort").value).toBe("");
  rerender(<ModelReasoningFields binding="deepseek" course update={update}
    model={{ id: "flash", name: "Flash", model: "deepseek-flash" }} />);
  expect(picker("Reasoning effort").selectedOptions[0].text).toBe("Provider default");
  expect(picker("Node teaching").selectedOptions[0].text).toBe("Inherit model setting");
  rerender(<ModelReasoningFields binding="openai" course={false} update={update}
    model={{ ...model, model: "managed", codex_supported_reasoning_levels: ["high"] }} />);
  expect(screen.getAllByRole("combobox")).toHaveLength(1);
  expect(within(picker("Reasoning effort")).getAllByRole("option")).toHaveLength(2);
});

it("lets a course model without thinking controls set or clear its cache rate", () => {
  const update = vi.fn();
  const rates = { currency: "USD", input: 1, output: 4 };
  render(<ModelReasoningFields binding="custom" course update={update}
    model={{ id: "m", name: "Custom", model: "relay", course_token_rates: rates }} />);
  fireEvent.click(screen.getByText("Model pricing"));
  expect(screen.getByText("USD / 1M tokens")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "cny" } });
  expect(update).toHaveBeenLastCalledWith("course_token_rates", { ...rates, currency: "CNY" });
  fireEvent.change(screen.getByLabelText("Cache read"), { target: { value: "0.02" } });
  expect(update).toHaveBeenLastCalledWith("course_token_rates", { ...rates, read: 0.02 });
  fireEvent.change(screen.getByLabelText("Output"), { target: { value: "" } });
  expect(update).toHaveBeenLastCalledWith("course_token_rates", { currency: "USD", input: 1 });
});
