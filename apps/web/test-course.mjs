// Run from test_web_browser.py against its isolated product shell and learner.
import assert from "node:assert/strict";
import http from "node:http";
import { once } from "node:events";
import { existsSync } from "node:fs";
import { createRequire } from "node:module";

const env = process.env;
assert(
  env.LEORNIAN_DT_BROWSER_TEST === "1" &&
    env.DT_TEST_ACTOR &&
    env.LEORNIAN_DT_STATE &&
    env.LEORNIAN_DT_OWNER_TOKEN,
);
const shell = new URL(`http://127.0.0.1:${Number(env.DT_TEST_SHELL_PORT||5184)}`),
  require = createRequire(import.meta.url);
const providerFlow = env.DT_TEST_PROVIDER_FLOW === "1";
const engineNotesFlow = env.DT_TEST_ENGINE_NOTES_FLOW === "1";
const dialogueTurn = env.DT_TEST_DIALOGUE_TURN;
assert(!["8088", "8089", "5184"].includes(shell.port), "use the isolated product shell");
const { chromium } = require("playwright");
const pendingRequests = new Set();
const modelConfigurationPath = "/leornian/v1/model-configuration";
const inboxPath = "/leornian/v1/notifications";
let modelReadBarrier, courseReadBarrier;
const proxy = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  // Exercise the built Next route, including its real module resolution and origin checks.
  const headers = { ...req.headers, host: shell.host };
  if (headers.origin === url.origin) headers.origin = shell.origin;
  const forward = http.request(shell, { path: req.url, method: req.method, headers }, async reply => {
    reply.on("error", () => res.end());
    if (req.method === "GET") {
      if (modelReadBarrier && url.pathname === modelConfigurationPath) await modelReadBarrier;
      if (courseReadBarrier && ["/leornian/v1/snapshot", inboxPath].includes(url.pathname))
        await courseReadBarrier;
    }
    if (res.destroyed) return reply.destroy();
    res.writeHead(reply.statusCode, reply.headers);
    res.flushHeaders();
    reply.pipe(res);
  });
  pendingRequests.add(forward);
  res.once("close", () => {
    forward.destroy();
    pendingRequests.delete(forward);
  });
  forward.on("error", () => {
    if (!res.headersSent) res.writeHead(502);
    res.end();
  });
  req.pipe(forward);
});
// The upstream development shell waits for its own HMR handshake before hydrating.
proxy.on("upgrade", (req, client, head) => {
  const upstream = http.request(new URL(req.url, shell), {
    headers: { ...req.headers, host: shell.host, origin: shell.origin },
  });
  upstream.on("upgrade", (r, server, extra) => {
    client.write(
      `HTTP/1.1 101 Switching Protocols\r\n${Object.entries(r.headers)
        .map(([k, v]) => `${k}: ${v}`)
        .join("\r\n")}\r\n\r\n`,
    );
    if (extra.length) client.write(extra);
    if (head.length) server.write(head);
    client.on("error", () => server.destroy());
    server.on("error", () => client.destroy());
    server.pipe(client).pipe(server);
  });
  upstream.on("error", () => client.destroy());
  upstream.end();
});
proxy.listen(0, "127.0.0.1");
await once(proxy, "listening");
const origin = `http://127.0.0.1:${proxy.address().port}`;
let browser, page;
const errors = [], navigation = [],
  traffic = [];
try {
  assert.equal((await fetch(shell, { redirect: "manual" })).headers.get("location"), "/programming/study");
  for (const path of ["/learning", "/learning/mastery", "/learning/mastery/old/sessions/review", "/mastery/old"]) {
    const previous = await fetch(new URL(path, shell), { redirect: "manual" });
    assert.equal(new URL(previous.headers.get("location"), shell).pathname, "/programming/study");
  }
  const previousNew = await fetch(new URL("/learning/new", shell), { redirect: "manual" });
  assert.equal(previousNew.headers.get("location"), "/programming/study#/c/new");
  for (const path of ["/api/modules", "/api/settings/ui", "/api/knowledge-bases/list"]) {
    const native = await fetch(new URL(path, shell));
    assert.equal(native.status, 200, path);
    assert.equal(native.headers.has("x-leornian-workspace"), false);
    assert.equal((await fetch(new URL(path, env.LEORNIAN_API_URL))).status, 403);
  }
  const runtime = await (await fetch(new URL("/leornian/service-status", shell))).json();
  assert.deepEqual(runtime, { ready: true, course: env.LEORNIAN_API_URL, frontend: shell.origin });
  await new Promise((resolve, reject) => {
    const url = new URL("/ws/knowledge-bases/receipt-test/progress?task_id=original", shell);
    url.protocol = "ws:";
    const ws = new WebSocket(url);
    const timeout = setTimeout(() => { ws.close(); reject(new Error("No workspace progress frame")); }, 5000);
    ws.onmessage = event => { clearTimeout(timeout); ws.close(); resolve(JSON.parse(event.data)); };
    ws.onerror = () => { clearTimeout(timeout); reject(new Error("Workspace WebSocket rejected")); };
  });
  const session = await fetch(origin + "/leornian/session", {
    method: "POST",
    headers: { Origin: origin },
  });
  assert.deepEqual(Object.keys(await session.clone().json()), ["actor"]);
  assert.equal((await session.json()).actor.id, env.DT_TEST_ACTOR);
  assert.equal(
    (
      await fetch(origin + "/leornian/session", {
        method: "POST",
        headers: { Origin: "http://elsewhere.invalid" },
      })
    ).status,
    403,
  );
  const unread = await (await fetch(origin + "/leornian/v1/notifications")).json();
  if (!providerFlow && !engineNotesFlow && !dialogueTurn) assert(
    unread.some((n) => n.state === "unread"),
    "isolated learner must have an unread update",
  );
  const edge = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
  browser = await chromium.launch({
    headless: true,
    executablePath:
      env.LEORNIAN_TEST_BROWSER ||
      (existsSync(chromium.executablePath())
        ? chromium.executablePath()
        : existsSync(edge)
          ? edge
          : undefined),
  });
  page = await browser.newPage({locale:"zh-CN",timezoneId:"Asia/Shanghai",reducedMotion:"no-preference"});
  page.setDefaultTimeout(16000);
  const go = (path) => page.goto(origin + path, { waitUntil: "domcontentloaded" });
  const frame = (title) => page.frameLocator(`iframe[title="${title}"]`);
  const sidebar = page.locator(".dt-product-sidebar");
  const shelf = name => sidebar.getByRole("tab", { name, exact: true });
  const bankTree = sidebar.getByRole("region", { name: "题库", exact: true });
  const openChat = async () => {
    await shelf("主页").click();
    await sidebar.getByRole("link", { name: "新建聊天", exact: true }).click();
  };
  const openInbox = async () => {
    await shelf("工作台").click();
    await sidebar.getByRole("link", { name: "教材更新", exact: true }).click();
  };
  const openStudy = async (id, planned = true) => {
    const entry = await fetch(`${origin}/leornian/v1/course-conversations/${id}`);
    assert.equal(entry.status, 200);
    const { title } = await entry.json();
    await shelf("主页").click();
    const history = sidebar.getByRole("region", { name: "历史记录" });
    await history.getByRole("tab", { name: "学习", exact: true }).click();
    const list = history.getByRole("tabpanel", { name: "学习", exact: true });
    const row = list.getByRole("button").filter({ has: page.getByText(title, { exact: true }) });
    await row.click();
    await page.waitForURL(url => url.pathname === "/programming/study" && url.hash === `#/c/${id}`);
    await row.and(list.locator('[aria-current="page"]')).waitFor();
    assert.equal(await row.getAttribute("data-history-kind") === "planning", !planned);
    await history.getByRole("tab", { name: "对话", exact: true }).click();
    const chats = history.getByRole("tabpanel", { name: "对话", exact: true });
    await chats.waitFor();
    assert.equal(await chats.getByText(title, { exact: true }).count(), 0);
    await history.getByRole("tab", { name: "全部", exact: true }).click();
  };
  async function uploadCourseNotes() {
    await page.locator(".dt-composer-surface").getByRole("button", { name: /^(Resources|资源)$/ }).click();
    const attach = page.getByRole("button", { name: /^(Attach files|上传附件)$/ });
    const [chooser] = await Promise.all([page.waitForEvent("filechooser"), attach.click()]);
    const uploadReservation = page.waitForResponse(response => response.request().method() === "POST" &&
      /^\/leornian\/v1\/material-demands\/[^/]+\/uploads$/.test(new URL(response.url()).pathname));
    await chooser.setFiles({ name: "course-notes.md", mimeType: "text/markdown",
      buffer: Buffer.from("# Python\nUse a loop to process each file.\n") });
    await page.getByRole("list", { name: "已选择的学习资料" }).getByText("已上传").waitFor();
    const reserved = await uploadReservation;
    assert(reserved.ok(), `attachment reservation: ${reserved.status()}`);
    const upload = reserved.request().postDataJSON().material;
    assert.equal(upload.authorized_use, true);
    assert.deepEqual([...upload.purposes].sort(),
      ["indexing", "item_author", "item_review", "lesson", "planning", "reference", "teaching"]);
    assert.equal(upload.use_until, null);
    assert.equal(upload.retain_until, null);
    return upload;
  }
  async function checkLostSubmit(path, text, failedReconnect = false) {
    const composer = page.locator(".dt-composer-surface");
    const editor = composer.locator("textarea");
    const send = composer.getByRole("button", { name: /^(Send|发送)$/ });
    const study = frame("课程学习");
    const preview = study.locator("[data-course-pending]");
    const bubble = study.locator('[data-chat-message-role="user"] [data-turn-bubble]').getByText(text, { exact: true });
    const waiting = preview.locator(".dt-model-trace");
    const posts = [];
    const receiptRoot = `${path.slice(0, path.lastIndexOf("/"))}/turn-requests/`;
    let recordSubmission, allowPost, allowRead;
    const attempted = new Promise(resolve => { recordSubmission = resolve; });
    const postGate = new Promise(resolve => { allowPost = resolve; });
    const readGate = new Promise(resolve => { allowRead = resolve; });
    await page.route(`**${receiptRoot}*`, async route => {
      await readGate;
      return failedReconnect ? route.abort("connectionreset") : route.continue();
    }, { times: 1 });
    await page.route(`**${path}`, async route => {
      if (route.request().method() !== "POST") return route.continue();
      posts.push(route.request());
      if (posts.length > 1) return route.continue();
      recordSubmission(route.request());
      await postGate;
      if (failedReconnect) return route.abort("connectionreset");
      const response = await route.fetch();
      assert(response.ok(), `course submission: ${response.status()}`);
      return route.abort("connectionreset");
    });
    await editor.fill(text);
    await send.click();
    const request = await attempted;
    await preview.locator("[data-turn-bubble]").getByText(text, { exact: true }).waitFor();
    assert.equal(await preview.locator('[data-course-entrance="user"]').evaluate(el => getComputedStyle(el).animationName),
      "course-message-enter");
    await waiting.waitFor();
    await composer.getByRole("button", { name: "停止等待", exact: true }).waitFor();
    assert.equal(await page.locator("[data-course-submission]").count(), 0);
    assert.equal(await editor.inputValue(), "");
    assert.equal(await send.count(), 0);
    const originalKey = request.headers()["idempotency-key"];
    assert(originalKey);
    let turnId;
    if (failedReconnect) {
      const lostRead = page.waitForEvent("requestfailed", { predicate: request =>
        new URL(request.url()).pathname === `${receiptRoot}${originalKey}` });
      allowRead();
      allowPost();
      await lostRead;
      assert(await waiting.isVisible());
      await preview.getByText("连接中断，无法确认消息是否已送达。", { exact: true }).waitFor();
      assert.equal(await waiting.count(), 0);
      assert.equal(posts.length, 1);
      await send.waitFor();
      assert(await send.isDisabled());
      assert.equal(await editor.inputValue(), "");
      assert.equal(await editor.evaluate((el, sentText) => Object.entries(el.ownerDocument.defaultView.sessionStorage)
        .some(([key, value]) => key.startsWith("leornian.native.composer:") && value === sentText), text), false);
      await editor.fill(text);
      const retry = page.waitForResponse(reply => reply.request().method() === "POST" &&
        new URL(reply.url()).pathname === path);
      await send.click();
      const receipt = await retry;
      assert(receipt.ok(), `manual retry: ${receipt.status()} ${await receipt.text()}`);
      turnId = (await receipt.json()).turn_id;
      assert.equal(posts.length, 2);
      assert.equal(posts[1].headers()["idempotency-key"], originalKey);
      assert.deepEqual(posts[1].postDataJSON(), request.postDataJSON());
    } else {
      const receipt = page.waitForResponse(reply => reply.request().method() === "GET" &&
        new URL(reply.url()).pathname === `${receiptRoot}${originalKey}`);
      allowRead();
      allowPost();
      const original = await receipt;
      assert(original.ok());
      turnId = (await original.json()).turn_id;
      assert.equal(posts.length, 1);
    }
    await study.locator(`[id="turn-${turnId}:user"] [data-turn-bubble]`).getByText(text, { exact: true }).waitFor();
    await preview.waitFor({ state: "hidden" });
    assert.equal(await bubble.count(), 1);
    await page.waitForFunction(() => document.querySelector(".dt-composer-surface textarea")?.value === "");
    await page.unroute(`**${path}`);
    return request.postDataJSON();
  }
  async function checkOpenMenu(select) {
    const original = await select.inputValue();
    await select.scrollIntoViewIfNeeded();
    await select.press("Space");
    const appearance = await select.evaluate(el => {
      const style = getComputedStyle(el), picker = getComputedStyle(el, "::picker(select)");
      const chosen = el.selectedOptions[0], row = getComputedStyle(chosen), rect = chosen.getBoundingClientRect();
      const rows = Array.from(el.options, option => option.getBoundingClientRect()).filter(bounds => bounds.height);
      const gap = parseFloat(style.getPropertyValue("--dt-entry-gap"));
      const view = el.ownerDocument.defaultView;
      const frame = view.frameElement, frameRect = frame?.getBoundingClientRect();
      const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
      const canvas = el.ownerDocument.createElement("canvas").getContext("2d");
      const color = value => { canvas.fillStyle = value.trim(); return canvas.fillStyle; };
      return {
        open: el.matches(":open") && picker.appearance === "base-select",
        spaced: gap > 0 && rows.length > 0 && rows.slice(1).every((bounds, index) => bounds.top - rows[index].bottom >= gap - 0.1),
        quietTrigger: style.outlineStyle === "none" &&
          (parseFloat(style.borderWidth) === 0 || color(style.borderColor) !== color(style.getPropertyValue("--primary"))),
        menu: color(picker.backgroundColor) === color(style.getPropertyValue("--popover")) &&
          parseFloat(picker.borderRadius) > 0 && picker.boxShadow !== "none",
        item: parseFloat(row.borderRadius) > 0 && color(row.color) !== color(picker.backgroundColor)
          && getComputedStyle(chosen, "::checkmark").order === "1",
        visible: rect.height >= 30 && rect.left >= -1 && rect.right <= view.innerWidth + 1
          && rect.top >= -1 && rect.bottom <= view.innerHeight + 1 && el.ownerDocument.elementFromPoint(x, y) === chosen
          && (!frame || frame.ownerDocument.elementFromPoint(x + frameRect.left, y + frameRect.top) === frame),
      };
    });
    assert.deepEqual(appearance, { open: true, spaced: true, quietTrigger: true, menu: true, item: true, visible: true });
    await page.keyboard.press("ArrowDown");
    assert(await select.evaluate(el => {
      const active = el.querySelector("option:focus");
      return active && getComputedStyle(active).backgroundColor !== "rgba(0, 0, 0, 0)";
    }), "arrow navigation highlights a menu item");
    await page.keyboard.press("Escape");
    assert.equal(await select.evaluate(el => el.matches(":open")), false);
    assert(await select.evaluate(el => {
      const style = getComputedStyle(el);
      return el.matches(":focus-visible") && style.outlineStyle === "solid" && parseFloat(style.outlineWidth) > 0;
    }), "keyboard focus is visible on the closed trigger");
    assert.equal(await select.inputValue(), original, "Escape leaves the current selection intact");
  }
  const fitsContent = (title) => page.waitForFunction(title => {
    const element = [...document.querySelectorAll("iframe")].find(f => f.title === title);
    const root = element?.contentDocument?.getElementById("root");
    return root?.children.length && Math.abs(root.getBoundingClientRect().height - element.clientHeight) <= 1;
  }, title);
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("framenavigated", f => {
    const u = new URL(f.url());
    if (u.origin === origin) navigation.push(`${f.parentFrame() ? "pane" : "page"} ${u.pathname}${u.search}${u.hash}`);
  });
  page.on("response", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/leornian/") || r.status() >= 400)
      traffic.push(`${r.status()} ${url.pathname}`);
  });
  if (dialogueTurn) {
    await page.addInitScript(() => {
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: { writeText: async text => { document.documentElement.dataset.copiedText = text; } },
      });
    });
    const studyPath = `/programming/study#/c/${env.DT_TEST_CONVERSATION}`;
    await go(studyPath);
    const study = frame("课程学习");
    const user = study.locator(`[id="turn-${dialogueTurn}:user"] [data-turn-bubble]`);
    await user.getByText("Introduce this practice without answering it.", { exact: true }).waitFor();
    const reply = study.locator(`[id="turn-${dialogueTurn}:assistant"]`);
    await reply.locator(".md-renderer.learning-text").getByText("Try the displayed practice.", { exact: true }).waitFor();
    assert.equal(await reply.locator('[data-course-entrance="assistant"]').evaluate(el => getComputedStyle(el).animationName),
      "course-message-enter");

    const notebookName = "学习对话收藏测试";
    const collection = await page.request.post(`${origin}/api/notebooks`, { data: { name: notebookName } });
    assert.equal(collection.ok(), true);
    const { notebook } = await collection.json();
    await page.getByRole("button", { name: "保存到收藏夹", exact: true }).click();
    const favorite = page.getByRole("dialog", { name: "保存到收藏夹" });
    await favorite.getByText("Introduce this practice without answering it.", { exact: true }).waitFor();
    await favorite.getByText("Try the displayed practice.", { exact: true }).waitFor();
    await favorite.getByRole("button", { name: new RegExp(notebookName) }).click();
    await favorite.getByRole("button", { name: "保存", exact: true }).click();
    await favorite.waitFor({ state: "hidden" });
    const saved = await (await page.request.get(`${origin}/api/notebooks/${notebook.id}`)).json();
    const [record] = saved.records;
    assert.equal(record.metadata.session_id, env.DT_TEST_CONVERSATION);
    assert.match(record.output, /Try the displayed practice\./);
    assert.doesNotMatch(record.output, /再选择一个容易验证的例子/);
    await go(`/notebooks/${encodeURIComponent(notebook.id)}?record=${encodeURIComponent(record.id)}`);
    await page.getByRole("button", { name: "打开学习对话", exact: true }).click();
    await page.waitForURL(url => url.pathname + url.hash === studyPath);

    const viewer = page.locator('.dt-viewer-panel[data-open="true"]');
    await page.getByRole("button", { name: "笔记", exact: true }).click();
    await viewer.getByRole("button", { name: "创建笔记", exact: true }).waitFor();
    await viewer.getByRole("button", { name: "关闭查看器", exact: true }).click();
    await page.locator('button[aria-label="活动"]').click();
    await viewer.getByRole("button", { name: "关闭查看器", exact: true }).click();
    await viewer.waitFor({ state: "hidden" });
    console.log("OK: study favorites save and reopen the source, Markdown notes and activity open from the header");

    const footer = reply.locator("[data-reply-footer]");
    await footer.getByRole("button", { name: "复制", exact: true }).click();
    await footer.getByRole("button", { name: "已复制", exact: true }).waitFor();
    assert.equal(await study.locator("html").getAttribute("data-copied-text"), "Try the displayed practice.");
    assert.equal(await footer.getByRole("button", { name: "朗读", exact: true }).count(), 0);
    assert.equal(await footer.getByRole("combobox", { name: "播放速度" }).count(), 0);
    const usage = footer.getByRole("button", { name: /缓存命中率 40\.0%/ });
    await usage.click();
    const usagePopup = study.getByRole("dialog", { name: "用量与性能" });
    await usagePopup.getByText(Number(env.DT_TEST_DIALOGUE_TOKENS).toLocaleString("zh-CN"), { exact: true }).waitFor();
    await usagePopup.getByRole("button", { name: "当前会话" }).click();
    await usagePopup.getByRole("button", { name: "本轮对话" }).click();
    await page.keyboard.press("Escape");
    await usagePopup.waitFor({ state: "hidden" });
    assert.equal(await usage.getAttribute("aria-expanded"), "false");
    const elapsed = /^\d+[smh](?: \d+[sm])?$/;
    const thinking = reply.getByRole("button", { name: /^活动 · \d/ });
    assert.match((await thinking.innerText()).trim(), elapsed);
    assert.equal(await thinking.getAttribute("aria-expanded"), "false");
    await thinking.click();
    assert.equal(await thinking.getAttribute("aria-expanded"), "true");
    const exploring = reply.getByRole("button", { name: /^正在探索/ });
    const reasoningDetail = reply.locator(".md-renderer").getByText("再选择一个容易验证的例子。", { exact: true });
    await exploring.click();
    await reasoningDetail.waitFor();
    await go(`/programming/study#/c/${env.DT_TEST_CONVERSATION}`);
    await thinking.waitFor();
    assert.equal(await thinking.getAttribute("aria-expanded"), "true");
    await exploring.click();
    await reasoningDetail.waitFor();
    await reply.getByRole("radio", { name: "practice_1 option A" }).waitFor();
    const queued = study.locator(`[data-live-message="${env.DT_TEST_QUEUED_TURN}:assistant"]`);
    const queuedTime = queued.locator(".dt-model-trace").getByText(elapsed, { exact: true });
    await queuedTime.waitFor();
    assert.equal(await queued.getByText("导师正在回复…", { exact: true }).count(), 0);
    assert.equal(await page.getByRole("button", { name: /^填入追问/ }).count(), 0);
    assert.equal(await queued.locator("[data-reply-footer]").count(), 0);
    const composer = page.locator(".dt-composer-surface");
    const stopButton = composer.getByRole("button", { name: /^(Stop generating|停止生成)$/ });
    const sendButton = composer.getByRole("button", { name: /^(Send|发送)$/ });
    const draftEditor = composer.locator("textarea");
    const draft = "我还有一个关于循环的问题。";
    await stopButton.waitFor();
    assert.equal(await sendButton.count(), 0);
    assert.equal(await queued.getByRole("button", { name: /停止回复|停止等待|停止生成/ }).count(), 0);
    assert.equal(await study.getByText("教学控制", { exact: true }).count(), 0);
    assert.equal(await study.getByText("解题步骤与会话记录", { exact: true }).count(), 0);
    assert.equal(await page.getByRole("button", { name: "任务与回执" }).count(), 0);
    assert.equal(await study.getByRole("complementary", { name: "任务右侧栏" }).count(), 0);
    assert.equal(await page.getByRole("button", { name: "核对提交结果" }).count(), 0);
    const routeToggle = page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)');
    const routeTab = viewer.getByRole("button", { name: "路线与节点", exact: true });
    const routeOutline = viewer.getByRole("region", { name: "路线与节点", exact: true });
    const outlinePoint = routeOutline.getByRole("listitem").first();
    await routeToggle.click();
    await outlinePoint.waitFor();
    assert.equal(await routeTab.getAttribute("aria-pressed"), "true");
    assert.equal(await routeOutline.locator("li :is(button, a[href])").count(), 0);
    const portfolioCourse = await routeOutline.getByRole("heading", { level: 2 }).first().innerText();
    assert.equal(await routeOutline.getByText(/学习记录|我的复盘|本节点的 AI 帮助/).count(), 0);
    const portfolioTab = viewer.getByRole("button", { name: "课程作品", exact: true });
    const portfolio = page.locator('[role="dialog"][popover="manual"][aria-modal="true"]');
    await portfolioTab.click();
    await portfolio.getByRole("button", { name: "创建作品" }).waitFor();
    assert.equal(await viewer.evaluate(el => !!el.closest("[inert]")), true);
    await portfolio.getByRole("button", { name: "创建作品" }).click();
    await portfolio.getByLabel("作品名称").fill("边界条件说明");
    await portfolio.getByLabel("作品正文").fill("### 循环次数\n\n对长度为 $n$ 的列表，遍历每个元素一次。\n\n$$T(n) = n$$\n\n| 输入 | 遍历次数 |\n| --- | --- |\n| 空列表 | 0 |\n| 三个元素 | 3 |");
    await portfolio.getByRole("button", { name: "预览", exact: true }).click();
    await portfolio.locator(".katex-display").waitFor();
    await portfolio.getByRole("cell", { name: "空列表" }).waitFor();
    await portfolio.getByRole("button", { name: "编辑", exact: true }).click();
    await portfolio.getByLabel("作品正文").fill("用普通列表检查筛选结果。");
    await portfolio.getByRole("button", { name: "关闭作品" }).click();
    await portfolio.waitFor({ state: "hidden" });
    await portfolioTab.click();
    await portfolio.getByText("边界条件说明", { exact: true }).click();
    assert.equal(await portfolio.getByLabel("作品正文").inputValue(), "用普通列表检查筛选结果。");
    const saveVersion = portfolio.getByRole("button", { name: "保存新版本" });
    await saveVersion.click();
    await portfolio.getByRole("button", { name: "继续修改" }).click();
    assert.equal(await portfolio.getByLabel("作品正文").inputValue(), "用普通列表检查筛选结果。");
    await portfolio.getByLabel("作品正文").fill("加入空列表，预期筛选结果为空。");
    await portfolio.getByText("附注与来源", { exact: true }).click();
    await portfolio.getByLabel("版本说明").fill("补充空列表测试");
    await saveVersion.click();
    await portfolio.getByRole("combobox", { name: "对比版本" }).selectOption({ index: 1 });
    await portfolio.getByText("用普通列表检查筛选结果。", { exact: true }).waitFor();
    await portfolio.getByText("加入空列表，预期筛选结果为空。", { exact: true }).waitFor();
    await portfolio.getByText("附注与来源", { exact: true }).click();
    await portfolio.getByText("补充空列表测试", { exact: true }).waitFor();
    await portfolio.getByRole("combobox", { name: "评阅范围" }).selectOption("course");
    await portfolio.getByRole("button", { name: "提交 AI 评阅" }).waitFor();
    await portfolio.getByRole("button", { name: "关闭作品" }).click();
    await portfolio.waitFor({ state: "hidden" });
    assert.equal(await routeTab.getAttribute("aria-pressed"), "true");
    assert.equal(await page.getByRole("complementary", { name: "课程路线" }).count(), 0);
    assert.equal(await study.getByRole("region", { name: "学习路线与课时" }).count(), 0);
    assert(await queued.isVisible());
    await viewer.getByRole("button", { name: "笔记", exact: true }).click();
    await viewer.getByRole("button", { name: "创建笔记", exact: true }).waitFor();
    assert.equal(await routeTab.getAttribute("aria-pressed"), "false");
    assert.equal(await routeOutline.isVisible(), false);
    await viewer.getByRole("button", { name: "活动", exact: true }).click();
    await routeOutline.waitFor({ state: "hidden" });
    assert.equal(await viewer.getByRole("button", { name: "返回对话", exact: true }).count(), 0);
    await routeTab.click();
    await outlinePoint.waitFor();
    await viewer.getByRole("button", { name: "关闭查看器", exact: true }).click();
    await viewer.waitFor({ state: "hidden" });

    await routeToggle.click();
    await outlinePoint.waitFor();
    const coursePicker = page.getByRole("combobox", { name: "学习会话", exact: true });
    await coursePicker.selectOption("new");
    await page.waitForURL(url => url.hash === "#/c/new");
    await viewer.waitFor({ state: "hidden" });
    await routeToggle.click();
    await routeOutline.getByText("在对话中讨论学习目标，路线将在这里显示。").waitFor();
    assert.equal(await portfolioTab.count(), 0);
    assert.equal(await viewer.getByRole("button", { name: /^(活动|笔记)$/ }).count(), 0);
    await coursePicker.selectOption(env.DT_TEST_CONVERSATION);
    await page.waitForURL(url => url.pathname + url.hash === studyPath);
    await queued.waitFor();
    await viewer.waitFor({ state: "hidden" });
    const acceptedTurnPosts = [];
    const watchResends = request => {
      if (request.method() === "POST" &&
        new URL(request.url()).pathname === `/leornian/v1/conversations/${env.DT_TEST_CONVERSATION}/turns`) {
        acceptedTurnPosts.push(request);
      }
    };
    page.on("request", watchResends);
    await page.context().setOffline(true);
    const replyConnection = queued.locator('[data-reply-connection="reconnecting"]');
    await composer.getByRole("button", { name: "停止等待", exact: true }).waitFor();
    assert(await queuedTime.isVisible());
    await replyConnection.getByText("连接中断，正在重新连接…", { exact: true }).waitFor();
    await draftEditor.fill(draft);
    await page.waitForTimeout(6500);
    assert(await replyConnection.isVisible(), "accepted replies keep reconnecting beyond the submission grace");
    assert.equal(await sendButton.count(), 0);
    await page.context().setOffline(false);
    await stopButton.waitFor();
    await queued.locator("[data-reply-connection]").waitFor({ state: "hidden" });
    await queuedTime.waitFor();
    assert.equal(await draftEditor.inputValue(), draft);
    const cancelPath = "**/leornian/v1/runs/*/cancel";
    await page.route(cancelPath, route => route.abort("connectionreset"), { times: 1 });
    await stopButton.click();
    const cancelError = page.getByRole("alert").getByText(/无法确认回复是否已停止/);
    await cancelError.waitFor();
    assert(await stopButton.isEnabled());
    assert.equal(await study.locator('[data-reply-outcome="cancelled"]').count(), 0);

    let confirmStop;
    const stopGate = new Promise(resolve => { confirmStop = resolve; });
    await page.route(cancelPath, async route => { await stopGate; await route.continue(); }, { times: 1 });
    const stop = page.waitForResponse(reply => reply.request().method() === "POST" &&
      /^\/leornian\/v1\/runs\/[^/]+\/cancel$/.test(new URL(reply.url()).pathname));
    await stopButton.click();
    const stopping = composer.getByRole("button", { name: "正在停止…", exact: true });
    await stopping.waitFor();
    assert(await stopping.isDisabled());
    assert.equal(await sendButton.count(), 0);
    confirmStop();
    const stopped = await stop;
    assert(stopped.ok());
    const receipt = await stopped.json();
    assert.equal(receipt.turn_id, env.DT_TEST_QUEUED_TURN);
    assert.equal(receipt.status, "cancelled");
    await queued.waitFor({ state: "hidden" });
    const cancelledReply = study.locator(`[id="turn-${env.DT_TEST_QUEUED_TURN}:assistant"]`);
    await cancelledReply.locator('[data-reply-outcome="cancelled"]').getByText("已停止", { exact: true }).waitFor();
    await sendButton.and(composer.locator("button:enabled")).waitFor();
    assert.equal(await draftEditor.inputValue(), draft);
    page.off("request", watchResends);
    assert.equal(acceptedTurnPosts.length, 0);
    await checkLostSubmit(`/leornian/v1/conversations/${env.DT_TEST_CONVERSATION}/turns`,
      "请解释这个循环的结束条件。", true);
    await stopButton.waitFor();
    console.log("OK: DT composer distinguishes stop failure, stopping, and confirmed stop; the draft is retained");
    console.log("OK: an accepted reply reconnects beyond 6 seconds; an unconfirmed submission times out without a draft or replay");
    console.log("OK: the read-only outline shares the DT viewer with notes and activity and follows the current conversation");

    const sourceConversation = `/leornian/v1/conversations/${env.DT_TEST_SOURCE_CONVERSATION}`;
    const unknownCancelPath = `/leornian/v1/runs/${env.DT_TEST_UNKNOWN_RUN}/cancel`;
    const unknownWrites = [];
    const watchUnknown = request => {
      const path = new URL(request.url()).pathname;
      if (request.method() === "POST" &&
        [unknownCancelPath, `${sourceConversation}/turns`, `${sourceConversation}/plan-requests`].includes(path)) {
        unknownWrites.push(path);
      }
    };
    page.on("request", watchUnknown);
    await go(`/programming/study#/c/${env.DT_TEST_SOURCE_CONVERSATION}`);
    const unfinished = study.locator(`[data-live-message="${env.DT_TEST_UNKNOWN_TURN}:assistant"]`);
    const outcome = unfinished.locator('[data-reply-outcome="blocked_unknown"]');
    await outcome.getByText("未收到完整回复。", { exact: true }).waitFor();
    await unfinished.getByRole("button", { name: /^回复未完成/ }).click();
    const unknownStep = unfinished.getByText("结果未知", { exact: true });
    await unknownStep.waitFor();
    assert(await unknownStep.evaluate(step => {
      const message = step.closest("article");
      return Boolean(step.compareDocumentPosition(message.querySelector("[data-reply-outcome]")) &
        Node.DOCUMENT_POSITION_FOLLOWING);
    }));
    assert.equal(await composer.getByRole("button", { name: /停止生成|停止等待|Stop generating/ }).count(), 0);
    const original = study.locator(`[id="turn-${env.DT_TEST_UNKNOWN_TURN}:user"] [data-turn-bubble]`);
    const originalText = (await original.innerText()).trim();
    await draftEditor.fill(originalText);
    await sendButton.click();
    await page.getByText("这条消息已提交，请查看原回复。", { exact: true }).waitFor();
    assert.equal(await draftEditor.inputValue(), originalText);
    assert.deepEqual(unknownWrites, []);
    const reference = study.getByRole("button", { name: "阅读并定位引用", exact: true });
    const sourceRead = page.waitForResponse(reply => reply.request().method() === "GET" &&
      new URL(reply.url()).pathname.endsWith("/sources/citation"));
    await reference.click();
    assert((await sourceRead).ok());
    const source = study.getByRole("region", { name: "引用原文" });
    await source.locator("mark").waitFor();
    assert.equal(await source.locator("mark").textContent(), env.DT_TEST_SOURCE_TEXT);
    assert.equal(await study.getByRole("complementary", { name: "教材右侧栏" }).count(), 0);
    assert.equal(await page.getByRole("button", { name: "教材与授权" }).count(), 0);
    await source.getByRole("button", { name: "收起原文" }).click();
    await source.waitFor({ state: "hidden" });
    assert(await reference.evaluate(button => button === button.ownerDocument.activeElement));
    console.log("OK: exact source opens beneath its citation and closes without a materials sidebar");
    const upload = await uploadCourseNotes();
    assert.equal(upload.goal_id, env.DT_TEST_SOURCE_GOAL);
    console.log("OK: composer attaches a new file to the current course for all seven purposes");
    const planningText = "请先规划一个读懂循环的短路线。";
    const planPath = `${sourceConversation}/plan-requests`;
    const planInput = await checkLostSubmit(planPath, planningText);
    assert.equal(planInput.text, planningText);
    page.off("request", watchUnknown);
    assert.deepEqual(unknownWrites, [unknownCancelPath, planPath]);
    console.log("OK: unknown reply shows below thinking and restores Send without resubmitting the original");
    console.log("OK: the provisional message becomes exactly one durable message after an exact readback");

    await go("/programming/study#/c/new");
    const goal = "学习用 JavaScript 操作网页表单";
    await draftEditor.waitFor();
    const goalPosts = [];
    const watchGoal = request => {
      if (request.method() === "POST" && new URL(request.url()).pathname === "/leornian/v1/goals") goalPosts.push(request);
    };
    page.on("request", watchGoal);
    await page.context().setOffline(true);
    const expiredGoal = "我想学习用 JavaScript 检查表单";
    await draftEditor.fill(expiredGoal);
    await sendButton.click();
    const pendingGoal = study.locator("[data-course-pending]");
    await pendingGoal.locator("[data-turn-bubble]").getByText(expiredGoal, { exact: true }).waitFor();
    await pendingGoal.getByText("连接中断，无法确认消息是否已送达。", { exact: true }).waitFor();
    await sendButton.waitFor();
    assert(await sendButton.isDisabled());
    assert.equal(await draftEditor.inputValue(), "");
    assert.equal(goalPosts.length, 0);
    await page.context().setOffline(false);
    await page.reload({ waitUntil: "domcontentloaded" });
    await draftEditor.waitFor();
    assert.equal(await draftEditor.inputValue(), "");
    assert.equal(goalPosts.length, 0);
    await page.context().setOffline(true);
    await draftEditor.fill(goal);
    await sendButton.click();
    await study.locator("[data-course-pending] [data-turn-bubble]").getByText(goal, { exact: true }).waitFor();
    await pendingGoal.locator(".dt-model-trace").waitFor();
    assert.equal(goalPosts.length, 0);
    const goalReceipt = page.waitForResponse(response => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/leornian/v1/goals");
    await page.context().setOffline(false);
    assert((await goalReceipt).ok());
    assert.equal(goalPosts.length, 1);
    page.off("request", watchGoal);
    console.log("OK: the first offline message is visible and its first POST waits for connectivity");
    await go("/settings/progress");
    const courseRow = page.locator("details").filter({ has: page.locator("summary", { hasText: portfolioCourse }) }).last();
    await courseRow.locator("summary").first().click();
    await courseRow.getByRole("button", { name: "学习记录", exact: true }).click();
    await courseRow.getByRole("combobox", { name: "查看节点" }).selectOption("loops");
    await courseRow.getByText(/作品第 2 版 · 待评阅/).waitFor();
    await courseRow.getByText("尚缺独立检验证据", { exact: true }).waitFor();
    assert.equal(await courseRow.getByText(/我的复盘|本节点的 AI 帮助/).count(), 0);
    console.log("OK: portfolio versions survive tab changes and appear in read-only learning records");
    await go("/settings/handbook");
    const handbook = page.locator("section").filter({
      has: page.getByRole("heading", { name: "路线导师手册", exact: true }),
    }).last();
    await handbook.getByRole("combobox", { name: "选择学习路线" }).selectOption(env.DT_TEST_HANDBOOK_PLAN);
    const strategy = handbook.getByRole("article").filter({ hasText: "先让学员预测循环输出。" });
    await strategy.getByText("依据与来源").click();
    await strategy.getByText(/学员反馈这次讲解/).waitFor();
    await strategy.getByText(/「displayed practice」/).waitFor();
    await strategy.getByRole("button", { name: "纠正", exact: true }).click();
    await strategy.getByLabel("纠正内容").fill("先对照两个循环的边界。");
    await strategy.getByRole("button", { name: "保存纠正" }).click();
    await handbook.getByText("先对照两个循环的边界。", { exact: true }).waitFor();
    await handbook.getByRole("button", { name: "停用自动整理" }).click();
    await handbook.getByRole("button", { name: "启用自动整理" }).waitFor();
    await handbook.getByRole("button", { name: "移除", exact: true }).click();
    await handbook.getByRole("button", { name: "确认移除" }).click();
    await handbook.getByText("这条路线还没有手册记录。", { exact: true }).waitFor();
    console.log("OK: route handbook shows the original vote and accepts corrections, pause and removal");
  } else if (engineNotesFlow) {
    await go("/settings/knowledge");
    const parser = page.getByLabel("文档解析方式", { exact: true });
    const strategy = page.getByLabel("检索策略", { exact: true });
    const retriever = page.getByLabel("知识检索引擎", { exact: true });
    const advanced = page.locator("details.dt-preferences-advanced").filter({ has: retriever }).first();
    assert.equal(await parser.inputValue(), "auto");
    await checkOpenMenu(parser);
    await advanced.locator(":scope > summary").click();
    await advanced.getByText(/课程资料 \d+ 份，关键词索引/).waitFor();
    await retriever.evaluate(element => element.scrollIntoView({ block: "center", behavior: "instant" }));
    await checkOpenMenu(retriever);
    const searchSettings = "/leornian/v1/rag/settings";
    for (const [selector, value] of [[parser, "liteparse"], [retriever, "pageindex"], [strategy, "lexical"]]) {
      const saved = page.waitForResponse(r => r.url().endsWith(searchSettings) && r.request().method() === "PATCH");
      await selector.selectOption(value);
      assert((await saved).ok());
      await page.getByText("已保存。", { exact: true }).waitFor();
    }
    await page.reload();
    assert.equal(await parser.inputValue(), "liteparse");
    assert.equal(await retriever.inputValue(), "pageindex");
    assert.equal(await strategy.inputValue(), "lexical");
    await go("/programming/toolkit");
    const kit = frame("学习手册");
    await kit.getByRole("button", { name: "笔记", exact: true }).click();
    await kit.getByLabel("选择笔记").selectOption({ label: "私密标题" });
    const editor = kit.getByLabel("笔记正文");
    const before = await editor.inputValue();
    await kit.getByText("按段审阅修改建议", { exact: true }).click();
    await editor.evaluate(el => {
      const text = "这里读出值。", start = el.value.indexOf(text);
      el.setSelectionRange(start, start + text.length);
    });
    await kit.getByRole("button", { name: "使用正文中的选区" }).click();
    await kit.getByLabel("给导师的修改要求（可选）").fill("说清楚读的是字典");
    await kit.getByRole("button", { name: "请导师起草" }).click();
    await kit.getByText("按键读取字典里的值。", { exact: true }).waitFor();
    assert.equal(await editor.inputValue(), before);
    await kit.getByRole("button", { name: "接受修改" }).click();
    await kit.getByText("按键读取字典里的值。", { exact: true }).waitFor({ state: "hidden" });
    assert.equal(await editor.inputValue(), before.replace("这里读出值。", "按键读取字典里的值。"));
    console.log("OK: course engines persist, DT pickers have one outline, tutor edits only the accepted selection");
  } else if (providerFlow) {
    const { checkProviderCourseService } = await import("./test-provider-service.mjs");
    await checkProviderCourseService(page, origin);
  } else if (env.DT_TEST_CACHE_PLAN) {
    const historyPath = `/leornian/v1/conversations/${env.DT_TEST_CONVERSATION}/history`;
    const directoryPath = `/leornian/v1/plans/${env.DT_TEST_CACHE_PLAN}/question-bank`;
    const studyAddress = `/programming/study#/c/${env.DT_TEST_CONVERSATION}`;
    const reads = [inboxPath, directoryPath, historyPath];
    await Promise.all([
      ...reads.map(path => page.waitForResponse(response => response.ok()
        && new URL(response.url()).pathname === path && !!response.request().frame().parentFrame())),
      go(studyAddress),
    ]);
    assert(!traffic.some(entry => / \/leornian\/v[12]\/(?:packs|material-update-offers)\//.test(entry)),
      "idle reads do not request questions, generation or update details");
    const repeatedReads = [];
    const captureWarmRead = request => {
      const { pathname } = new URL(request.url());
      if (request.frame().parentFrame() && [...reads, "/leornian/v1/snapshot"].includes(pathname))
        repeatedReads.push(pathname);
    };
    page.on("request", captureWarmRead);
    const inbox = frame("教材更新"), savedUpdate = inbox.getByRole("article").getByText("未读", { exact: true });
    await openInbox();
    await savedUpdate.waitFor();
    assert.equal(await inbox.getByText("正在读取教材更新…", { exact: true }).count(), 0);
    await openStudy(env.DT_TEST_CONVERSATION);
    await page.waitForURL(url => url.pathname + url.hash === studyAddress);
    await frame("课程学习").locator(".course-transcript").waitFor({ state: "attached" });
    await shelf("题库").click();
    await bankTree.getByRole("button", { name: "Iteration", exact: true, expanded: false }).click();
    const nodeTitle = "1. Iteration";
    const iteration = bankTree.getByRole("button", { name: nodeTitle, exact: true });
    await iteration.waitFor();
    assert.equal(new URL(page.url()).pathname + new URL(page.url()).hash, studyAddress, "opening the directory keeps the conversation visible");
    await iteration.click();
    await page.waitForURL(url => url.pathname === "/programming/bank" && url.hash.includes("bankNode=iteration"));
    await frame("题库").getByRole("heading", { name: nodeTitle, exact: true }).waitFor();
    await page.getByRole("button", { name: "返回会话", exact: true }).click();
    await page.waitForURL(url => url.pathname + url.hash === studyAddress);
    await shelf("主页").and(page.locator('[aria-selected="true"]')).waitFor();
    await openInbox();
    await savedUpdate.waitFor();
    page.off("request", captureWarmRead);
    assert.deepEqual(repeatedReads, [], "unchanged notifications, directories and conversation history are reused");
    console.log("OK: idle reads warm nodes and notifications; navigation reuses them without a loading state");

    const inboxDocument = await inbox.locator("html").evaluate(el => el.ownerDocument.defaultView.performance.timeOrigin);
    await page.evaluate(() => {
      Object.defineProperty(Element.prototype, "moveBefore", { configurable: true, value: undefined });
    });
    const resumeRead = Promise.withResolvers();
    try {
      await openChat();
      await page.waitForURL(url => url.pathname === "/chat");
      await page.locator('iframe[title="教材更新"]').waitFor({ state: "detached" });
      courseReadBarrier = resumeRead.promise;
      await Promise.all([
        page.waitForRequest(request => new URL(request.url()).pathname === "/leornian/v1/snapshot"),
        openInbox(),
      ]);
      await savedUpdate.waitFor();
      const reopened = await inbox.locator("html").evaluate(el => el.ownerDocument.defaultView.performance.timeOrigin);
      assert.notEqual(reopened, inboxDocument, "the iframe document was recreated");
      assert.equal(await inbox.getByText(/正在读取(课程|教材更新)…/).count(), 0);
    } finally {
      resumeRead.resolve();
      courseReadBarrier = undefined;
    }
    console.log("OK: rebuilt course iframe shows the retained inbox before fresh reads finish");

    await openStudy(env.DT_TEST_PLANNING_CONVERSATION, false);
    await shelf("工作台").click();
    const workbench = sidebar.getByRole("tabpanel", { name: "工作台" });
    const favorites = workbench.getByRole("link", { name: "收藏", exact: true });
    await favorites.waitFor();
    assert.deepEqual(await workbench.getByRole("link").allTextContents(),
      ["日历", "看板", "笔记本", "阅读", "收藏", "知识中心", "教材更新"]);
    await favorites.click();
    await page.waitForURL(url => url.pathname === "/notebooks");

    await openStudy(env.DT_TEST_CONVERSATION);
    await page.waitForFunction(id => document.querySelector('iframe[title="课程学习"]')?.courseStudy?.conversation === id,
      env.DT_TEST_CONVERSATION);
    await page.locator('button[aria-label="路线与节点"]:not(.dt-viewer-panel button)').click();
    const activeOutline = page.getByRole("group", { name: "路线详情" });
    const newTitle = "调整后的路线";
    const overlap = await activeOutline.evaluate((previous, title) => {
      const iframe = document.querySelector('iframe[title="课程学习"]');
      const original = iframe.courseStudy;
      const { outline } = original;
      const outgoing = previous.closest("[data-sliding-pane]");
      const stage = outgoing.parentElement;
      const confirmation = stage.nextElementSibling;
      return new Promise(resolve => {
        const observer = new MutationObserver(() => {
          if (stage.lastElementChild?.querySelector("h2")?.textContent !== title) return;
          settle(outgoing.inert && outgoing.contains(previous) && outgoing.parentElement === stage &&
            stage.nextElementSibling === confirmation);
        });
        const timeout = setTimeout(() => settle(false), 2000);
        function settle(value) {
          clearTimeout(timeout);
          observer.disconnect();
          resolve(value);
        }
        observer.observe(stage, { childList: true, attributes: true, attributeFilter: ["inert"], subtree: true });
        iframe.courseStudy = { ...original, outline: {
          ...outline, revisionId: `${outline.revisionId}-test`, revision: outline.revision + 1,
          document: { ...outline.document, title }, confirmed: false,
        } };
        iframe.dispatchEvent(new Event("leornian:study"));
      });
    }, newTitle);
    assert(overlap, "open outline switches through an inert outgoing version without moving the confirmation slot");
    await activeOutline.getByRole("heading", { name: newTitle, exact: true }).waitFor();
    await page.getByRole("region", { name: "路线与节点", exact: true }).locator("[inert]").waitFor({ state: "detached" });
    console.log("OK: planning records are labelled, favorites opens from the ordered workbench, and the open route crossfades");

    await openStudy(env.DT_TEST_DRAFT_CONVERSATION);
    const studySelector = 'iframe[title="课程学习"]';
    const studyElement = page.locator(studySelector);
    const panelAction = page.getByRole("region", { name: "路线与节点", exact: true }).locator(".dt-confirm > button");
    const enabledAction = panelAction.and(page.locator("button:enabled"));
    await enabledAction.waitFor();
    assert.equal(await panelAction.textContent(), "确认路线，开始学习");
    const shellDocument = await page.evaluate(() => performance.timeOrigin);
    const paneTime = element => element.contentWindow.performance.timeOrigin;
    for (const reload of [1, 2]) {
      const oldAction = await enabledAction.elementHandle();
      const priorDocument = await studyElement.evaluate(paneTime);
      await studyElement.evaluate(element => element.contentWindow.location.reload());
      await page.waitForFunction(({ previous, priorDocument, selector }) =>
        document.querySelector(selector)?.contentWindow.performance.timeOrigin !== priorDocument &&
        [...document.querySelectorAll(".dt-confirm > button:enabled")].some(button => button !== previous),
      { previous: oldAction, priorDocument, selector: studySelector });
      assert.equal(await panelAction.count(), 1, `only one action remains after iframe reload ${reload}`);
      assert.equal(await page.frameLocator(studySelector).locator(".dt-confirm > button").count(), 0);
      assert.equal(await page.evaluate(() => performance.timeOrigin), shellDocument);
      await oldAction.dispose();
    }
    console.log("OK: two iframe reloads keep one enabled confirmation in the open route panel");
  } else {
  await go("/programming/bank");
  await page.getByRole("link", { name: "查看更新", exact: true }).click();
  const inbox = frame("教材更新");
  await inbox.getByRole("button", { name: "查看更新详情" }).click();
  await inbox.getByText(/课时：Iteration/).waitFor();
  await inbox.getByRole("button", { name: "稍后决定" }).click();
  await inbox.getByText(/已选择稍后决定/).waitFor();
  await go("/programming/notifications");
  await inbox.getByRole("article").filter({ hasText: /版本 .*→/ }).getByText("稍后决定", { exact: true }).waitFor();
  await inbox.getByRole("button", { name: "查看更新详情" }).click();
  await inbox.getByRole("button", { name: "本轮保留旧版" }).click();
  await inbox.getByText(/当前绑定保持不变/).waitFor();
  console.log("OK: native DT toast, affected lesson and persisted decisions");

  await shelf("题库").click();
  const bank = frame("题库");
  await bankTree.getByRole("button", { name: "Loop route", exact: true }).click();
  assert.equal(await shelf("题库").getAttribute("aria-selected"), "true");
  await bankTree.getByRole("button", { name: /Loops/i }).click();
  await bank.getByRole("heading", { name: /Loops/i }).waitFor();
  // Change the appearance of this isolated browser document without writing DT's settings.
  const initial = await page.evaluate(() => ({ classes: document.documentElement.className, layout: document.documentElement.dataset.uiLayout }));
  for (const [layout, palette] of [["modern", "snow"], ["classic", "glass"], ["modern", "dark"], ["classic", "cream"]]) {
    await page.evaluate(([layout, palette]) => {
      const root = document.documentElement;
      root.dataset.uiLayout = layout;
      root.classList.toggle("theme-snow", palette === "snow");
      root.classList.toggle("theme-glass", palette === "glass");
      root.classList.toggle("dark", palette === "dark" || palette === "glass");
    }, [layout, palette]);
    await page.waitForFunction(() => {
      const shell = document.documentElement, child = document.querySelector('iframe[title="题库"]')?.contentDocument;
      if (!child || child.documentElement.dataset.uiLayout !== shell.dataset.uiLayout) return false;
      const row = child.querySelector(".bank-toolbar"), a = getComputedStyle(shell), b = getComputedStyle(child.documentElement);
      return row && ["--primary", "--border", "--background"].every(k => a.getPropertyValue(k).trim() && a.getPropertyValue(k) === b.getPropertyValue(k))
        && getComputedStyle(row).display === "flex" && getComputedStyle(child.body).color === getComputedStyle(document.body).color;
    });
  }
  await page.evaluate(({ classes, layout }) => {
    document.documentElement.className = classes;
    if (layout) document.documentElement.dataset.uiLayout = layout; else delete document.documentElement.dataset.uiLayout;
  }, initial);
  await bank.getByRole("region", { name: "题目生成过程" }).waitFor();
  await checkOpenMenu(bank.getByRole("combobox", { name: "题包版本" }));
  await bank.getByRole("combobox", { name: "题包版本" }).selectOption(env.DT_TEST_NEW_PACK);
  await bank.getByRole("button", { name: "已发布练习", exact: true }).click();
  await bank.getByText(/Iteration decision in scenario 0/).waitFor();
  await bank.getByRole("combobox", { name: "题包版本" }).selectOption(env.DT_TEST_OLD_PACK);
  await bank.getByRole("slider", { name: "消息时间轴" }).waitFor();
  await page.setViewportSize({ width: 390, height: 820 });
  const drawer = page.getByRole("button", { name: "打开导航" });
  await drawer.click();
  await bankTree.getByRole("button", { name: /Loops/i }).click();
  await drawer.and(page.locator('[aria-expanded="false"]')).waitFor();
  await fitsContent("题库");
  assert(await bank.locator("html").evaluate(el => el.scrollWidth <= el.clientWidth + 1), "mobile bank fits the reading column");
  await page.setViewportSize({ width: 1280, height: 720 });
  console.log("OK: sidebar to route, node, published exercise and earlier generation replay");

  const { timeOrigin: courseDocument, pathname: panePath } = await bank.locator("html").evaluate(el => ({
    timeOrigin: el.ownerDocument.defaultView.performance.timeOrigin,
    pathname: el.ownerDocument.location.pathname,
  }));
  const bankHash = new URL(page.url()).hash;
  assert(bankHash.includes("bankNode=loops"));
  const bankPlan = new URLSearchParams(bankHash.split("?")[1]).get("bankPlan");
  assert(bankPlan);
  const bankDirectory = `/leornian/v1/plans/${bankPlan}/question-bank`;
  const courseConnection = ["/leornian/session", panePath, "/leornian/v1/snapshot", "/leornian/v1/events"];
  const switches = [];
  const captureSwitch = request => {
    const { pathname } = new URL(request.url());
    if (pathname !== panePath || request.isNavigationRequest()) switches.push(pathname);
  };
  page.on("request", captureSwitch);
  await openInbox();
  await inbox.getByRole("article").getByText("本轮保留旧版", { exact: true }).waitFor();
  assert.equal(await inbox.getByText("正在读取教材更新…", { exact: true }).count(), 0);
  await openStudy(env.DT_TEST_CONVERSATION);
  await page.locator(".dt-composer-surface textarea").waitFor();
  const fromBank = page.getByRole("combobox", { name: "学习会话" });
  await checkOpenMenu(fromBank);
  await shelf("题库").click();
  await bankTree.getByRole("button", { name: "Loop route", exact: true }).click();
  await bankTree.getByRole("button", { name: /Loops/i }).click();
  await bank.getByRole("heading", { name: /Loops/i }).waitFor();
  await page.waitForURL(url => url.hash === bankHash);
  await page.goBack();
  await page.waitForURL(url => url.pathname === "/programming/study" && url.hash === `#/c/${env.DT_TEST_CONVERSATION}`);
  assert.equal(await fromBank.inputValue(), env.DT_TEST_CONVERSATION);
  await page.goForward();
  await bank.getByRole("heading", { name: /Loops/i }).waitFor();
  assert.equal(await bank.locator("html").evaluate(el => el.ownerDocument.defaultView.performance.timeOrigin), courseDocument);
  page.off("request", captureSwitch);
  assert.deepEqual(switches.filter(path => [...courseConnection, bankDirectory].includes(path)), [],
    "switches reuse the course connection and the previously opened bank directory");

  switches.length = 0;
  page.on("request", captureSwitch);
  await openChat();
  await page.waitForURL(url => url.pathname === "/chat");
  await page.locator(".dt-composer-surface textarea").waitFor();
  await page.waitForFunction(() => document.querySelector("#leornian-course-parking iframe")?.contentDocument?.documentElement.dataset.courseView === "idle");
  const boardLink = sidebar.getByRole("link", { name: "看板", exact: true });
  await shelf("工作台").click();
  await boardLink.click();
  await page.getByRole("textbox", { name: "新任务" }).waitFor();
  await openChat();
  await page.locator(".dt-composer-surface textarea").waitFor();
  await shelf("工作台").click();
  await boardLink.click();
  await page.getByRole("combobox", { name: "按日期筛选" }).waitFor();
  await openStudy(env.DT_TEST_CONVERSATION);
  await page.locator(".dt-composer-surface").getByRole("button", { name: "配置提供方" }).click();
  await page.getByRole("link", { name: "配置提供方", exact: true }).click();
  const settingsNav = page.getByRole("navigation");
  const materials = page.getByRole("region", { name: "资料模型", exact: true });
  const holdModels = Promise.withResolvers();
  modelReadBarrier = holdModels.promise;
  const modelGet = r => r.method() === "GET" && new URL(r.url()).pathname === modelConfigurationPath;
  try {
    await Promise.all([page.waitForRequest(modelGet),
      settingsNav.getByRole("button", { name: "模型与服务", exact: true }).click()]);
    await materials.getByRole("status").waitFor();
    assert.equal(await materials.getByRole("combobox").count(), 0);
    const confirmed = page.waitForResponse(r => modelGet(r.request()));
    holdModels.resolve();
    assert((await confirmed).ok(), "the saved configuration is loaded before model actions are available");
  } finally { holdModels.resolve(); modelReadBarrier = undefined; }
  await materials.getByRole("combobox", { name: /文字识别/ }).click();
  assert.equal(await materials.getByRole("combobox").count(), 3);
  await materials.getByRole("link", { name: "添加或配置模型" }).click();
  await page.getByRole("button", { name: "添加提供方", exact: true }).waitFor();
  assert.equal(await page.locator('iframe[title="编程课程连接"]').count(), 0);
  await settingsNav.getByRole("button", { name: "工作区与数据", exact: true }).click();
  await page.getByRole("heading", { name: "工作区管理", exact: true }).waitFor();
  await page.getByRole("button", { name: "查看课程环境与安装许可" }).click();
  await frame("课程环境与安装许可").getByRole("heading", { name: "本机执行" }).waitFor();
  assert.equal(await frame("课程环境与安装许可").locator("html").evaluate(el => el.ownerDocument.defaultView.performance.timeOrigin), courseDocument);
  page.off("request", captureSwitch);
  assert.deepEqual(switches.filter(path => courseConnection.includes(path)), [],
    "chat, settings, provider connections and environment retain the course runtime");
  await page.getByLabel("课程环境安装路径").fill(env.DT_TEST_DIRECTORY);
  await page.getByRole("button", { name: "保存路径" }).click();
  await page.getByText("安装路径已保存。").waitFor();
  await go("/settings/workspace");
  await page.waitForFunction(
    (v) => [...document.querySelectorAll("input")].some((i) => i.value === v),
    env.DT_TEST_DIRECTORY,
  );
  await page.getByRole("button", { name: "查看课程环境与安装许可" }).click();
  await frame("课程环境与安装许可").getByRole("heading", { name: "本机执行" }).waitFor();
  await fitsContent("课程环境与安装许可");
  await go("/chat");
  console.log("OK: task-model settings and persisted installation directory");

  const study = frame("课程学习");
  const editor = page.locator(".dt-composer-surface textarea");
  const send = page.locator(".dt-composer-surface").getByRole("button", { name: /^(Send|发送)$/ });
  const courseSwitch = page.getByRole("combobox", { name: "学习会话" });
  const textIs = (text) => page.waitForFunction((v) => document.querySelector(".dt-composer-surface textarea")?.value === v, text);
  const goalPosts = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/leornian/v1/goals")
      goalPosts.push(r);
  });
  await shelf("主页").click();
  await sidebar.getByRole("link", { name: "新建学习", exact: true }).click();
  await page.waitForURL(url => url.pathname === "/programming/study" && url.hash === "#/c/new");
  await page.getByRole("heading", { name: "Leornian", exact: true }).waitFor();
  await page.locator(".dt-starter-tab").first().click();
  await page.locator(".dt-starter-row").first().click();
  assert((await editor.inputValue()).length > 0);
  assert.equal(goalPosts.length, 0, "a starter fills the editor without starting a goal");
  assert.equal(await study.locator(".demo-composer-surface").count(), 0);
  await editor.fill("ab");
  await editor.press("Enter");
  const courseNotices = page.locator("[data-course-status]").getByRole("status");
  await courseNotices.filter({ hasText: "3–1200" }).waitFor();
  assert.equal(await editor.inputValue(), "ab", "rejected sends keep the draft");
  assert.equal(goalPosts.length, 0);
  const goal = "学习用 Python 编写文件整理程序";
  const question = "怎样判断这个循环的最后一次迭代？";
  await editor.fill(goal);
  await courseSwitch.selectOption(env.DT_TEST_CONVERSATION);
  await textIs("");
  await editor.fill(question);
  await courseSwitch.selectOption("new");
  await textIs(goal);
  await page.reload({ waitUntil: "domcontentloaded" });
  await textIs(goal);
  const upload = await uploadCourseNotes();
  const planReceipt = page.waitForResponse((r) => r.request().method() === "POST" &&
    new URL(r.url()).pathname.endsWith("/plan-requests"));
  await send.click();
  const planned = await planReceipt;
  assert(planned.ok(), `planning: ${planned.status()}`);
  assert.equal(planned.request().postDataJSON().text, goal);
  assert.deepEqual(planned.request().postDataJSON().focus, { kind: "goal" });
  await page.waitForURL(/#\/c\/[a-f0-9-]+\?stage=planning/);
  assert.equal(goalPosts.length, 1, "attachment and send must use the same saved goal");
  const plannedConversationId = new URL(planned.url()).pathname.split("/").at(-2);
  const snapshot = await (await fetch(`${origin}/leornian/v1/snapshot`)).json();
  assert.equal(upload.goal_id, snapshot.conversations.find(course => course.id === plannedConversationId).goal_id);
  await textIs("");
  await study.locator('[data-chat-message-role="user"] [data-turn-bubble]').getByText(goal, { exact: true }).waitFor();
  assert.equal(await study.getByText("教学控制", { exact: true }).count(), 0);
  assert.equal(await study.getByText("解题步骤与会话记录", { exact: true }).count(), 0);
  console.log("OK: DT welcome, scoped drafts, attachment with every course purpose and one goal/planning submission");

  await courseSwitch.selectOption(env.DT_TEST_CONVERSATION);
  await textIs(question);
  assert.equal(await study.getByText("教学控制", { exact: true }).count(), 0);
  assert.equal(await study.getByText("自由阅读", { exact: true }).count(), 0);
  await study.getByRole("button", { name: "恢复引导" }).click();
  await study.getByRole("button", { name: "恢复引导" }).waitFor({ state: "hidden" });
  assert.equal(await page.getByRole("button", { name: "教材与授权" }).count(), 0);
  assert.equal(await study.getByRole("complementary", { name: "教材右侧栏" }).count(), 0);
  assert.equal(await study.getByText("解题步骤与会话记录", { exact: true }).count(), 0);
  const rebound = page.waitForResponse((r) => r.request().method() === "POST" &&
    new URL(r.url()).pathname === `/leornian/v1/conversations/${env.DT_TEST_CONVERSATION}/turns`);
  await editor.press("Enter");
  const rejected = await rebound;
  const conflict = await rejected.json();
  assert.equal(rejected.status(), 409);
  assert.equal(conflict.code, "stale_version");
  await courseNotices.filter({ hasText: conflict.message }).waitFor();
  assert.equal(await editor.inputValue(), question, "a material conflict must not discard the question");

  await go("/programming/study#/c/" + env.DT_TEST_ARTIFACT_CONVERSATION);
  const response = study.locator("[data-course-reply]").getByRole("radio", { name: "practice_1 option A" });
  await response.check();
  const action = page.waitForResponse(r => r.request().method() === "POST" &&
    /\/learning-artifacts\/[^/]+\/actions$/.test(new URL(r.url()).pathname));
  await study.getByRole("button", { name: "提交回答" }).click();
  assert((await action).ok());
  console.log("OK: published interactive lesson answer committed to its original artifact");
  const followup = "为什么空列表不会进入循环体？";
  const nodePath = `/leornian/v1/conversations/${env.DT_TEST_ARTIFACT_CONVERSATION}/turns`;
  const nodeInput = await checkLostSubmit(nodePath, followup);
  assert.equal(nodeInput.text, followup);
  assert.equal(nodeInput.focus.node_key, "loops");
  assert(nodeInput.teaching_session_revision > 0);
  console.log("OK: native conversation composer preserves node focus and draft, reads the lost receipt without resending");
  assert.equal(await sidebar.getByRole("link", { name: "学习手册", exact: true }).count(), 0);
  await go("/programming/toolkit");
  const kit=frame("学习手册");
  await kit.getByText("从文件导入练习", { exact: true }).click();
  await kit.getByLabel("题目文件").setInputFiles({name:"循环.tsv",mimeType:"text/tab-separated-values",
    buffer:Buffer.from("题型\t题目\tA\tB\t答案\n单选\t一个字节有多少位？\t4\t8\tB")});
  await kit.getByRole("button",{name:"确认导入"}).click();
  await kit.getByLabel("我的答案").fill("A");await kit.getByRole("button",{name:"核对答案"}).click();
  await kit.getByText(/错误 · 参考答案/).waitFor();
  await kit.getByLabel("我的答案").fill("B");await kit.getByRole("button",{name:"核对答案"}).click();
  await kit.getByText(/首次错误 · 最近正确/).waitFor();
  await kit.getByRole("button",{name:"错题本"}).click();await kit.getByText("一个字节有多少位？",{exact:true}).waitFor();
  await kit.getByRole("button",{name:"教学偏好"}).click();
  const order = kit.getByLabel("讲解顺序");
  await order.click();
  await order.getByRole("option", { name: "先举例再讲原理" }).click();
  await kit.getByText("已保存。",{exact:true}).waitFor();
  const historyRow = kit.locator("summary").filter({ hasText: "我的更正记录" });
  await historyRow.press("Enter");
  assert(await historyRow.evaluate(row => {
    const drawer = getComputedStyle(row.parentElement, "::details-content");
    return row.parentElement.open && drawer.backgroundColor !== "rgba(0, 0, 0, 0)" && parseFloat(drawer.borderRadius) > 0;
  }), "handbook history expands into a DT inline drawer");
  await historyRow.press("Enter");
  // Check the actual picker in dark desktop and light mobile, not just the closed field.
  for (const dark of [true, false]) {
    if (!dark) await page.setViewportSize({ width: 390, height: 820 });
    await page.evaluate(dark => {
      const classes = document.documentElement.classList;
      classes.remove("theme-snow", "theme-glass");
      classes.toggle("dark", dark);
    }, dark);
    await page.waitForFunction(dark => {
      const host = document.querySelector("[data-feature-page]");
      const child = document.querySelector('iframe[title="学习手册"]')?.contentDocument;
      const select = child?.querySelector('select[aria-label="讲解顺序"]');
      if (!host || !select || child.documentElement.classList.contains("dark") !== dark) return false;
      const control = getComputedStyle(select), surface = getComputedStyle(host);
      return control.color === surface.color && control.backgroundColor === surface.backgroundColor && control.color !== control.backgroundColor;
    }, dark);
    await checkOpenMenu(order);
    if (!dark) await checkOpenMenu(kit.getByLabel("练习安排"));
  }
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.evaluate(classes => { document.documentElement.className = classes; }, initial.classes);
  await kit.getByRole("button",{name:"笔记",exact:true}).click();await kit.getByLabel("标题",{exact:true}).fill("循环实验");
  await kit.getByLabel("笔记正文").fill("一次循环运行两次打印。");await kit.getByRole("button",{name:"保存笔记"}).click();
  await kit.getByRole("link",{name:"导出 Word"}).waitFor();
  const [word]=await Promise.all([page.waitForEvent("download"),kit.getByRole("link",{name:"导出 Word"}).click()]);
  assert.equal(word.suggestedFilename(),"study-report.docx");
  const bytes=await word.createReadStream(),bufs=[];for await(const b of bytes)bufs.push(b);assert.equal(Buffer.concat(bufs).subarray(0,2).toString(),"PK");
  await kit.getByRole("button",{name:"学习日历"}).click();await kit.getByText("安排学习时间",{exact:true}).click();
  await kit.getByLabel("学习内容").fill("复盘循环");await kit.getByLabel(/开始时间/).fill("2027-01-08T09:15");
  await kit.getByRole("button",{name:"加入日历"}).click();await kit.getByText(/复盘循环 · 2027/).waitFor();
  const [ical]=await Promise.all([page.waitForEvent("download"),kit.getByRole("link",{name:"导出学习与复习日历"}).click()]);
  const stream=await ical.createReadStream(),parts=[];for await(const b of stream)parts.push(b);assert(Buffer.concat(parts).toString().includes("20270108T011500Z"));
  console.log("OK: toolkit imports, grades, keeps corrected errors, saves style and downloads actual Word and local-time calendar files");
  await go("/settings/progress");
  const progress=page.locator("section").filter({has:page.getByRole("heading",{name:/课程进度|Course progress/})}).last();
  await progress.getByText(/Loop route/).first().click();
  await progress.locator("details[open]").getByText(/概念考核：|Concept check：/).waitFor();
  await go("/settings/memory");
  await page.getByText("调整教学偏好与查看依据", { exact: true }).click();
  const savedOrder = frame("课程记忆").locator('select[aria-label="讲解顺序"]:enabled');
  assert.equal(await savedOrder.inputValue(), "先举例再讲原理");
  await settingsNav.getByRole("button", { name: "学习与对话", exact: true }).click();
  const features=page.locator("section").filter({has:page.getByRole("heading",{name:/教学方式|Teaching interactions/})}).last();
  const hintSwitch=features.getByRole("switch").first();
  await hintSwitch.click();
  await features.getByText(/已保存|Saved/).waitFor();
  assert.equal((await (await fetch(origin+"/leornian/v1/course-capabilities")).json()).hints,false);
  await go("/settings/archive");
  const archives=page.locator("section").filter({has:page.getByRole("heading",{name:/课程会话|Course conversations/})}).last();
  await archives.getByRole("combobox", { name: /课程归档状态|Course archive status/ }).selectOption("all");
  const changed=page.waitForResponse(r=>r.request().method()==="DELETE"&&r.url().endsWith("/recent-entry"));
  await archives.getByRole("button",{name:/^归档$|^Archive$/}).first().click();
  const archived=await (await changed).json();
  assert.equal(archived.hidden_from_recents,true);
  const restored=page.waitForResponse(r=>r.request().method()==="PUT"&&r.url().endsWith(`/${archived.id}/recent-entry`));
  await archives.getByRole("button",{name:/^恢复$|^Restore$/}).first().click();
  assert.equal((await (await restored).json()).hidden_from_recents,false);
  await go("/settings/data-migration");
  const exportLink=page.locator(`a[download][href$="/${archived.id}/transcript"]`);
  const [transfer]=await Promise.all([page.waitForEvent("download"),exportLink.click()]);
  const transcriptStream=await transfer.createReadStream(), transcriptBytes=[];
  for await(const b of transcriptStream)transcriptBytes.push(b);
  const transcriptFile=Buffer.concat(transcriptBytes);
  assert.equal(JSON.parse(transcriptFile).conversation_id,archived.id);
  await page.getByLabel(/选择课程对话 JSON|Choose a course transcript JSON/).setInputFiles({name:"course.json",mimeType:"application/json",buffer:transcriptFile});
  await page.getByRole("button",{name:/^(导入|Import) · /}).click();
  await page.getByText(/已导入笔记:|Imported notes:/).waitFor();
  console.log("OK: course progress, shared memory, effective switches, archive/restore and transcript import/export in DT settings");
  }
  assert.deepEqual(errors, []);
} catch (e) {
  if (page)
    console.error(
      "Browser at",
      new URL(page.url()).pathname,
      "UI:",
      (
        await page
          .locator("body")
          .innerText({ timeout: 1500 })
          .catch(() => "")
      ).slice(-1500),
      "errors:",
      errors,
      "responses:",
      traffic.slice(-18),
      "recent navigation:",
      navigation.slice(-22),
    );
  throw e;
} finally {
  await browser?.close();
  for (const pending of pendingRequests) pending.destroy();
  proxy.close();
  proxy.closeAllConnections();
}
