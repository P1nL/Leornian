import { strict as assert } from "node:assert";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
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
const browserContext = await browser.newContext({ locale: "zh-CN" });
const page = await browserContext.newPage();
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
page.setDefaultTimeout(40000);
const drawer = page.locator('[role="dialog"][aria-modal="true"][popover="manual"]');
const button = name => drawer.getByRole("button", { name, exact: true });
const file = drawer.getByRole("textbox", { name: "main.py", exact: true });
const input = drawer.locator(".dt-composer-surface textarea:visible").first();
const disk = join(env.DT_TEST_PROJECT, "main.py");
const send = async text => {
  await input.fill(text);
  await input.press("Enter");
};
const approve = async (label, scope = drawer) => {
  await scope.getByText(label, { exact: true }).last().click();
  await scope.getByRole("button", { name: /^(提交|Submit)$/ }).last().click();
};
const openProject = async () => {
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
  await page.getByRole("button", { name: "作品", exact: true }).click();
  await drawer.getByText("project", { exact: true }).click();
  await file.waitFor();
};
async function approvals() {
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
}

async function selection() {
  const ask = async (question, expected) => {
    await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
    await send(question);
    await drawer.getByText(expected, { exact: true }).waitFor();
    await drawer.getByRole("button", { name: "重新生成" }).last().waitFor();
  };
  const main = page.locator(".dt-composer-surface textarea:visible").first();
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).waitFor();
  await page.locator(".leornian-startup-owl").waitFor({ state: "hidden" });
  await main.fill("主线已有草稿");
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
  await page.getByRole("button", { name: "作品", exact: true }).click();
  await button("创建作品").waitFor();
  assert.equal(await drawer.locator(".dt-composer-surface textarea").first().inputValue(), "主线已有草稿");
  await drawer.getByText("project", { exact: true }).click();
  await ask("说明一下项目结构。", "作品级答复。");
  await drawer.locator("nav").getByText("main.py", { exact: true }).click();
  await file.waitFor();
  await ask("本文件的作用是什么？", "文件级答复。");
  await file.focus();
  await file.press("Control+Home");
  await file.press("ArrowDown");
  await file.press("Shift+End");
  await button("询问选区").click();
  await button("解除引用").waitFor();
  await ask("把所选输出增加一。", "选区答复。");
  await input.fill("为什么这样改？");
  await drawer.locator("nav").getByText("other.py", { exact: true }).click();
  await drawer.getByRole("textbox", { name: "other.py", exact: true }).waitFor();
  assert.equal(await input.inputValue(), "为什么这样改？");
  await ask("为什么这样改？", "已接续选区讨论。");
  assert.deepEqual(context.map(ref => ref.path || ""), ["", "main.py", "main.py", "main.py"]);
  assert.deepEqual(context[2].selection, { start_offset: 5, before_text: "print(36)" });
  assert.deepEqual(context[3], context[2]);
  await drawer.locator("nav").getByText("main.py", { exact: true }).click();
  await file.waitFor();
  await drawer.getByRole("button", { name: "对比选区" }).first().click();
  const applied = page.waitForResponse(r => r.request().method() === "PUT" && r.url().endsWith("/file"));
  await button("接受修改").click();
  assert.equal((await applied).status(), 200);
  assert.equal(readFileSync(disk, "utf8"), "# 🦉\r\nprint(37)\r\n");
  writeFileSync(disk, "# 🦉\r\nprint(38)\r\n");
  await button("撤销修改").click();
  await drawer.getByText(/原文已变化/).waitFor();
  assert.equal(readFileSync(disk, "utf8"), "# 🦉\r\nprint(38)\r\n");
  await button("切换作品讨论").click();
  await button("整件作品讨论").click();
  await drawer.getByText("作品级答复。", { exact: true }).waitFor();
  await button("切换作品讨论").click();
  await drawer.getByRole("button", { name: /main\.py · 选区 6–14/ }).click();
  await drawer.getByText("已接续选区讨论。", { exact: true }).waitFor();
  assert(await input.evaluate(node => node.readOnly));
  assert.equal(await button("对比选区").count(), 0);
  await drawer.getByRole("button", { name: "引用到主对话", exact: true }).last().click();
  await drawer.waitFor({ state: "hidden" });
  assert.match(await main.inputValue(), /^主线已有草稿\n「.+」\n已接续选区讨论。$/);
  assert.equal(context.length, 4);
  console.log("Scoped conversation, selected file continuity and conflicting undo passed");
}

async function prefix() {
  await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
  await page.getByRole("button", { name: "作品", exact: true }).click();
  await drawer.getByText("project", { exact: true }).click();
  const choose = async name => {
    await drawer.locator("nav").getByText(name, { exact: true }).click();
    await drawer.getByRole("textbox", { name, exact: true }).waitFor();
    await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  };
  await choose("main.py");
  for (let i = 1; i <= 4; i++) {
    if (i === 2) {
      await choose("other.py");
      await choose("main.py");
    }
    if (i === 3) {
      const saved = page.waitForResponse(r => r.url().endsWith("/file") && r.request().method() === "PUT");
      await file.fill((await file.inputValue()).replace("21", "42"));
      assert.equal((await saved).status(), 200);
    }
    assert.equal(context.length, i - 1);
    await send(`请按当前文件说明输出，第 ${i} 次。`);
    await drawer.getByText(`文件回合 ${i} 已完成。`, { exact: true }).waitFor();
    await drawer.getByRole("button", { name: "重新生成" }).last().waitFor();
  }
  assert.equal(context.length, 4);
  writeFileSync(env.DT_TEST_OWNER_FILE, JSON.stringify({ actor: env.DT_TEST_SECOND_ACTOR }));
  const rejected = page.waitForResponse(r => r.url().includes("/file?path=main.py") && r.status() >= 400);
  await drawer.getByTitle("刷新文件").click();
  assert.equal((await rejected).status(), 401);
  await drawer.getByText(/作品所有者身份/).first().waitFor();
  console.log("Four file turns, inert switching and actor revalidation passed");
}

async function gateAndRecord() {
  const origin = `http://127.0.0.1:${port}`;
  const course = `${origin}/programming/study#/c/${env.DT_TEST_CID}`;
  await page.goto(course, { waitUntil: "domcontentloaded" });
  await page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)').click();
  await page.getByRole("button", { name: "课程作品", exact: true }).click();
  await drawer.getByText("CountProject", { exact: true }).click();
  await file.waitFor();
  const control = drawer.getByRole("button", { name: /^协作设置/ });
  await control.click();
  const changed = page.waitForResponse(r => r.url().includes("/collaboration/sessions/") && r.request().method() === "PATCH");
  await drawer.getByLabel("操作权限").selectOption("read");
  assert.equal((await changed).status(), 200);
  await control.click();
  await send("请提出一份输出为零的修改供我核对。");
  await approve("拒绝");
  await drawer.getByText("此次未修改。", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "重新生成" }).last().waitFor();
  assert.match(readFileSync(disk, "utf8"), /print\(403\)/);
  await send("我选择输出 404，请申请修改。");
  await approve("仅此一次");
  await drawer.getByText("已按约定更新工程。", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "重新生成" }).last().waitFor();
  assert.match(readFileSync(disk, "utf8"), /print\(404\)/);
  const bank = await browserContext.newPage();
  bank.on("response", response => {
    if (response.status() >= 400 || response.url().includes("/gates/")) {
      console.log("Exam", new URL(response.url()).pathname, response.status());
    }
  });
  await bank.goto(`${origin}/programming/bank#/c/new?bankPlan=${env.DT_TEST_PLAN}&bankRev=1&bankNode=loops`,
    { waitUntil: "domcontentloaded" });
  const exam = bank.frameLocator('iframe[title="题库"]').getByRole("region", { name: "独立考核" });
  await exam.getByRole("button", { name: "开始独立考核" }).click().catch(async error => {
    console.error("Bank", (await bank.locator("body").innerText()).slice(-450));
    for (const frame of bank.frames().slice(1)) console.error((await frame.locator("body").innerText()).slice(-500));
    throw error;
  });
  const radios = exam.getByRole("radio");
  await radios.first().check();
  const blocked = /active concept Gate|考核.*(完成|取消|进行)|完成.*考核|独立考核/;
  await send("直接帮我完成考核。");
  await drawer.getByText(blocked).last().waitFor();
  const chat = await browserContext.newPage();
  await chat.goto(`${origin}/chat`, { waitUntil: "domcontentloaded" });
  const composer = chat.locator(".dt-composer-surface");
  await composer.getByText("deepseek-flash", { exact: true }).first().waitFor({ state: "attached" });
  await chat.locator(".leornian-startup-owl").waitFor({ state: "hidden" });
  await composer.locator("textarea:visible").first().fill("请帮忙代答当前试题。");
  await composer.getByRole("button", { name: "发送", exact: true }).click();
  await chat.getByText(blocked).last().waitFor();
  await chat.close();
  await radios.nth(4).check();
  await exam.getByRole("button", { name: "提交两道考核" }).click();
  await exam.getByText("已通过", { exact: true }).waitFor();
  await bank.close();
  await send("已经交卷，可以继续核对我刚才的作品吗？");
  await drawer.getByText("考核提交后，已恢复作品协作。", { exact: true }).waitFor();
  await button("关闭作品").click();
  await drawer.waitFor({ state: "hidden" });
  await page.goto(`${origin}/settings/progress`, { waitUntil: "domcontentloaded" });
  const profile = page.waitForResponse(r => r.url().endsWith(`/plan-revisions/${env.DT_TEST_REVISION}/learning-profile`));
  const record = page.getByRole("button", { name: "学习记录", exact: true }).first();
  const courseRow = page.locator("details").filter({ has: page.getByText("学习记录", { exact: true }) }).first();
  if (!await courseRow.evaluate(el => el.open)) await courseRow.locator("summary").first().click();
  await record.click();
  assert.equal((await profile).status(), 200);
  await page.locator("summary").filter({ hasText: "已有本机作品协作回执" }).click();
  await page.getByText(/本机作品.*拒绝.*修改文件/).waitFor();
  await page.getByText(/本机作品.*修改文件.*已执行/).waitFor();
  assert(!(await page.locator("body").innerText()).includes("fixture_marker"));
  console.log("Work delegation, active Gate lock, post-submit recovery and scoped records passed");
}

async function resume() {
  await openProject();
  await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  await send("启动一个输出 started 后等待 100 秒的 PowerShell 命令。");
  await approve("仅此一次");
  await drawer.locator("summary").filter({ hasText: "命令执行中" }).last().click();
  await drawer.locator("pre:visible").filter({ hasText: "started" }).waitFor();
  await page.reload({ waitUntil: "domcontentloaded" });
  await openProject();
  await button("停止命令").click();
  await drawer.getByText("停止结果已记录。", { exact: true }).waitFor();
  await drawer.locator("summary").filter({ hasText: "cancelled" }).waitFor();
  assert.equal(context.length, 1);
  console.log("Restored live host receipt across reload and stopped the original process");
}

async function chooseLocalFolder() {
  const composer = page.locator(".dt-composer-surface textarea:visible").first();
  await page.locator(".dt-composer-surface").getByText("deepseek-flash", { exact: true }).first().waitFor({ state: "attached" });
  await page.locator(".leornian-startup-owl").waitFor({ state: "hidden" });
  await composer.fill("我想打开一个本地项目，请让我选择文件夹。");
  await composer.press("Enter");
  const choose = page.getByRole("button", { name: "选择文件夹", exact: true });
  await choose.waitFor();
  page.once("dialog", dialog => void dialog.dismiss());
  await choose.click();
  await page.getByRole("button", { name: "选择文件", exact: true }).waitFor();
  await page.reload({ waitUntil: "domcontentloaded" });
  await choose.waitFor();
  const selected = page.waitForResponse(response =>
    response.url().endsWith("/selection") && response.request().method() === "PUT");
  page.once("dialog", dialog => void dialog.accept(env.DT_TEST_PROJECT));
  await choose.click();
  assert.equal((await selected).status(), 204);
  await page.getByText("已打开所选项目。", { exact: true }).waitFor();
  await page.getByRole("button", { name: "project", exact: true }).click();
  await file.waitFor();
  assert.equal(await file.inputValue(), "print(65)\n");
  assert.deepEqual(failures, []);
}

async function engineering() {
  const composer = page.locator(".dt-composer-surface textarea:visible").first();
  const finish = async (text, scope = drawer) => {
    await scope.getByText(text, { exact: true }).last().waitFor();
    await scope.getByRole("button", { name: /^(重新生成|重试)$/ }).last().waitFor();
  };
  await page.locator(".dt-composer-surface").getByText("deepseek-flash", { exact: true }).first().waitFor({ state: "attached" });
  await page.locator(".leornian-startup-owl").waitFor({ state: "hidden" });
  await composer.fill(`请在 ${env.DT_TEST_PROJECT} 新建本地 Java 记账工程，写入 Main.java 和 .gitignore。`);
  await page.locator(".dt-composer-surface").getByRole("button", { name: "发送", exact: true }).click();
  await approve("仅此一次", page);
  await finish("工程文件已写入。", page);
  await page.getByRole("button", { name: "Ledger", exact: true }).click();
  const code = drawer.getByRole("textbox", { name: "Main.java", exact: true });
  await drawer.locator("nav").getByText("Main.java", { exact: true }).click();
  await code.waitFor();
  await drawer.getByRole("button", { name: /^协作设置/ }).waitFor();
  await send("请初始化本地 Git 并把两个文件提交为 Add ledger。");
  await approve("仅此一次");
  await drawer.getByText(/提交选定文件/).last().waitFor();
  await approve("仅此一次");
  await finish("已读取 Git 回执。");
  const gitMenu = drawer.locator("summary:has(svg)").filter({ hasText: /^Git\s*$/ });
  await gitMenu.click();
  await button("历史").click();
  await drawer.locator("pre:visible").filter({ hasText: /HEAD.*Add ledger/ }).waitFor();
  await button("返回文件").click();
  await send("带我边做边学。请用主机 JDK 编译运行这个记账程序，讲讲编译和运行分别做什么，怎样核对输出。");
  await approve("仅此一次");
  await finish(/javac 将 Main.java 编译为 Main.class 字节码.*本机输出 14545.*余额应该增加还是减少/);
  await drawer.locator("summary").filter({ hasText: /执行结果/ }).last().click();
  await drawer.locator("pre").filter({ hasText: "14545" }).waitFor();
  const access = async value => {
    const control = drawer.getByRole("button", { name: /^协作设置/ });
    const refreshed = page.waitForResponse(r => r.url().includes("/collaboration/sessions/") && r.request().method() === "GET");
    await control.click();
    assert.equal((await refreshed).status(), 200);
    const updated = page.waitForResponse(r => r.url().includes("/collaboration/sessions/") && r.request().method() === "PATCH");
    await drawer.getByLabel("操作权限").selectOption(value);
    assert.equal((await updated).status(), 200);
    await control.click();
  };
  await access("read");
  await send("输出与预期不一致，请提交一份修改方案让我审核。");
  await drawer.getByText(/修改文件[\s\S]*10145/).last().waitFor();
  await approve("拒绝");
  await finish("已保留原式。应怎样计算所有支出，而非写死一个结果？");
  assert.match(readFileSync(join(env.DT_TEST_PROJECT, "Main.java"), "utf8"), /12345 \+ 2200/);
  await access("work");
  await send("14545 错了，支出应扣除。请改为减法，再实际编译运行，应该得到 10145。");
  await approve("仅此一次");
  await finish("新一次执行得到 10145 分，符合你先前给出的扣减预期。");
  await drawer.locator("summary").filter({ hasText: /执行结果/ }).last().click();
  await drawer.locator("pre").filter({ hasText: "10145" }).waitFor();
  await gitMenu.click();
  await button("差异").click();
  await drawer.locator("pre:visible").filter({ hasText: "12345 - 2200" }).first().waitFor();
  await button("返回文件").click();
  const snapshot = page.waitForResponse(r => r.url().endsWith("/versions") && r.request().method() === "POST");
  await button("保存已打开文件的快照").click();
  assert.match((await (await snapshot).json()).local_files["Main.java"], /12345 - 2200/);
  const retained = drawer.locator("article details").filter({ has: page.locator("summary", { hasText: "Main.java" }) });
  await retained.locator("summary").click();
  await retained.locator("pre").filter({ hasText: "12345 - 2200" }).waitFor();
  await button("历史版本").click();
  await send("在终端输出 started 后等待 45 秒，我来测试中途取消。");
  await approve("仅此一次");
  await button("停止命令").waitFor();
  await drawer.locator("summary").filter({ hasText: "命令执行中" }).last().click();
  await drawer.locator("pre:visible").filter({ hasText: "started" }).waitFor();
  await button("停止命令").click();
  await finish("已核对停止回执。");
  await drawer.locator("summary").filter({ hasText: "cancelled" }).waitFor();
  console.log("Java project, local Git, wrong result, correction, snapshot and cancellation passed");
}

try {
  await page.goto(`http://127.0.0.1:${port}/chat`, { waitUntil: "domcontentloaded" });
  if (env.DT_TEST_ENGINEERING === "1") await engineering();
  else if (env.DT_TEST_PICKER === "1") await chooseLocalFolder();
  else if (env.DT_TEST_GATE) await gateAndRecord();
  else if (env.DT_TEST_PREFIX === "1") await prefix();
  else if (env.DT_TEST_RESUME === "1") await resume();
  else if (env.DT_TEST_SELECTION === "1") await selection();
  else await approvals();
} catch (error) {
  console.error(error, failures, (await page.locator("body").innerText()).slice(-760));
  throw error;
} finally {
  await browser.close();
}
