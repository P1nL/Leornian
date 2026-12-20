import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { upstream } from "./prepare.mjs";

const port = Number(process.env.DT_TEST_SHELL_PORT);
assert(process.env.LEORNIAN_DT_BROWSER_TEST === "1" && port > 1024 && ![5184, 5203].includes(port),
  "Use an isolated, disposable product shell");
const origin = `http://127.0.0.1:${port}`;
const { chromium } = createRequire(join(upstream, "web/package.json"))("playwright");
const edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const browser = await chromium.launch({ headless: true, executablePath: process.env.LEORNIAN_TEST_BROWSER ||
  (existsSync(chromium.executablePath()) ? chromium.executablePath() : existsSync(edge) ? edge : undefined) });
try {
  const page = await browser.newPage({ locale: "zh-CN", colorScheme: "dark", viewport: { width: 1280, height: 880 } });
  page.setDefaultTimeout(20000);
  const main = page.locator(".lr-first"), active = main.locator('[data-pane-current="true"]'), next = active.locator(".lr-first-next");
  const go = path => page.goto(origin + path, { waitUntil: "domcontentloaded" });
  const step = name => main.locator('[aria-current="step"]').filter({ hasText: name }).waitFor();
  const saved = async () => (await (await page.request.get(origin + "/leornian/first-run")).json()).step;
  const check = row => row.getByRole("img", { name: /^(已配置|已安装|Configured|Installed)$/ });
  const row = name => main.locator(".lr-first-row").filter({ has: page.getByText(name, { exact: true }) });
  const slideTo = (target, direction, button) => Promise.all([
    page.waitForFunction(({ target, direction }) => {
      const incoming = document.querySelector(`.lr-first-stage > [data-sliding-pane="${target}"][data-pane-current="true"]`);
      const leaving = document.querySelector('.lr-first-stage > [data-pane-current="false"]');
      const start = incoming?.getAnimations()[0]?.effect.getKeyframes()[0].transform;
      return leaving?.inert && start && Math.sign(new DOMMatrix(start).m41) === direction;
    }, { target, direction }),
    button.click(),
  ]);
  const grant = () => page.request.get(origin + "/leornian/chat-runner").then(response => response.json());
  const capture = name => process.env.DT_TEST_FIRST_RUN_IMAGES
    ? page.screenshot({ path: join(process.env.DT_TEST_FIRST_RUN_IMAGES, `${name}.png`), caret: "hide" }) : undefined;
  let detected = false, published = false;
  await page.route("**/leornian/wsl-status", route => route.fulfill({ json: { status: detected ? "detected" : "not_detected" } }));
  await page.route("**/leornian/v1/execution-environments", async route => {
    if (!published) return route.continue();
    const original = await route.fetch(), snapshot = await original.json();
    snapshot.engine.status = "ready";
    for (const demand of snapshot.demands) {
      if (demand.plan_id === null && demand.requirement.recipe_id === "python-standard.v1")
        Object.assign(demand, { status: "ready", release: { recipe_id: "python-standard.v1" } });
    }
    await route.fulfill({ response: original, json: snapshot });
  });
  const bootFiles = ["local-setup.html", "local-setup.js", "local-setup.css", "leornian-logo.css",
    "brand/leornian-owl-icon.png", "brand/leornian-owl-loading.webp", "brand/leornian-owl-loading-look.webp"];
  for (const file of bootFiles) await page.route(origin + "/" + file, route => route.fulfill({ path: join(process.env.DT_TEST_BOOTSTRAP, file) }));
  await page.addInitScript(() => {
    if (location.pathname === "/local-setup.html") window.__TAURI_INTERNALS__ = {
      invoke: () => new Promise((resolve, reject) => { window.boot = { resolve, reject }; }),
    };
  });
  assert.equal(await saved(), "welcome");
  await go("/local-setup.html");
  assert.equal((await page.locator("body").innerText()).trim(), "");
  const center = await page.locator(".leornian-logo").boundingBox();
  assert.deepEqual(center, { x: 610, y: 410, width: 60, height: 60 });
  await capture("01-loading");
  await page.evaluate(() => window.boot.reject("启动失败"));
  await page.getByRole("button", { name: "重试" }).click();
  let release;
  const hold = new Promise(resolve => { release = resolve; });
  await page.route("**/leornian/first-run", async route => { await hold; await route.continue(); }, { times: 1 });
  await page.evaluate(url => window.boot.resolve({ application: "ready", frontend_url: url + "/chat" }), origin);
  await main.locator(".lr-first-owl").waitFor();
  assert.equal(await main.getAttribute("data-phase"), "loading");
  assert.equal((await main.innerText()).trim(), "");
  assert.deepEqual(await main.locator(".lr-first-owl").boundingBox(), center);
  const flight = page.waitForFunction(() => document.querySelector('.lr-first[data-phase="moving"] .lr-first-owl')
    ?.getAnimations().some(animation => animation.effect.getKeyframes()[0].transform.startsWith("translate(")));
  release();
  await flight;
  await step(/欢迎|Welcome/);
  assert.equal(await main.locator("p").count(), 0);
  assert((await main.locator(".lr-first-owl").boundingBox()).x < center.x);
  await capture("02-welcome");
  await slideTo("model", 1, next);
  await step(/语言模型|Language model/);
  await slideTo("welcome", -1, active.locator(".lr-first-back"));
  await slideTo("model", 1, next);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload({ waitUntil: "domcontentloaded" });
  await step(/语言模型|Language model/);
  assert.equal(await main.locator(".lr-first-owl").evaluate(el => el.getAnimations().length), 0);
  assert.equal(await main.locator("p").count(), 0);
  const provider = main.locator('[href="/settings/connections"]'), model = main.locator('[href="/settings/services"]');
  const first = await provider.boundingBox(), second = await model.boundingBox();
  assert(first.width === second.width && first.x === second.x && first.y + first.height < second.y);
  const initial = await (await page.request.get(origin + "/api/settings/catalog")).json();
  const catalog = initial.catalog;
  const saveCatalog = async () => assert((await page.request.put(origin + "/api/settings/catalog", { data: { catalog } })).ok());
  const modelStatus = async () => (await page.request.get(origin + "/leornian/first-run-model")).json();
  assert.deepEqual(await modelStatus(), { provider: false, model: false });
  const drawer = page.getByRole("dialog").first();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await provider.click();
  await drawer.waitFor();
  catalog.connections = [{ id: "onboarding-test", provider: "deepseek", name: "示例", api_key: "test-only", base_url: "https://example.invalid/v1" }];
  await saveCatalog();
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  await check(provider).waitFor();
  assert.equal(await check(model).count(), 0);
  assert.equal(await check(provider).locator("path").evaluate(el => getComputedStyle(el).animationName), "lr-first-ink");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await model.click();
  await drawer.waitFor();
  catalog.services.llm = { ...catalog.services.llm, active_profile_id: "setup", active_model_id: "setup-model",
    profiles: [{ id: "setup", name: "示例", binding: "deepseek", connection_id: "onboarding-test", models: [
      { id: "setup-model", name: "示例模型", model: "setup-test" },
    ] }] };
  await saveCatalog();
  await page.keyboard.press("Escape");
  await drawer.waitFor({ state: "hidden" });
  await check(model).waitFor();
  assert.deepEqual(await modelStatus(), { provider: true, model: true });
  assert.match(await next.innerText(), /进入学习空间|Enter workspace/);
  assert.equal(await check(model).locator("path").evaluate(el => getComputedStyle(el).animationName), "none");
  await capture("03-model");
  await next.click();
  await main.waitFor({ state: "hidden" });
  assert.equal(await saved(), "complete");
  assert.deepEqual(await grant(), { enabled: false });
  await go("/first-run");
  await step(/欢迎|Welcome/);
  await next.click();
  await step(/语言模型|Language model/);
  await check(provider).waitFor();
  catalog.connections[0].api_key = "";
  await saveCatalog();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await check(provider).waitFor({ state: "hidden" });
  assert.equal(await check(model).count(), 1);
  await active.getByRole("button", { name: /配置本机运行|Optional local setup/ }).click();
  await step(/本机运行|Local execution/);
  const wsl = row("Windows · WSL 2"), environment = row("环境配置");
  const install = wsl.getByRole("button", { name: "安装", exact: true });
  const configure = environment.getByRole("button", { name: "配置", exact: true });
  await configure.waitFor();
  await install.waitFor();
  await environment.getByText(/允许助手在对话中按需运行代码。运行前，请先打开桌面版/).waitFor();
  await capture("04-environment");
  await page.setViewportSize({ width: 360, height: 720 });
  const narrow = await environment.boundingBox();
  assert(narrow.x >= 0 && narrow.x + narrow.width <= 360 && (await wsl.boundingBox()).y < narrow.y);
  await page.setViewportSize({ width: 1280, height: 880 });
  await install.click();
  await wsl.getByText("wsl.exe --install --no-distribution", { exact: true }).waitFor();
  assert.equal(await check(wsl).count(), 0);
  assert.deepEqual(await grant(), { enabled: false });
  await page.reload({ waitUntil: "domcontentloaded" });
  await step(/本机运行|Local execution/);
  await next.click();
  await main.waitFor({ state: "hidden" });
  assert.equal(await saved(), "complete");
  assert.deepEqual(await grant(), { enabled: false });
  for (const path of ["/chat", "/learning/reading", "/co-writer"]) {
    await go(path);
    await page.locator(".dt-product-sidebar").waitFor();
    assert.equal(await main.count(), 0);
  }
  await go("/settings/workspace");
  await page.getByRole("link", { name: "打开设置引导" }).click();
  await step(/欢迎|Welcome/);
  assert.equal(await saved(), "complete");
  await next.click();
  await step(/语言模型|Language model/);
  await active.getByRole("button", { name: /配置本机运行|Optional local setup/ }).click();
  await step(/本机运行|Local execution/);
  await page.addInitScript(() => {
    window.actions = [];
    window.__TAURI_INTERNALS__ = { invoke: async (name, { action }) => {
      if (name !== "local_services") throw Error("Unexpected bridge");
      window.actions.push(action);
      if (action === "enable_wsl") return { requested: true, restart_required: true };
      if (action === "prepare_runner" && !window.runnerPermit) throw Error("Runner 准备失败");
      return {};
    } };
  });
  await page.reload({ waitUntil: "domcontentloaded" });
  await install.click();
  await wsl.getByText(/请重启/).waitFor();
  assert.equal(await check(wsl).count(), 0);
  assert.deepEqual(await page.evaluate(() => window.actions), ["enable_wsl"]);
  assert.deepEqual(await grant(), { enabled: false });
  detected = true;
  await page.reload({ waitUntil: "domcontentloaded" });
  await check(wsl).waitFor();
  await configure.click();
  await environment.getByText("Runner 准备失败").waitFor();
  assert.deepEqual(await grant(), { enabled: false });
  await page.evaluate(() => { window.runnerPermit = true; });
  await Promise.all([
    page.waitForResponse(response => response.url() === origin + "/leornian/chat-runner" &&
      response.request().method() === "PUT" && response.ok()),
    configure.click(),
  ]);
  assert.deepEqual(await grant(), { enabled: true });
  const environments = await (await page.request.get(origin + "/leornian/v1/execution-environments")).json();
  assert(environments.demands.some(demand => demand.plan_id === null && demand.requirement.recipe_id === "python-standard.v1"));
  assert.equal(await check(environment).count(), 0);
  assert.deepEqual(await page.evaluate(() => window.actions), ["prepare_runner", "prepare_runner"]);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const handoff = page.waitForFunction(() => {
    const row = [...document.querySelectorAll(".lr-first-row")].find(node => node.querySelector("strong")?.textContent === "环境配置");
    const choice = row?.querySelector(".lr-first-choice[inert]");
    return choice && getComputedStyle(choice).transform === "none" &&
      choice.getAnimations().some(animation => animation.transitionProperty === "opacity");
  });
  published = true;
  await handoff;
  await check(environment).waitFor();
  await environment.getByText(/助手现在可以在对话中按需运行代码/).waitFor();
  assert.equal(await configure.count(), 0);
  assert.equal(await environment.getByRole("button", { name: /关闭对话执行|Turn off chat execution/ }).count(), 0);
  assert((await page.request.put(origin + "/leornian/chat-runner", {
    headers: { Origin: origin }, data: { enabled: false },
  })).ok());
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await configure.waitFor();
  assert.deepEqual(await grant(), { enabled: false });
  await next.click();
  await page.waitForURL(url => url.pathname === "/chat");
  console.log("Web onboarding passed: bootstrap handoff, reduced motion, independent saved settings, browser install fallback, resume, skip, three surfaces, simulated native setup, readiness and revocation.");
} finally {
  await browser.close();
}
