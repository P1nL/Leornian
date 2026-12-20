import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import SettingsLearningProgress from "@/leornian/SettingsLearningProgress";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key, i18n: { language: "zh" } }) }));
vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "home" }));
vi.mock("@/leornian/Programming", () => ({ Frame: () => null }));
vi.mock("@/leornian/course-host", () => ({ connectLearner: async () => "learner", courseHost: () => ({}) }));
vi.mock("@/lib/learning-records-api", () => ({
  listLearningRecords: async () => ({ progress: [{ material_id: "book", furthest_percentage: 42 }], activities: [] }),
}));
vi.mock("@/lib/reading-workspace-api", () => ({
  listReadingLibraryMaterials: async () => ({ materials: [{ material_id: "book", title: "数据手册" }] }),
}));
afterEach(() => { vi.unstubAllGlobals(); });

const course = {
  plan_id: "plan", revision_id: "r2", revision: 2, confirmed: true, title: "温度记录",
  nodes: [
    { key: "filter", title: "筛选", concept_passed_at: "2026-12-18T01:00:00Z", execution_passed_at: null },
    { key: "stats", title: "统计", concept_passed_at: null, execution_passed_at: null },
  ],
};
const courses = [
  course, { ...course, plan_id: "another", revision_id: "other", title: "数据可视化" },
  { ...course, plan_id: "draft", revision_id: "draft-r1", title: "课程草稿", confirmed: false },
];
const record = {
  acceptance: {
    status: "pending",
    criteria: [{
      node_key: "filter", competency: "筛选条件", verification: "outcome", status: "met",
      criterion: "边界样本筛选正确", detail: "作品第 2 版已通过整课评阅。", receipt_id: "review",
    }],
  },
  revision_id: "r2", nodes: [
    { node_key: "filter", dimensions: [
      { dimension: "progress", summary: "已完成两次讨论", evidence: [] },
      { dimension: "independence", summary: "独立验证了边界值", evidence: [{
        source: "reflection", detail: "我检查了等于阈值的情况", occurred_at: "2026-12-17T02:00:00Z", receipt_id: "note",
      }] },
      { dimension: "collaboration", summary: "获得过提示", evidence: [] },
      { dimension: "outcome", summary: "已完成汇总", evidence: [{
        source: "portfolio", detail: "已保存第 2 版", occurred_at: "2026-12-18T02:00:00Z", receipt_id: "work",
      }] },
    ], prior_evidence: [{
      course: "此前的实践", revision: 3, node: "读懂表格", competency: "汇总", dimension: "concept",
      status: "needs_recheck", detail: "来源版本已更新", occurred_at: "2026-11-01T03:00:00Z", receipt_id: "prior",
    }] },
    { node_key: "stats", dimensions: [{ dimension: "progress", summary: "", evidence: [] }], prior_evidence: [] },
  ],
};

async function expandCourse(title: string) {
  const summary = await screen.findByText(title, { selector: "summary" });
  fireEvent.click(summary);
  return within(summary.closest("details")!);
}

it("reads just the chosen course and switches steps without editing the historical record", async () => {
  const api = vi.fn(async (url: string, _init: RequestInit) =>
    Response.json(url === "/leornian/v1/course-progress" ? courses : record));
  vi.stubGlobal("fetch", api);
  render(<SettingsLearningProgress />);
  expect(await screen.findByText("数据手册")).toBeVisible();
  const draft = await expandCourse("课程草稿");
  expect(draft.queryByText("学习记录")).toBeNull();
  const view = await expandCourse("温度记录");
  expect(view.getByText("概念考核：已通过")).toBeVisible();
  expect(api).toHaveBeenCalledOnce();
  fireEvent.click(view.getByRole("button", { name: "学习记录" }));
  expect(await view.findByText("已完成两次讨论")).toBeVisible();
  fireEvent.click(view.getByText("课程目标验收 · 待验证"));
  expect(view.getByText("筛选条件 · 已通过")).toBeVisible();
  expect(view.getByText("筛选 · 整课作品评阅")).toBeVisible();
  expect(view.getByText("边界样本筛选正确")).toBeVisible();
  expect(view.getByText("获得过提示")).toBeVisible();
  fireEvent.click(view.getByText("独立验证了边界值"));
  expect(view.getByText("我检查了等于阈值的情况")).toBeVisible();
  expect(view.getByText(/学员自述 ·/)).toBeVisible();
  fireEvent.click(view.getByText("已完成汇总"));
  expect(view.getByText(/作品版本 ·/)).toBeVisible();
  fireEvent.click(view.getByText("相关课程记录"));
  expect(view.getByText("概念考核 · 待复核")).toBeVisible();
  expect(view.getByText("此前的实践 · 路线 v3 · 读懂表格")).toBeVisible();
  expect(view.queryByRole("textbox")).toBeNull();
  expect(view.getAllByRole("combobox")).toHaveLength(1);
  fireEvent.change(view.getByRole("combobox", { name: "查看节点" }), { target: { value: "stats" } });
  expect(view.getByText("尚无可核对的记录")).toBeVisible();
  expect(view.queryByText("相关课程记录")).toBeNull();
  expect(api.mock.calls.map(([url, init]) => [url, init.method ?? "GET"])).toEqual([
    ["/leornian/v1/course-progress", "GET"], ["/leornian/v1/plan-revisions/r2/learning-profile", "GET"],
  ]);
});

it("keeps mismatched revision evidence hidden and retries only the selected course", async () => {
  const api = vi.fn()
    .mockResolvedValueOnce(Response.json(courses))
    .mockResolvedValueOnce(Response.json({ ...record, revision_id: "another" }))
    .mockResolvedValueOnce(Response.json(record));
  vi.stubGlobal("fetch", api);
  render(<SettingsLearningProgress />);
  const view = await expandCourse("温度记录");
  fireEvent.click(view.getByRole("button", { name: "学习记录" }));
  expect(await view.findByRole("alert")).toBeVisible();
  expect(view.queryByText("已完成两次讨论")).toBeNull();
  expect(view.queryByText("课程目标验收 · 待验证")).toBeNull();
  fireEvent.click(view.getByText("重新读取"));
  expect(await view.findByText("已完成两次讨论")).toBeVisible();
  expect(api.mock.calls[2][0]).toBe("/leornian/v1/plan-revisions/r2/learning-profile");
});
