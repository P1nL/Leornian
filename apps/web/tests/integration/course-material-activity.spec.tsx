import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { MaterialActivityPanel } from "@/leornian/CourseMaterialActivity";
import CourseReplyPortals from "@/leornian/CourseReplyPortals";
import { courseCitations } from "@/leornian/CourseCitations";
import type { CourseMaterialProgress, CourseSession, MaterialReading, StudyFrame } from "@/leornian/study-contract";

initI18n("en");
it("numbers exact course references without rewriting code or merging distinct spans", () => {
  const block = "12674448-5678-4a59-aa11-e19cefff6d19";
  const label = `block ${block}，字符 61–133`;
  const full = `document ${block} 第 1 版，${label}`;
  const { content, refs } = courseCitations(`${full}；${full}；${label}；\`${label}\``);
  expect(content).toBe(`〔1〕；〔1〕；〔2〕；\`${label}\``);
  expect(refs[0]).toEqual({ document: block, revision: 1, block, start: 61, end: 133 });
  expect(refs[1].document).toBeUndefined();
});
const progress: CourseMaterialProgress = {
  demand_id: "original", status: "processing", current_documents: 1, ready_documents: 1,
  preparation: "initial", goal: null, reason_code: null, background_documents: 0, background_ready_documents: 0, last_progress_at: null,
  steps: [
    { key: "sources", status: "completed", unit: "documents", level: null, completed: 1, total: 1 },
    { key: "parsing", status: "completed", unit: "documents", level: null, completed: 1, total: 1 },
    { key: "retrieval", status: "running", unit: "checks", level: 0, completed: 2, total: 5 },
  ],
  documents: [{ title: "Iteration", phase: "retrieval", state: "validating", reason_code: null }],
};

it("opens the original task from the same trace as tools and updates both views without adding OCR or vectors", () => {
  const frame: StudyFrame = document.createElement("iframe");
  vi.spyOn(frame, "contentDocument", "get").mockReturnValue(document);
  render(<article aria-label="Historical reply" />);
  const target = screen.getByRole("article");
  const started = "2026-01-01T00:00:00Z";
  const baseStep = { started_at: started, completed_at: null, duration_ms: null, summary: "", detail: "" };
  frame.courseReplies = new Map([[target, {
    actorId: "actor", conversationId: "course", scope: "actor:history", text: "Saved reply", generating: false,
    startedAt: started, endedAt: "2026-01-01T00:00:02Z", materialDemandId: "later",
    steps: [
      { ...baseStep, id: "wait", title: "等待RAG解析", kind: "tool", status: "waiting", tool_name: "material_preparation", material_demand_id: "original" },
      { ...baseStep, id: "tool", title: "Check version", kind: "tool", status: "completed", tool_name: "version" },
    ],
  }]]);
  const listeners = new Set<(reading: MaterialReading) => void>();
  const observe: CourseSession["observeMaterial"] = vi.fn((id, listen) => {
    expect(id).toBe("original");
    listeners.add(listen);
    listen({ progress, unavailable: false });
    return () => { listeners.delete(listen); };
  });
  function Surface() {
    const [id, open] = useState("");
    return <><CourseReplyPortals frame={{ current: frame }} materials={{ actorId: "actor", conversationId: "course", observe, open }} />
      {id && <MaterialActivityPanel id={id} observe={observe} focusRequest={1} />}</>;
  }
  const view = render(<Surface />);
  expect(observe).not.toHaveBeenCalled();
  fireEvent.click(within(target).getByRole("button", { name: /^Activity/ }));
  expect(within(target).getByText("Check version")).toBeVisible();
  const row = within(target).getByRole("button", { name: /Check evidence.*2\/5 checks/ });
  fireEvent.click(row);
  const panel = within(screen.getByRole("region", { name: "Learning materials" }));
  expect(panel.getByRole("heading")).toHaveFocus();
  expect(panel.getByText(/Iteration/)).toBeVisible();
  const process = panel.getByRole("button", { name: /Process materials/ });
  fireEvent.click(process);
  expect(process).toHaveAttribute("aria-expanded", "true");
  expect(panel.queryByText("Recognize images")).toBeNull();
  expect(panel.queryByText("Generate embeddings")).toBeNull();
  act(() => listeners.forEach(notify => notify({ unavailable: false, progress: {
    ...progress, status: "ready", steps: progress.steps?.map(step => ({ ...step, status: "completed", completed: step.total })),
  } })));
  expect(panel.getByRole("status")).toHaveTextContent("Materials ready");
  expect(within(target).getByRole("button", { name: "Materials ready" })).toBeVisible();
  view.unmount();
  expect(listeners.size).toBe(0);
});

it("keeps an unknown result distinct from completion and drops it when switching tasks", () => {
  const observe: CourseSession["observeMaterial"] = (id, listen) => {
    listen(id === "original" ? { progress: { ...progress, status: "blocked_unknown" }, unavailable: false }
      : { unavailable: true });
    return () => {};
  };
  const view = render(<MaterialActivityPanel id="original" focusRequest={0} observe={observe} />);
  expect(screen.getByRole("status")).toHaveTextContent("Result unconfirmed");
  view.rerender(<MaterialActivityPanel id="different" focusRequest={1} observe={observe} />);
  expect(screen.getByRole("status")).toHaveTextContent("Progress unavailable");
  expect(screen.queryByText(/Iteration/)).toBeNull();
});

it("does not add an empty disclosure for a bound demand with no preparation work", () => {
  const frame: StudyFrame = document.createElement("iframe");
  vi.spyOn(frame, "contentDocument", "get").mockReturnValue(document);
  render(<article aria-label="No material work" />);
  const target = screen.getByRole("article");
  frame.courseReplies = new Map([[target, {
    actorId: "actor", conversationId: "course", scope: "actor:idle", text: "Saved reply", generating: false,
    startedAt: "2026-01-01T00:00:00Z", endedAt: "2026-01-01T00:00:02Z", materialDemandId: "idle",
  }]]);
  const observe: CourseSession["observeMaterial"] = (id, listen, live) => {
    expect(live).toBe(false);
    listen({ progress: { ...progress, demand_id: id, status: "idle", steps: [], documents: [] }, unavailable: false });
    return () => {};
  };
  render(<CourseReplyPortals frame={{ current: frame }} materials={{ actorId: "actor", conversationId: "course", observe, open: vi.fn() }} />);
  expect(within(target).queryByRole("button", { name: /^Activity/ })).toBeNull();
  expect(within(target).getByText("Saved reply")).toBeVisible();
});
