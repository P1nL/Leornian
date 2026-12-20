import { strict as assert } from "node:assert";
import { existsSync } from "node:fs";
import { chromium } from "playwright";

const env = process.env;
const port = Number(env.DT_TEST_SHELL_PORT);
assert(env.LEORNIAN_DT_BROWSER_TEST === "1" && env.DT_TEST_ACTOR && env.DT_TEST_FIRST && env.DT_TEST_SECOND);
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
async function openCourse(conversation) {
  await page.goto(`http://127.0.0.1:${port}/programming/study#/c/${conversation}`, { waitUntil: "domcontentloaded" });
  await page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)').click();
  await page.getByRole("button", { name: "课程作品", exact: true }).click();
  await button("查看全部").click();
  await drawer.getByText("输入边界", { exact: true }).click();
  await drawer.getByLabel("作品正文").waitFor();
}
async function associate(index) {
  if (!await menu.evaluate(el => el.open)) await menu.locator("summary").click();
  await drawer.getByLabel("学习节点").selectOption({ index });
  const linked = page.waitForResponse(r => r.url().endsWith("/links") && r.request().method() === "PUT");
  await button("关联此节点").click();
  assert.equal((await linked).status(), 200);
  await button("解除节点关联").waitFor();
  await menu.locator("summary").click();
}
try {
  await openCourse(env.DT_TEST_FIRST);
  await associate(0);
  await associate(1);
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
  await associate(0);
  assert.equal(await body.inputValue(), "新版补充空输入。");
  await button("关闭作品").click();
  await drawer.waitFor({ state: "hidden" });
  assert.deepEqual(problems, []);
  console.log("Multiple works and course links, version comparison, review and keyboard dismissal passed");
} catch (error) {
  console.error(error, problems, (await page.locator("body").innerText()).slice(-650));
  throw error;
} finally {
  await browser.close();
}
