import { strict as assert } from "node:assert";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const env = process.env;
const port = Number(env.DT_TEST_SHELL_PORT);
assert(env.LEORNIAN_DT_BROWSER_TEST === "1" && env.DT_TEST_ACTOR && env.DT_TEST_FIRST);
assert(port > 0 && ![5184, 5185, 8088].includes(port));
const browser = await chromium.launch({
  executablePath: env.LEORNIAN_TEST_BROWSER || (existsSync(chromium.executablePath())
    ? chromium.executablePath() : "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"),
});
const page = await browser.newPage({ locale: "zh-CN", reducedMotion: "reduce" });
page.setDefaultTimeout(20000);
const drawer = page.locator('[role="dialog"][aria-modal="true"][popover="manual"]');
const button = name => drawer.getByRole("button", { name, exact: true });
const menu = drawer.locator("header details").first();
const problems = [];
page.on("pageerror", error => problems.push(error.message));
page.on("response", response => {
  const path = new URL(response.url()).pathname;
  if (response.status() >= 400 && path.includes("/works")) problems.push(`${response.status()} ${path}`);
});
async function openCourse(conversation, title = "输入边界") {
  await page.goto(`http://127.0.0.1:${port}/programming/study#/c/${conversation}`, { waitUntil: "domcontentloaded" });
  await page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)').click();
  await page.getByRole("button", { name: "课程作品", exact: true }).click();
  await button("查看全部").click();
  await drawer.getByText(title, { exact: true }).click();
  if (title === "输入边界") await drawer.getByLabel("作品正文").waitFor();
}
async function associate(index) {
  if (!await menu.evaluate(el => el.open)) await menu.locator("summary").click();
  await drawer.getByLabel("学习节点").selectOption({ index });
  const linked = page.waitForResponse(r => r.url().endsWith("/links") && r.request().method() === "PUT");
  const scoped = page.waitForResponse(r => r.url().endsWith("/threads") && r.request().postDataJSON()?.link);
  await button("关联此节点").click();
  assert.equal((await linked).status(), 200);
  await button("解除节点关联").waitFor();
  await menu.locator("summary").click();
  const response = await scoped;
  assert.equal(response.status(), 200);
  return (await response.json()).session_id;
}
async function courses() {
  await openCourse(env.DT_TEST_FIRST);
  const draft = drawer.locator(".dt-composer-surface textarea:visible").first();
  const first = await associate(0);
  await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  await draft.fill("第一节的讨论草稿");
  const second = await associate(1);
  assert.notEqual(first, second);
  await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  assert.equal(await draft.inputValue(), "");
  await draft.fill("第二节的讨论草稿");
  const body = drawer.getByLabel("作品正文");
  await body.fill("旧稿的输入示例。");
  await button("保存新版本").click();
  await button("继续修改").click();
  await body.fill("新版补充空输入。");
  await drawer.getByText("附注与来源", { exact: true }).click();
  await drawer.getByLabel("版本说明").fill("补充空输入测试");
  await button("保存新版本").click();
  await drawer.getByLabel("对比版本").selectOption({ index: 1 });
  await drawer.getByText("旧稿的输入示例。", { exact: true }).waitFor();
  await drawer.getByText("新版补充空输入。", { exact: true }).waitFor();
  await drawer.getByText("附注与来源", { exact: true }).click();
  await drawer.getByText("补充空输入测试", { exact: true }).waitFor();
  await drawer.getByLabel("评阅范围").selectOption("course");
  await button("提交 AI 评阅").waitFor();
  await button("返回作品首页").click();
  await button("创建作品").click();
  await drawer.getByLabel("作品名称").fill("第二份作品");
  await body.fill("另一个独立版本链");
  await body.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  await openCourse(env.DT_TEST_SECOND);
  const third = await associate(0);
  assert(![first, second].includes(third));
  await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  assert.equal(await draft.inputValue(), "");
  assert.equal(await body.inputValue(), "新版补充空输入。");
  await button("关闭作品").click();
  await drawer.waitFor({ state: "hidden" });
  assert.deepEqual(problems, []);
  console.log("Multiple works and course links, version comparison, review and keyboard dismissal passed");
}

async function manuscript() {
  await openCourse(env.DT_TEST_FIRST, "问候练习");
  await associate(0);
  const text = drawer.getByRole("textbox", { name: "短文.md", exact: true });
  assert.equal(await text.inputValue(), "# 问候\n旧稿");
  const fileRead = url => url.pathname.endsWith("/file") && url.searchParams.get("path") === "短文.md";
  const loaded = Promise.withResolvers();
  const release = Promise.withResolvers();
  await page.route(fileRead, async route => {
    const original = await route.fetch();
    loaded.resolve();
    await release.promise;
    await route.fulfill({ response: original });
  }, { times: 1 });
  const reread = page.waitForResponse(response => fileRead(new URL(response.url())));
  await drawer.locator("nav").getByText("短文.md", { exact: true }).click();
  await loaded.promise;
  const submitted = "# 问候\n屏幕上显示「你好」。";
  await text.fill(submitted);
  release.resolve();
  await (await reread).finished();
  assert.equal(await text.inputValue(), submitted);
  const saved = page.waitForResponse(r => r.url().endsWith("/versions") && r.request().method() === "POST");
  await button("保存已打开文件的快照").click();
  const response = await saved;
  assert(response.ok(), await response.text());
  const version = await response.json();
  assert.equal(version.local_files["短文.md"], submitted);
  assert.equal(version.runner_language, null);
  assert.equal(readFileSync(env.DT_TEST_MANUSCRIPT, "utf8"), submitted);
  writeFileSync(env.DT_TEST_MANUSCRIPT, "外部编辑产生的新稿");
  const submit = button("提交 AI 评阅");
  await submit.waitFor();
  assert.equal(await button("本机运行").count(), 0);
  const review = page.waitForResponse(r => r.url().endsWith(`/versions/${version.id}/review`) && r.request().method() === "POST");
  await submit.click();
  const result = await review;
  assert(result.ok(), await result.text());
  assert.equal((await result.json()).version_id, version.id);
  await drawer.getByText("本版已写明问候内容。", { exact: true }).waitFor();
  await drawer.getByText(/短文\.md:2 · 屏幕上显示「你好」。/).waitFor();
  assert.deepEqual(problems, []);
  console.log("Local manuscript read, linked, saved and reviewed at the submitted revision");
}

async function ledger() {
  const run = async (input, output, previous) => {
    const restore = drawer.getByLabel("运行数据", { exact: false });
    const check = drawer.getByLabel("核对预期输出");
    await drawer.getByLabel("程序输入").fill(input + "\n");
    if (previous) await restore.selectOption(previous);
    await check.check();
    await drawer.getByLabel("逐字匹配，包含末尾换行").fill(output + "\n");
    await page.waitForFunction(async () => {
      const response = await fetch("/leornian/v1/execution-environments", { cache: "no-store" });
      if (!response.ok) throw Error(`Environment status ${response.status}`);
      const state = await response.json();
      return state.engine.status === "ready" && state.demands.some(demand =>
        demand.status === "ready" && demand.release?.language === "java");
    }, null, { polling: 2000, timeout: 40000 });
    const queue = page.waitForResponse(r => r.url().endsWith("/runs") && r.request().method() === "POST");
    await button("本机运行").click();
    const response = await queue;
    const receipt = await response.json();
    assert.equal(response.status(), 202, JSON.stringify(receipt));
    const option = drawer.getByLabel("查看运行记录").locator(`option[value="${receipt.command_id}"]`);
    await option.filter({ hasText: input === "fail" ? "运行未完成" : "运行完成" })
      .waitFor({ state: "attached", timeout: 90000 });
    if (input === "fail") {
      await drawer.getByText(/IllegalStateException: write failed/).waitFor();
      assert.equal(await restore.locator(`option[value="${receipt.command_id}"]`).count(), 0);
    } else {
      await drawer.locator("pre:visible").filter({ hasText: new RegExp(`^${output}\\s*$`) }).waitFor();
    }
    console.log("Runner", input, output, receipt.command_id);
    return receipt.command_id;
  };
  const saveDelivery = async () => {
    const download = page.waitForEvent("download");
    await button("下载交付包").click();
    await (await download).saveAs(env.DT_TEST_DELIVERY);
  };
  if (env.DT_TEST_LOCAL_LEDGER) {
    await openCourse(env.DT_TEST_FIRST, "本地记账");
    await associate(0);
    for (const name of ["Main.java", "Ledger.java"]) {
      await drawer.locator("nav").getByText(name, { exact: true }).click();
      await drawer.getByRole("textbox", { name, exact: true }).waitFor();
    }
    const saved = page.waitForResponse(r => r.url().endsWith("/versions") && r.request().method() === "POST");
    await button("保存已打开文件的快照").click();
    const version = await (await saved).json();
    assert.equal(version.runner_language, "java");
    writeFileSync(join(env.DT_TEST_LOCAL_LEDGER, "Ledger.java"), "// 外部改稿");
    await drawer.locator("summary", { hasText: "运行与验证" }).click();
    await run("工资,12345", "12345");
    writeFileSync(join(env.DT_TEST_LOCAL_LEDGER, "Main.java"), "// 交付前改稿");
    await saveDelivery();
    assert.deepEqual(problems, []);
    return;
  }
  const [main, legacy, upgrade] = JSON.parse(env.DT_TEST_SOURCES);
  const program = drawer.getByLabel("工程源码");
  await page.goto(`http://127.0.0.1:${port}/programming/study#/c/${env.DT_TEST_FIRST}`, { waitUntil: "domcontentloaded" });
  await page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)').click();
  await page.getByRole("button", { name: "课程作品", exact: true }).click();
  await button("创建作品").click();
  await drawer.getByLabel("作品名称").fill("家庭记账");
  await drawer.getByLabel("作品正文").fill("金额单位为分");
  const add = drawer.locator("summary", { hasText: "添加代码" });
  if (await add.count()) await add.click();
  await drawer.getByLabel("编程语言").selectOption("java");
  await program.fill(main);
  await drawer.locator("summary", { hasText: "工程文件" }).click();
  await button("新建文件").click();
  await drawer.getByLabel("文件路径").fill("Ledger.java");
  await button("新建文件").click();
  await program.fill(legacy);
  await button("保存新版本").click();
  await button("继续修改").waitFor();
  await drawer.locator("summary", { hasText: "运行与验证" }).click();
  const credit = await run("工资,12345", "12345");
  await button("继续修改").click();
  await drawer.getByRole("combobox", { name: "工程文件" }).selectOption("1");
  await program.fill(upgrade);
  await button("保存新版本").click();
  await button("继续修改").waitFor();
  await drawer.locator("summary", { hasText: "运行与验证" }).click();
  const debit = await run("餐费,-2200", "10145", credit);
  await run("fail", "10145", debit);
  await run("balance", "10145", debit);
  await run("餐费,-2200", "10145", credit);
  await saveDelivery();
}

try {
  if (env.DT_TEST_MANUSCRIPT) await manuscript();
  else if (env.DT_TEST_DELIVERY) await ledger();
  else await courses();
} catch (error) {
  console.error(error, problems, (await page.locator("body").innerText()).slice(-650));
  throw error;
} finally {
  await browser.close();
}
