import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RouteTimeline } from "@/leornian/RouteTimeline";
import { CoursePortfolio, type PortfolioSession } from "@/leornian/CoursePortfolio";
import { PortfolioReview } from "@/leornian/PortfolioReview";
import type { CourseOutline } from "@/leornian/study-contract";
import zh from "@/locales/zh/programming.json";
import en from "@/locales/en/programming.json";

vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "home" }));
vi.mock("@/leornian/course-host", () => ({ connectLearner: async () => "learner", courseHost: () => ({}) }));
afterEach(() => { vi.unstubAllGlobals(); });

const outline: CourseOutline = {
  revisionId: "r1", revision: 1, confirmed: true, currentNode: "two", request: "我会 for 循环",
  points: [
    { id: "one", name: "筛选", status: "mastered" },
    { id: "two", name: "统计", status: "learning" },
  ],
  document: {
    title: "温度记录", summary: "整理温度日报", assumptions: ["使用示例数据"],
    nodes: [
      { key: "one", title: "筛选", objective: "筛选低温", estimated_minutes: 20, prerequisite_keys: [], source_refs: [] },
      { key: "two", title: "统计", objective: "计算平均值", estimated_minutes: 45, prerequisite_keys: ["one"],
        source_refs: [], material_plan: { topics: ["列表求和"] } },
    ],
  },
};

it("keeps the overview visible and lets the learner inspect requirements and nodes without navigating", () => {
  render(<RouteTimeline outline={outline} labels={zh.routeOutline} />);
  expect(screen.getByText("整理温度日报")).toBeVisible();
  expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "1");
  expect(screen.getByText("我会 for 循环")).not.toBeVisible();
  fireEvent.click(screen.getByText("学习要求"));
  expect(screen.getByText("我会 for 循环")).toBeVisible();
  expect(screen.getByText("2 个节点 · 预计 1 小时 5 分钟")).toBeVisible();
  expect(screen.getByText("计算平均值")).not.toBeVisible();
  fireEvent.click(screen.getByText("统计"));
  expect(screen.getByText("列表求和")).toBeVisible();
  fireEvent.click(screen.getAllByRole("listitem")[0].querySelector("summary")!);
  expect(screen.getByText("筛选低温")).toBeVisible();
  expect(screen.getAllByRole("listitem")[1]).toHaveAttribute("aria-current", "step");
  expect(screen.queryByRole("link")).toBeNull();
  expect(screen.queryByText("课程作品")).toBeNull();
  expect(screen.queryByText("学习记录")).toBeNull();
  expect(screen.queryByText("本节点的 AI 帮助")).toBeNull();
  expect(screen.queryByText("我的复盘")).toBeNull();
});

it("does not carry assessment results or the current step into a draft", () => {
  render(<RouteTimeline outline={{ ...outline, planId: "draft", confirmed: false }} labels={zh.routeOutline} />);
  expect(screen.getByText(/待确认/)).toBeVisible();
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.queryByText("当前节点")).toBeNull();
  expect(screen.queryByText("考核通过")).toBeNull();
  expect(screen.queryByText("学习记录")).toBeNull();
  expect(screen.queryByText("课程作品")).toBeNull();
});

it("uses the pinned professional standard and shows related skills by name", async () => {
  const standards = [
    { id: "science.observe", version: "2", title: "另一版标准" },
    { id: "science.observe", version: "1", title: "记录观察", framework: "science", general: ["理解"],
      behavior: "区分观察与解释", criteria: "注明观察条件", evidence: "观察日志", related: ["science.test"] },
    { id: "science.test", version: "1", title: "检验假设" },
  ];
  const api = vi.fn(async () => Response.json(standards));
  vi.stubGlobal("fetch", api);
  const course: CourseOutline = { ...outline, document: { ...outline.document,
    nodes: outline.document.nodes.map(node => ({ ...node, competencies: [{
      name: "记录温度", depth: 2, priority: "core", responsibility: "independent", evidence: "温度表",
      definition_id: "science.observe", definition_version: "1",
    }] })),
  } };
  render(<RouteTimeline outline={course} labels={en.routeOutline} />);
  expect(api).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Discipline skills and standards"));
  fireEvent.click(await screen.findByText("记录观察"));
  expect(screen.getByText("注明观察条件")).toBeVisible();
  expect(screen.getByText("检验假设")).toBeVisible();
  expect(screen.queryByText("另一版标准")).toBeNull();
  expect(api).toHaveBeenCalledOnce();
});

it("continues one work across steps and reviews only the explicitly submitted saved version", async () => {
  const path = "/leornian/v1/plans/plan/portfolio";
  const versionPath = "/leornian/v1/portfolio/versions";
  const versions: { id: string; version: number; node_key: string; content: string }[] = [];
  const posts: { url: string; body: Record<string, unknown> }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === path) return Response.json({ plan_id: "plan", plan_revision: 1, versions });
    if (init.method === "POST") {
      expect(new Headers(init.headers).get("Idempotency-Key")).toBeTruthy();
      const body = JSON.parse(String(init.body));
      posts.push({ url, body });
      if (url === `${path}/versions`) {
        const version = versions.length + 1;
        versions.unshift({ ...body, version, id: `v${version}`, created_at: "2026-12-18T01:00:00Z" });
        return Response.json(versions[0]);
      }
      return Response.json({ version_id: "v2", level: "course", status: "revision_needed",
        summary: "需要补全观察条件", next_step: "补充测量记录", checks: [{
          node_key: "two", competency: "数据处理", criterion: "记录单位", verdict: "revise",
          evidence: "只写了数值", feedback: "标出温标",
        }] }, { status: 202 });
    }
    if (url.includes("/review?")) return Response.json(null);
    return Response.json(versions.find(version => url === `${versionPath}/${version.id}`));
  }));
  const session: PortfolioSession = {};
  const page = <CoursePortfolio planId="plan" outline={outline} labels={zh.routeOutline.portfolio} session={session} />;
  const mounted = render(page);
  fireEvent.click(await screen.findByText("创建作品"));
  const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  change("本次节点", "one");
  change("作品名称", "分析日志");
  change("作品正文", "第一次筛选");
  fireEvent.click(screen.getByText("附注与来源"));
  change("版本说明", "核对公式");
  mounted.unmount();
  render(page);
  expect(screen.getByLabelText("作品正文")).toHaveValue("第一次筛选");
  expect(screen.getByLabelText("版本说明")).toHaveValue("核对公式");
  fireEvent.click(screen.getByText("保存新版本"));
  fireEvent.click(await screen.findByText("继续修改"));
  expect(screen.getByLabelText("作品正文")).toHaveValue("第一次筛选");
  expect(screen.getByLabelText("版本说明")).toHaveValue("");
  change("作品正文", "加入统计");
  fireEvent.click(screen.getByText("保存新版本"));
  await screen.findByText("提交 AI 评阅");
  expect(screen.getByText(/附注.*可能产生费用.*版本号和改进建议/)).toBeVisible();
  expect(posts).toHaveLength(2);
  expect(posts[0].body).toMatchObject({ node_key: "one", parent_version_id: null, decisions: "核对公式" });
  expect(posts[1].body).toMatchObject({ node_key: "two", parent_version_id: "v1", decisions: "" });
  change("对比版本", "v1");
  expect(await screen.findByText("第一次筛选")).toBeVisible();
  expect(screen.getByText("加入统计")).toBeVisible();
  change("评阅范围", "course");
  fireEvent.click(await screen.findByText("提交 AI 评阅"));
  expect(await screen.findByText("反馈 · 标出温标")).toBeVisible();
  expect(screen.getByText("依据 · 只写了数值")).toBeVisible();
  expect(posts[2]).toEqual({ url: `${versionPath}/v2/review`, body: { level: "course" } });
  change("作品版本", "v1");
  expect(await screen.findByText("此版本暂无该范围的评阅记录。")).toBeVisible();
  expect(screen.queryByText("提交 AI 评阅")).toBeNull();
  fireEvent.click(screen.getByText("以此版本修改"));
  change("作品正文", "重新筛选");
  fireEvent.click(screen.getByText("保存新版本"));
  expect(await screen.findByText("重新筛选", { selector: "p" })).toBeVisible();
  expect(posts[3].body).toMatchObject({ parent_version_id: "v2", reused_version_id: "v1" });
});

it("recovers an uncertain review by reading its receipt without a second submission", async () => {
  const api = vi.fn()
    .mockResolvedValueOnce(Response.json(null))
    .mockRejectedValueOnce(new Error("connection lost"))
    .mockResolvedValueOnce(Response.json({ status: "blocked_unknown", checks: [], error_code: "PROVIDER_UNKNOWN" }));
  vi.stubGlobal("fetch", api);
  render(<PortfolioReview versionId="saved" latest outline={outline} labels={zh.routeOutline.portfolio} />);
  fireEvent.click(await screen.findByText("提交 AI 评阅"));
  fireEvent.click(await screen.findByText("重新读取"));
  expect(await screen.findByText("调用结果待核对")).toBeVisible();
  expect(screen.queryByText("提交 AI 评阅")).toBeNull();
  expect(api.mock.calls.map(([, init]) => init.method ?? "GET")).toEqual(["GET", "POST", "GET"]);
});

it("shows the outcome, scope and learner decisions for a humanities route without a project", () => {
  const photo: CourseOutline = {
    ...outline, currentNode: "photo", points: [{ id: "photo", name: "辨明题记", status: "learning" }],
    document: {
      title: "老照片", summary: "读懂一张照片", assumptions: [],
      curriculum: {
        contract: "route-curriculum.v2", basis: "model_knowledge", technologies: [], texts: [],
        learning_design: {
          outcome: "区分拍摄时间和题写时间", framework: "humanities",
          mode: "exploration", supporting_frameworks: ["concept"],
        },
      },
      nodes: [{
        key: "photo", title: "辨明题记", objective: "解释题记来源", estimated_minutes: 10,
        prerequisite_keys: [], source_refs: [],
        competencies: [{
          name: "识别材料中的推断", depth: 3, priority: "core",
          evidence: "解释日期可能指什么", responsibility: "independent",
        }],
      }],
    },
  };
  render(<RouteTimeline outline={photo} labels={zh.routeOutline} />);
  expect(screen.getByText("区分拍摄时间和题写时间")).toBeVisible();
  expect(screen.queryByRole("progressbar")).toBeNull();
  fireEvent.click(screen.getByText("学习要求"));
  expect(screen.getByText("人文研究")).toBeVisible();
  expect(screen.getByText("概念理解")).toBeVisible();
  expect(screen.queryByText("贯穿项目")).toBeNull();
  expect(screen.queryByText("技术版本")).toBeNull();
  fireEvent.click(screen.getByText("辨明题记"));
  expect(screen.getByText("核心能力 · 独立判断")).toBeVisible();
  expect(screen.getByText("自己完成关键步骤")).toBeVisible();
  expect(screen.getByText("解释日期可能指什么")).toBeVisible();
});

it("shows engineering source as text and preserves the draft through a version conflict", async () => {
  const course: CourseOutline = { ...outline, document: { ...outline.document,
    nodes: outline.document.nodes.map(node => ({ ...node, framework: "engineering" })),
  } };
  const api = vi.fn().mockResolvedValueOnce(Response.json({ plan_id: "plan", plan_revision: 1, versions: [] }))
    .mockResolvedValueOnce(new Response(null, { status: 409 }));
  vi.stubGlobal("fetch", api);
  render(<CoursePortfolio planId="plan" outline={course} labels={zh.routeOutline.portfolio} session={{}} />);
  fireEvent.click(await screen.findByText("创建作品"));
  const code = "<h1>今日待办</h1>";
  fireEvent.change(screen.getByLabelText("作品名称"), { target: { value: "待办页面" } });
  fireEvent.change(screen.getByLabelText("作品正文"), { target: { value: code } });
  fireEvent.click(screen.getByText("预览"));
  expect(screen.getByText(code, { selector: "code" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "今日待办" })).toBeNull();
  fireEvent.click(screen.getByText("编辑"));
  fireEvent.click(screen.getByText("保存新版本"));
  expect(await screen.findByRole("alert")).toHaveTextContent("版本已更新");
  expect(screen.getByLabelText("作品正文")).toHaveValue(code);
  expect(screen.getByText("保存新版本").closest("button")).toBeDisabled();
  expect(api).toHaveBeenCalledTimes(2);
});
