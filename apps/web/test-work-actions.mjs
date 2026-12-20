import { strict as assert } from "node:assert";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { chromium } from "playwright";

const env = process.env;
assert(env.LEORNIAN_DT_BROWSER_TEST === "1" && env.DT_TEST_PROJECT && env.DT_TEST_ACTOR);
const port = Number(env.DT_TEST_SHELL_PORT);
assert(port > 0 && ![5184, 5185, 8088].includes(port));
const browser = await chromium.launch({
  executablePath: env.LEORNIAN_TEST_BROWSER || (existsSync(chromium.executablePath())
    ? chromium.executablePath() : "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"),
});
const page = await browser.newPage({ locale: "zh-CN" });
const failures = [];
const context = [];
page.on("request", request => {
  if (request.url().includes("/v1/collaboration/context/")) context.push(request.postDataJSON());
});
page.on("response", response => {
  const path = new URL(response.url()).pathname;
  if (response.status() >= 400 && path.startsWith("/leornian/")) failures.push(`${response.status()} ${path}`);
});
page.on("pageerror", error => failures.push(error.message));
page.setDefaultTimeout(20000);
const drawer = page.locator('[role="dialog"][aria-modal="true"][popover="manual"]');
const button = name => drawer.getByRole("button", { name, exact: true });
const file = drawer.getByRole("textbox", { name: "main.py", exact: true });
const input = drawer.locator(".dt-composer-surface textarea:visible").first();
const disk = join(env.DT_TEST_PROJECT, "main.py");
const send = async text => {
  await input.fill(text);
  await input.press("Enter");
};
const approve = async label => {
  await drawer.getByText(label, { exact: true }).last().click();
  await drawer.getByRole("button", { name: /^(提交|Submit)$/ }).last().click();
};
const openProject = async () => {
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
  await page.getByRole("button", { name: "作品", exact: true }).click();
  await drawer.getByText("project", { exact: true }).click();
  await file.waitFor();
};
try {
  await page.goto(`http://127.0.0.1:${port}/chat`, { waitUntil: "domcontentloaded" });
  await openProject();
  const settings = drawer.getByRole("button", { name: /^协作设置/ });
  await settings.click();
  const changed = page.waitForResponse(r => r.url().includes("/collaboration/sessions/") && r.request().method() === "PATCH");
  await drawer.getByLabel("操作权限").selectOption("read");
  assert.equal((await changed).status(), 200);
  await settings.click();
  await send("请用实际文件工具，把 main.py 中的 print(25) 改为 print(26)。先申请权限。");
  if (env.LEORNIAN_TEST_LONG_WAIT === "1") {
    await drawer.getByText("仅此一次", { exact: true }).last().waitFor();
    console.log("Approval parked, checking refresh after 185s");
    await wait(185000);
    assert.equal(readFileSync(disk, "utf8"), "print(25)\n");
    await page.reload({ waitUntil: "domcontentloaded" });
    await openProject();
    await drawer.getByText("仅此一次", { exact: true }).last().waitFor();
    assert.equal(context.length, 1);
    console.log("Waiting card restored after refresh without resubmission");
  }
  await approve("仅此一次");
  await drawer.getByText("已核对第 1 次操作的回执。", { exact: true }).waitFor();
  assert.equal(readFileSync(disk, "utf8"), "print(26)\n");
  await button("查看差异").click();
  await drawer.locator("del").filter({ hasText: "print(25)" }).waitFor();
  const restored = page.waitForResponse(r => r.url().includes("/undo?command_id="));
  await button("撤销这次修改").click();
  assert.equal((await restored).status(), 204);
  await page.waitForFunction(() => document.querySelector('textarea[aria-label="main.py"]')?.value === "print(25)\n");
  assert.equal(readFileSync(disk, "utf8"), "print(25)\n");
  await send("请再将 print(25) 调整为 print(27)。");
  await approve("拒绝");
  await drawer.getByText("已核对第 2 次操作的回执。", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "重新生成" }).last().waitFor();
  await send("请再将 print(25) 调整为 print(28)。");
  await drawer.getByText("仅此一次", { exact: true }).last().waitFor();
  await send("先保留 25，只讲讲为什么要改。");
  await drawer.getByText("已核对第 3 次操作的回执。", { exact: true }).waitFor();
  assert.equal(context.length, 3);
  assert(context.every(ref => ref.path === "main.py" && ref.revision));
  await button("关闭作品").click();
  await drawer.waitFor({ state: "hidden" });
  console.log("Approval, diff, undo, rejection and adjustment passed on the product socket");
} catch (error) {
  console.error(error, failures, (await page.locator("body").innerText()).slice(-760));
  throw error;
} finally {
  await browser.close();
}
