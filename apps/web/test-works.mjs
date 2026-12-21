import { strict as assert } from "node:assert";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const env = process.env;
assert(env.LEORNIAN_DT_BROWSER_TEST === "1" && env.DT_TEST_PROJECT && env.DT_TEST_ACTOR);
const port = Number(env.DT_TEST_SHELL_PORT);
assert(port > 0 && ![5184, 5185, 8088].includes(port));
const browser = await chromium.launch({
  executablePath: env.LEORNIAN_TEST_BROWSER || (existsSync(chromium.executablePath())
    ? chromium.executablePath() : "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"),
});
const page = await browser.newPage({ locale: "zh-CN", reducedMotion: "no-preference" });
const errors = [];
const requests = [];
page.on("pageerror", error => errors.push(error.message));
page.on("response", response => {
  const path = new URL(response.url()).pathname;
  if (/^\/leornian\/v1\/(works|host|collaboration)/.test(path)) {
    requests.push(`${response.status()} ${response.request().method()} ${path}`);
  }
});
page.setDefaultTimeout(16000);
const drawer = page.locator('[role="dialog"][aria-modal="true"][popover="manual"]');
const button = name => drawer.getByRole("button", { name, exact: true });
const open = async () => {
  await page.locator(".leornian-startup-owl").waitFor({ state: "hidden", timeout: 30000 });
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
  await page.getByRole("button", { name: "作品", exact: true }).click();
  await button("创建作品").waitFor();
};
const close = async () => {
  await button("关闭作品").click();
  await drawer.waitFor({ state: "hidden" });
};
try {
  await page.goto(`http://127.0.0.1:${port}/chat`, { waitUntil: "domcontentloaded" });
  const main = page.locator(".dt-composer-surface textarea:visible").first();
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).waitFor();
  await page.locator(".leornian-startup-owl").waitFor({ state: "hidden", timeout: 30000 });
  await main.fill("主会话草稿");
  const initial = await main.elementHandle();
  await open();
  assert.equal(await initial.inputValue(), "主会话草稿");
  await button("创建作品").click();
  await drawer.getByLabel("作品名称").fill("独立文稿");
  await drawer.getByLabel("作品正文").fill("## 草稿已恢复");
  const input = drawer.locator(".dt-composer-surface textarea:visible").first();
  await drawer.getByRole("button", { name: /^协作/ }).waitFor();
  await input.fill("作品讨论草稿");
  const shell = await drawer.boundingBox();
  const bar = await input.boundingBox();
  assert(shell && bar && bar.y > shell.y + shell.height / 2 && bar.y + bar.height <= shell.y + shell.height);
  await close();
  assert(await initial.evaluate(el => el.isConnected));
  assert.equal(await main.inputValue(), "主会话草稿");
  await page.reload({ waitUntil: "domcontentloaded" });
  await open();
  await drawer.getByText("独立文稿", { exact: true }).click();
  assert.equal(await drawer.getByLabel("作品正文").inputValue(), "## 草稿已恢复");
  await page.waitForFunction(() => [...document.querySelectorAll("textarea")].some(
    area => area.value === "作品讨论草稿"));
  await button("预览").click();
  await drawer.getByRole("heading", { name: "草稿已恢复" }).waitFor();
  await button("返回作品首页").click();
  page.once("dialog", dialog => dialog.accept(env.DT_TEST_PROJECT));
  await button("打开本地作品").click();
  await button("main.py").click();
  const file = drawer.getByRole("textbox", { name: "main.py", exact: true });
  const disk = join(env.DT_TEST_PROJECT, "main.py");
  await file.fill("print(2)\n");
  await button("表格.csv").click();
  await drawer.getByRole("textbox", { name: "表格.csv", exact: true }).waitFor();
  assert.equal(readFileSync(disk, "utf8"), "print(2)\n");
  await button("预览").click();
  await drawer.getByRole("cell", { name: "one,two" }).waitFor();
  await drawer.locator("nav").getByText("main.py", { exact: true }).click();
  await file.fill("print(3)\n");
  writeFileSync(disk, "print(4)\n");
  await button("使用磁盘版本").click();
  assert.equal(await file.inputValue(), "print(4)\n");
  await drawer.getByText("Git", { exact: true }).click();
  await button("状态").click();
  await drawer.locator("pre").filter({ hasText: "main.py" }).waitFor();
  await button("保存已打开文件的快照").click();
  await drawer.getByRole("combobox").first().waitFor();
  await drawer.locator("summary").filter({ hasText: "main.py" }).click();
  await drawer.locator("pre").filter({ hasText: "print(4)" }).waitFor();
  await close();
  await page.emulateMedia({ reducedMotion: "reduce" });
  const openByPath = async () => {
    await page.evaluate(path => window.dispatchEvent(new CustomEvent("leornian:open-local-work", {
      detail: { path },
    })), env.DT_TEST_PROJECT);
    await file.waitFor();
  };
  await openByPath();
  assert.equal(await file.inputValue(), "print(4)\n");
  await file.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await openByPath();
  await button("关闭作品").click();
  await openByPath();
  await drawer.locator("summary[aria-label='作品管理']").click();
  await button("解除本地关联").click();
  await button("打开本地作品").waitFor();
  assert.equal(await drawer.getByText("local-work", { exact: true }).count(), 0);
  await close();
  assert.deepEqual(errors, []);
  console.log("Works passed: drafts, refresh, preview, disk edits, conflict, Git and snapshot");
} catch (error) {
  console.error(error, errors.slice(-4), requests.slice(-15), (await page.locator("body").innerText()).slice(-550));
  throw error;
} finally {
  await browser.close();
}
