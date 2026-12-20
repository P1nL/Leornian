import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CourseMemoryPanel } from "@/leornian/CourseSettings";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ i18n: { language: "zh" } }) }));
vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "home" }));
vi.mock("@/leornian/Programming", () => ({ Frame: ({ view }: { view: string }) => <div>{view}</div> }));
vi.mock("@/leornian/course-host", () => ({ connectLearner: async () => "learner", courseHost: () => ({}) }));
afterEach(() => { vi.unstubAllGlobals(); });

const route = { plan_id: "course", revision_id: "rev", title: "概率", revision: 2, confirmed: true,
  nodes: [{ key: "stats", title: "频率" }] };
const routes = [route, { ...route, plan_id: "other", revision_id: "other-rev", title: "地理" },
  { ...route, plan_id: "draft", revision_id: "draft-rev", title: "草稿", confirmed: false }];
const endpoint = "/leornian/v1/plans/course/handbook";
const entry = {
  id: "entry", node_key: null, kind: "strategy", origin: "model", text: "先从掷硬币开始",
  sources: [{ kind: "feedback", node_key: "stats", detail: "想先看具体例子", ref: "source" }],
};
const handbook = { plan_id: "course", revision_id: "rev", revision: 2, enabled: true, version: 3,
  entries: [entry], status: "ready", error_code: null, updated_at: null };

async function openBook() {
  render(<CourseMemoryPanel />);
  const select = await screen.findByRole("combobox", { name: "选择学习路线" });
  expect(within(select).queryByText(/草稿/)).toBeNull();
  expect(screen.getByText("memory")).toBeVisible();
  fireEvent.change(select, { target: { value: "course" } });
  await screen.findByText(entry.text);
  return select;
}

it("reads the chosen route, shows sources and applies only explicit versioned changes", async () => {
  const api = vi.fn()
    .mockResolvedValueOnce(Response.json(routes))
    .mockResolvedValueOnce(Response.json(handbook))
    .mockResolvedValueOnce(Response.json({ ...handbook, version: 4, enabled: false }))
    .mockResolvedValueOnce(Response.json({ ...handbook, version: 5, enabled: true }))
    .mockResolvedValueOnce(Response.json({ ...handbook, version: 6, entries: [] }))
    .mockResolvedValueOnce(Response.json({ ...handbook, plan_id: "other", revision_id: "other-rev",
      entries: [{ ...entry, text: "从地图出发", node_key: "stats" }], status: "unknown" }));
  vi.stubGlobal("fetch", api);
  const select = await openBook();
  expect(api.mock.calls.map(([url]) => url)).toEqual(["/leornian/v1/course-progress", endpoint]);
  expect(screen.getByText(/教学策略 · 整条路线/)).toBeVisible();
  fireEvent.click(screen.getByText("依据与来源"));
  expect(screen.getByText("想先看具体例子")).toBeVisible();
  expect(screen.getByText("反馈 · 频率 · source")).toBeVisible();
  expect(screen.getByText(/可能产生费用/)).toBeVisible();
  fireEvent.click(screen.getByText("停用自动整理"));
  fireEvent.click(await screen.findByText("启用自动整理"));
  await screen.findByText("已启用自动整理。");
  fireEvent.click(screen.getByText("移除"));
  expect(api).toHaveBeenCalledTimes(4);
  fireEvent.click(screen.getByText("确认移除"));
  expect(await screen.findByText("这条路线还没有手册记录。")).toBeVisible();
  const writes = api.mock.calls.slice(2);
  expect(writes.map(([url, init]) => [url, init.method, JSON.parse(init.body)])).toEqual([
    [endpoint, "PUT", { revision_id: "rev", expected_version: 3, action: "disable" }],
    [endpoint, "PUT", { revision_id: "rev", expected_version: 4, action: "enable" }],
    [endpoint, "PUT", { revision_id: "rev", expected_version: 5, action: "remove", entry_id: "entry" }],
  ]);
  for (const [, init] of writes) expect(new Headers(init.headers).get("Idempotency-Key")).toBeTruthy();
  fireEvent.change(select, { target: { value: "other" } });
  expect(await screen.findByText("从地图出发")).toBeVisible();
  expect(screen.getByText("整理结果待核对")).toBeVisible();
  expect(api.mock.calls[5][0]).toBe("/leornian/v1/plans/other/handbook");
});

it("retains a draft after a conflict and a failed reload, then uses the new version only on explicit save", async () => {
  const api = vi.fn()
    .mockResolvedValueOnce(Response.json(routes))
    .mockResolvedValueOnce(Response.json(handbook))
    .mockResolvedValueOnce(Response.json({}, { status: 409 }))
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce(Response.json({ ...handbook, version: 7, entries: [{ ...entry, text: "别人更新的策略" }] }))
    .mockResolvedValueOnce(Response.json({ ...handbook, version: 8, entries: [{ ...entry, text: "先举反例", origin: "learner" }] }));
  vi.stubGlobal("fetch", api);
  const select = await openBook();
  fireEvent.click(screen.getByText("纠正"));
  expect(select).toBeDisabled();
  fireEvent.change(screen.getByLabelText("纠正内容"), { target: { value: "先举反例" } });
  fireEvent.click(screen.getByText("保存纠正"));
  fireEvent.click(await screen.findByText("重新读取"));
  await screen.findByText(/暂时无法读取导师手册/);
  expect(screen.getByLabelText("纠正内容")).toHaveValue("先举反例");
  expect(screen.getByText("保存纠正")).toBeDisabled();
  fireEvent.click(screen.getByText("重新读取"));
  expect(await screen.findByText("别人更新的策略")).toBeVisible();
  expect(screen.getByLabelText("纠正内容")).toHaveValue("先举反例");
  expect(api).toHaveBeenCalledTimes(5);
  fireEvent.click(screen.getByText("保存纠正"));
  expect(await screen.findByText(/学员纠正/)).toBeVisible();
  expect(select).toBeEnabled();
  expect(JSON.parse(api.mock.calls[5][1].body)).toEqual({
    revision_id: "rev", expected_version: 7, action: "correct", entry_id: "entry", text: "先举反例",
  });
});
