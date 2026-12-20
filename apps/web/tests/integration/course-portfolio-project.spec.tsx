import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoursePortfolio } from "@/leornian/CoursePortfolio";
import type { CourseOutline } from "@/leornian/study-contract";
import zh from "@/locales/zh/programming.json";

vi.mock("@/hooks/useActiveWorkspaceId", () => ({ useActiveWorkspaceId: () => "home" }));
vi.mock("@/leornian/course-host", () => ({ connectLearner: async () => "learner", courseHost: () => ({}) }));
afterEach(() => vi.unstubAllGlobals());

const course: CourseOutline = {
  revisionId: "r1", revision: 1, confirmed: true, currentNode: "net", request: "家庭账本",
  points: [{ id: "net", name: "结余", status: "learning" }],
  document: {
    title: "家庭账本", summary: "统计家庭收支", assumptions: [],
    nodes: [{ key: "net", title: "结余", objective: "收入减去支出", framework: "engineering",
      estimated_minutes: 20, prerequisite_keys: [], source_refs: [] }],
  },
};

it("keeps typing during autosave and saves the next file state on the returned revision", async () => {
  const base = "/leornian/v1/plans/plan/portfolio";
  let release!: () => void;
  const hold = new Promise<void>(resolve => { release = resolve; });
  const saves: { expected_revision: number; source: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === base) return Response.json({ plan_id: "plan", plan_revision: 1, versions: [] });
    if (url.endsWith("/edits")) return Response.json([]);
    expect(url).toBe(`${base}/draft`);
    const { expected_revision, ...body } = JSON.parse(String(init.body));
    saves.push({ expected_revision, source: body.project.files[0].content });
    if (saves.length === 1) await hold;
    return Response.json({ ...body, id: `draft-${saves.length}`, plan_id: "plan", revision: saves.length });
  }));
  render(<CoursePortfolio planId="plan" outline={course} labels={zh.routeOutline.portfolio} session={{}} />);
  fireEvent.click(await screen.findByText("创建作品"));
  const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  change("作品名称", "账本");
  change("作品正文", "收支明细");
  change("编程语言", "python");
  change("工程源码", "print(1)");
  await waitFor(() => expect(saves).toHaveLength(1), { timeout: 3000 });
  expect(screen.getByLabelText("工程源码")).toBeEnabled();
  change("工程源码", "print(12)");
  release();
  await screen.findByText("草稿已保存", {}, { timeout: 3000 });
  expect(screen.getByLabelText("工程源码")).toHaveValue("print(12)");
  expect(saves).toEqual([
    { expected_revision: 0, source: "print(1)" },
    { expected_revision: 1, source: "print(12)" },
  ]);
});

it("saves a multi-file draft, restores the exact selection and applies only an approved edit", async () => {
  const base = "/leornian/v1/plans/plan/portfolio";
  const path = `${base}/draft`;
  const source = "// 📒\nreturn a + b;";
  let draft: Record<string, unknown> | undefined;
  let edit: Record<string, unknown> | undefined;
  let command: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    if (url === base) return Response.json({ plan_id: "plan", plan_revision: 1, versions: [], has_draft: !!draft });
    if (url === path) {
      if (init.method === "POST") {
        const { expected_revision, ...body } = JSON.parse(String(init.body));
        expect(expected_revision).toBe(0);
        draft = { ...body, id: "d1", revision: 1, plan_id: "plan" };
      }
      return Response.json(draft);
    }
    if (url === `${path}/edits`) {
      const request = JSON.parse(String(init.body));
      expect(request).toMatchObject({ base_revision: 1, draft_id: "d1", path: "Ledger.java",
        before_text: "a + b", start_offset: Array.from("// 📒\nreturn ").length, allow_external: true });
      edit = { ...request, state: "ready", replacement: "a - b", accepted: null };
      return Response.json(edit);
    }
    if (url === `${path}/edits/${edit?.id}?accept=true`) {
      expect(init.method).toBe("PUT");
      draft = JSON.parse(JSON.stringify(draft).replace("a + b", "a - b"));
      draft = { ...draft, id: "d2", revision: 2, assistance: "ai_assisted" };
      edit = undefined;
      return Response.json(draft);
    }
    if (url.endsWith("/edits")) return Response.json(edit ? [edit] : []);
    if (url.endsWith("/snapshots")) return Response.json([]);
    if (url === `${path}/d2/runs`) {
      if (init.method !== "POST") return Response.json([]);
      command = JSON.parse(String(init.body));
      return Response.json({ ...command, version_id: "d2", status: "completed", verified: true,
        environment: { language: "java", runtime_version: "25.0.5" },
        created_at: "2026-12-18T01:00:00Z", output: { stdout: "10145\n", stderr: "", portfolio_data: "10145" } });
    }
    throw Error(url);
  }));
  const mount = () => render(<CoursePortfolio planId="plan" outline={course}
    labels={zh.routeOutline.portfolio} session={{}} />);
  const mounted = mount();
  const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const click = (label: string) => fireEvent.click(screen.getByText(label));
  fireEvent.click(await screen.findByText("创建作品"));
  change("作品名称", "家庭记账");
  change("作品正文", "金额以分为单位");
  change("编程语言", "java");
  change("工程源码", "class Main {}");
  click("工程文件");
  click("新建文件");
  change("文件路径", "Book.java");
  fireEvent.click(screen.getAllByText("新建文件").at(-1)!);
  change("工程源码", source);
  click("工程文件");
  click("重命名");
  change("文件路径", "Ledger.java");
  fireEvent.click(screen.getAllByText("重命名").at(-1)!);
  click("保存草稿");
  await screen.findByText("草稿已保存");
  mounted.unmount();
  mount();
  fireEvent.click(await screen.findByText(/继续上次草稿/));
  change("工程文件", "1");
  const editor = screen.getByLabelText("工程源码") as HTMLTextAreaElement;
  expect(editor.value).toBe(source);
  editor.setSelectionRange(source.indexOf("a + b"), source.indexOf(";"));
  await waitFor(() => expect(screen.getByText("请导师修改选区").closest("button")).toBeEnabled());
  click("请导师修改选区");
  change("说明修改要求", "计算结余");
  click("发送选区");
  await screen.findByText("接受修改");
  expect(editor.value).toBe(source);
  click("接受修改");
  await waitFor(() => expect(editor.value).toBe(source.replace("a + b", "a - b")));
  click("运行与验证");
  await screen.findByLabelText("程序输入");
  change("程序输入", "12345 2200\n");
  click("核对预期输出");
  change("逐字匹配，包含末尾换行", "10145\n");
  await waitFor(() => expect(screen.getByText("本机运行").closest("button")).toBeEnabled());
  click("本机运行");
  await screen.findByText(/输出匹配/);
  expect(command).toMatchObject({ stdin: "12345 2200\n", expected_stdout: "10145\n" });
  expect(screen.queryByText("下载交付包")).toBeNull();
  expect(screen.queryByText("提交 AI 评阅")).toBeNull();
});
