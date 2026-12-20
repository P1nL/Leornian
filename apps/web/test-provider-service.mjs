import assert from "node:assert/strict";

/** Run against a disposable provider catalog and learner, without provider calls. */
export async function checkProviderCourseService(page, origin) {
  const request = page.request, url = path => origin + path, course = "/leornian/v1";
  const get = async path => {
    const response = await request.get(url(path));
    assert(response.ok(), `${path}: ${response.status()}`);
    return response.json();
  };
  const catalogPath = "/api/settings/catalog";
  const { catalog } = await get(catalogPath);
  assert(!catalog.connections?.length);
  const endpoint = "http://127.0.0.1:9/v1";
  const providers = ["A", "B"].map(name => ({
    id: `test-dt-${name}`, name: `Course account ${name}`, provider: "deepseek", source_service: "llm",
    base_url: endpoint, api_key: `offline-provider-${name}`, api_version: "",
    api_format: name === "B" ? "openai_responses" : "openai_chat",
    discovery: { status: "connected", models: [{ id: "shared-id", services: ["llm"] }],
      selected_model_ids: ["shared-id"] },
    service_overrides: {
      embedding: { enabled: name === "A", binding: "custom" },
      ...(name === "A" ? { tts: { enabled: true, binding: "custom" } } : {}),
    },
  }));
  const { llm, embedding, tts } = catalog.services;
  const response = await request.put(url(catalogPath), { data: { catalog: {
    ...catalog, connections: providers, services: {
      ...catalog.services,
      llm: { ...llm, active_profile_id: "dt-llm-0", active_model_id: "dt-language-0",
        profiles: [...llm.profiles, ...providers.map((provider, index) => ({
        id: `dt-llm-${index}`, name: provider.name, binding: "deepseek", api_key: "", base_url: endpoint,
        connection_id: provider.id,
        models: [{ id: `dt-language-${index}`, name: `Saved language ${index}`, model: `test-model-${index}`,
          context_window_tokens: 8192, codex_supported_reasoning_levels: ["none", "low", "medium", "high"] }],
      }))] },
      tts: { ...tts, active_profile_id: "sample-voices", active_model_id: "voice-a", profiles: [...tts.profiles, {
        id: "sample-voices", name: "Local speech", binding: "custom", base_url: endpoint, api_key: "",
        provider_ref: { connection_id: providers[0].id, binding: "custom" },
        models: ["a", "b"].map(id => ({ id: `voice-${id}`, name: `Speech ${id}`, model: `offline-speech-${id}`, voice: "sample" })),
      }] },
      embedding: { ...embedding, profiles: [...embedding.profiles, {
        id: "dt-embed-profile", name: "A vectors", binding: "custom", base_url: endpoint, api_key: "",
        models: [
          { id: "dt-material", name: "Saved embedding", model: "dt-vector-model", dimension: "768" },
          { id: "dt-other-vector", name: "Other embedding", model: "dt-other-vector-model", dimension: "1024" },
        ],
        provider_ref: { connection_id: providers[0].id },
      }] },
    },
  } } });
  assert(response.ok(), `seed providers: ${response.status()}`);
  const legacy = await request.post(url(course + "/model-connections"), {
    headers: { Origin: origin, "Idempotency-Key": crypto.randomUUID() },
    data: {
      label: "Previous course connection", protocol: "chat_completions", base_url: endpoint,
      region: "custom", local_endpoint: true, enabled: true, api_key: `offline-${crypto.randomUUID()}`,
    },
  });
  assert.equal(legacy.status(), 201);
  const legacyId = (await legacy.json()).id, writes = [];
  page.on("request", r => { if (r.method() !== "GET") writes.push(new URL(r.url()).pathname); });

  const selected = (i, service) => `/settings/connections?${new URLSearchParams({
    provider: "connection:" + providers[i].id, ...(service ? { courseService: service } : {}),
  })}`;
  const panel = page.getByRole("region", { name: "可用服务类型" });
  const materials = page.locator('[data-settings-section="embedding"]');
  const editor = materials.getByRole("tabpanel");
  const saveStatus = page.locator('[data-tour="tour-actions"]');
  const catalogURL = target => target.pathname === catalogPath;
  const isWrite = (response, path) => new URL(response.url()).pathname === path && response.request().method() === "PUT";
  async function saveCatalog(change) {
    const pending = page.waitForResponse(response => isWrite(response, catalogPath));
    await change();
    assert((await pending).ok());
    await saveStatus.getByText("设置已保存", { exact: true }).waitFor();
    assert.equal(await page.getByRole("button", { name: /^(保存模型设置|应用更改|应用修改|Apply changes)$/i }).count(), 0);
  }
  async function go(i, service) {
    await page.goto(url(selected(i, service)), { waitUntil: "domcontentloaded" });
    await panel.waitFor();
  }

  await page.goto(url("/learning/new"));
  await page.waitForURL(value => value.pathname === "/programming/study" && value.hash === "#/c/new");
  await page.locator(".dt-composer-surface textarea").waitFor();
  assert.equal((await get(course + "/tutor/availability")).protocol, "chat_completions");
  const composer = page.locator(".dt-composer-surface");
  const modelMenu = composer.getByRole("button", { name: "选择模型", exact: true });
  const reasoning = composer.getByRole("button", { name: "推理强度", exact: true });
  await modelMenu.click();
  await page.getByRole("button", { name: /Saved language 1/ }).click();
  await reasoning.click();
  await page.getByRole("button", { name: "高", exact: true }).click();
  await composer.locator("textarea").fill("学习如何阅读一篇新闻报道");
  const planned = page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith("/plan-requests"));
  await composer.getByRole("button", { name: /^(Send|发送)$/ }).click();
  const submitted = await planned;
  assert(submitted.ok(), `planning request: ${submitted.status()}`);
  assert.deepEqual(submitted.request().postDataJSON().llm_selection, {
    profile_id: "dt-llm-1", model_id: "dt-language-1", reasoning_effort: "high",
  });
  await page.waitForURL(value => value.hash.includes("stage=planning"));
  await page.reload();
  await modelMenu.hover();
  await modelMenu.getByText("test-model-1").waitFor();
  await reasoning.getByText("高", { exact: true }).waitFor();
  await page.goto(url("/learning/new"));
  await modelMenu.hover();
  await modelMenu.getByText("test-model-0").waitFor();
  assert.equal((await get(course + "/tutor/availability")).protocol, "chat_completions");

  await page.goto(url("/settings/services"));
  const assignments = page.getByRole("region", { name: "模型分配", exact: true });
  const allocation = name => assignments.getByRole("combobox", { name, exact: true });
  const optionsFor = name => assignments.getByRole("listbox", { name, exact: true });
  async function choose(name, value) {
    await allocation(name).click();
    await optionsFor(name).locator(`[role="option"][value="${value}"]`).click();
  }
  const firstModel = "llm:dt-llm-0:dt-language-0", secondModel = "llm:dt-llm-1:dt-language-1";
  await allocation("默认模型").waitFor();
  assert.equal(await page.getByRole("link", { name: "语言模型", exact: true }).count(), 0);
  await page.route(catalogURL, async route => {
    if (route.request().method() !== "PUT") return route.fallback();
    await route.fulfill({ status: 422, json: { detail: "Test settings rejection" } });
  });
  await choose("默认模型", secondModel);
  await saveStatus.getByRole("alert").filter({ hasText: "Test settings rejection" }).waitFor();
  assert.equal((await get(course + "/tutor/availability")).protocol, "chat_completions");
  await page.unroute(catalogURL);
  await saveCatalog(() => saveStatus.getByRole("button", { name: "重试", exact: true }).click());
  assert.deepEqual(await get(course + "/tutor/availability"), {
    ready: true, reason: "ready", protocol: "openai_responses",
  });
  assert.deepEqual((await get(course + "/model-configuration")).profiles, []);

  await page.goto(url("/settings/services"));
  const teacher = allocation("节点教学");
  await allocation("辅助任务").waitFor();
  assert.deepEqual(await assignments.locator('[data-tour="tour-nav-task-models"]').getByRole("combobox").evaluateAll(rows => rows.map(row => row.getAttribute("aria-label"))),
    ["默认模型", "学习", "阅读", "辅助任务"]);
  await assignments.getByRole("button", { name: "高级模型分配" }).click();
  await assignments.getByRole("button", { name: "更多任务分配" }).click();
  await allocation("学习目标名称").waitFor();
  assert.equal(await page.getByText(/精通之路|精通目标名称|沉浸式阅读|后台任务模型/).count(), 0);
  await saveCatalog(() => choose("节点教学", firstModel));
  const assigned = (await get(catalogPath)).catalog.services.llm;
  assert.equal(assigned.active_model_id, "dt-language-1");
  assert.deepEqual(assigned.course_models["tutor.v1"], { profile_id: "dt-llm-0", model_id: "dt-language-0" });
  assert.equal((await get(course + "/tutor/availability")).protocol, "chat_completions");
  async function toggleProvider(name, enabled) {
    await page.goto(url("/settings/connections"));
    const row = page.getByRole("article").filter({ hasText: name });
    await saveCatalog(() => row.getByRole("button", { name: enabled ? "启用" : "已启用", exact: true }).click());
    await row.getByRole("button", { name: enabled ? "已启用" : "启用", exact: true }).waitFor();
    assert.equal(new URL(page.url()).pathname, "/settings/connections");
    await page.goto(url("/settings/services"));
    await allocation("默认模型").waitFor();
  }
  await toggleProvider("Course account A", false);
  await allocation("默认模型").click();
  const defaultChoices = optionsFor("默认模型");
  assert.equal(await defaultChoices.locator(`[value="${firstModel}"]`).count(), 0);
  assert.equal(await defaultChoices.locator(`[value="${secondModel}"]`).count(), 1);
  assert.equal(await defaultChoices.getByRole("option").filter({ hasText: "shared-id" }).count(), 1);
  assert(!(await get("/api/settings/llm-options")).options.some(row => row.profile_id === "dt-llm-0"));
  await toggleProvider("Course account A", true);
  await allocation("默认模型").click();
  const sameModel = defaultChoices.getByRole("option").filter({ hasText: "shared-id" });
  assert.deepEqual(await sameModel.evaluateAll(rows => rows.map(row => row.getAttribute("aria-label"))),
    ["Course account A · shared-id", "Course account B · shared-id"]);
  assert.equal(new Set(await sameModel.evaluateAll(rows => rows.map(row => row.value))).size, 2);
  assert.equal(await defaultChoices.locator(`[value="${firstModel}"]`).count(), 1);
  assert.equal(await defaultChoices.locator(`[value="${secondModel}"]`).count(), 1);
  await assignments.getByRole("searchbox").fill("test-model-1");
  assert.equal(await defaultChoices.getByRole("option").count(), 1);
  await assignments.getByRole("searchbox").press("Escape");
  assert.equal((await get(catalogPath)).catalog.services.llm.active_model_id, "dt-language-1");
  await saveCatalog(() => choose("默认模型", firstModel));
  assert.equal((await get(catalogPath)).catalog.services.llm.active_model_id, "dt-language-0");
  await saveCatalog(() => choose("默认模型", secondModel));
  await page.goto(url("/settings/task-models"));
  await assignments.getByRole("button", { name: "已自定义 1 项" }).click();
  await teacher.waitFor();
  assert.equal(await teacher.getAttribute("value"), firstModel);
  await saveCatalog(() => choose("学习", firstModel));
  await saveCatalog(() => choose("独立审核", secondModel));
  await saveCatalog(() => choose("阅读", firstModel));
  await saveCatalog(() => choose("辅助任务", secondModel));
  const grouped = (await get(catalogPath)).catalog.services;
  assert.equal(grouped.llm.course_models["item_author.v1"].model_id, "dt-language-0");
  assert.equal(grouped.llm.course_models["item_blind.v1"].model_id, "dt-language-1");
  assert.equal(grouped.task.overrides.reading_translation.selection.model_id, "dt-language-0");
  assert.equal(grouped.task.selection.model_id, "dt-language-1");
  assert.equal(grouped.task.overrides.reading_ask_hint, undefined);
  await page.reload();
  assert.equal(await allocation("学习").getAttribute("value"), firstModel);
  assert.equal(await allocation("阅读").getAttribute("value"), firstModel);
  await saveCatalog(() => choose("学习", secondModel));
  const switched = (await get(catalogPath)).catalog.services.llm.course_models;
  assert.equal(switched["tutor.v1"].model_id, "dt-language-0");
  assert.equal(switched["lesson.v1"].model_id, "dt-language-1");
  assert.equal((await get(course + "/tutor/availability")).protocol, "chat_completions");
  await assignments.getByRole("button", { name: "高级模型分配" }).click();
  await assignments.getByRole("button", { name: "更多任务分配" }).click();
  await saveCatalog(() => choose("节点教学", "global"));
  assert.equal((await get(course + "/tutor/availability")).protocol, "openai_responses");
  await saveCatalog(() => assignments.getByRole("button", { name: "全部恢复跟随默认模型" }).click());
  assert.equal((await get(catalogPath)).catalog.services.llm.course_models?.["tutor.v1"], undefined);
  assert.equal((await get(course + "/tutor/availability")).protocol, "openai_responses");

  const probeURL = target => target.pathname === course + "/workspace-model-tests";
  const samples = [];
  const basicTest = target => target.pathname === "/api/settings/tests/llm/start";
  const basicEvents = target => target.pathname === "/api/settings/tests/llm/local-basic/events";
  let contacts = 0;
  await page.route(basicTest, route => {
    contacts++;
    return route.fulfill({ json: { run_id: "local-basic" } });
  });
  await page.route(basicEvents, route => {
    const entries = contacts === 1 ? [{ type: "failed", message: "Local probe failed" }] : [
      { type: "context_window", context_window: 65536, source: "metadata" },
      { type: "completed", message: "OK" },
    ];
    return route.fulfill({ contentType: "text/event-stream",
      body: entries.map(entry => `data: ${JSON.stringify(entry)}\n\n`).join("") });
  });
  await page.route(probeURL, async route => {
    if (route.request().method() === "GET") return route.fulfill({ json: samples });
    const data = route.request().postDataJSON();
    assert.deepEqual(data, { profile_id: "dt-llm-1", model_id: "dt-language-1", allow_billable: true });
    assert(await route.request().headerValue("Idempotency-Key"));
    samples.push({
      ...data, id: crypto.randomUUID(), current: true, status: "succeeded", created_at: new Date().toISOString(),
      result: { protocol: "openai_responses", structured_output: "observed", streaming: "unknown",
        tool_selection: "unsupported", tool_roundtrip: "unknown", calls: [] },
    });
    await route.fulfill({ status: 202, json: samples[0] });
  });
  await go(1);
  const expandModel = page.getByRole("button", { name: /配置 .*Saved language 1/ });
  await expandModel.click();
  const modelSettings = page.getByRole("region", { name: "模型设置", exact: true });
  const probe = modelSettings.getByRole("region", { name: "模型连接测试" });
  await probe.waitFor();
  assert.equal(await modelSettings.getByText("模型能力", { exact: true }).count(), 0);
  await modelSettings.getByText("模型计价", { exact: true }).click();
  await modelSettings.getByLabel("币种").waitFor();
  const [rowButton, detail] = await Promise.all([expandModel.boundingBox(), modelSettings.boundingBox()]);
  assert(detail.y - rowButton.y - rowButton.height >= 12);
  await probe.getByText("模型与教学兼容性").waitFor();
  const runTest = probe.getByRole("button", { name: "开始测试" });
  await runTest.click();
  await probe.getByText("Local probe failed", { exact: true }).waitFor();
  assert.equal(contacts, 1);
  assert.equal(samples.length, 0);
  await runTest.click();
  await probe.getByText("已验证", { exact: true }).waitFor();
  assert.equal(await probe.getByText("未知", { exact: true }).count(), 2);
  assert.equal(contacts, 2);
  assert.equal(samples.length, 1);
  await page.unroute(basicTest);
  await page.unroute(basicEvents);
  await page.unroute(probeURL);

  await go(0);
  assert.equal(await panel.getByRole("button", { name: "课程教学与路线规划" }).count(), 0);
  assert.equal(await panel.getByText("课程教材向量化", { exact: true }).count(), 0);

  await page.goto(url("/settings/embedding?profile=dt-embed-profile&model=dt-other-vector"));
  await page.getByText("课程使用默认嵌入模型处理已授权的教材。知识库可各自选择嵌入模型。").waitFor();
  await saveCatalog(() => page.getByRole("button", { name: /^(设为默认|Set as default)$/i }).click());
  assert.equal((await get(catalogPath)).catalog.services.embedding.active_model_id, "dt-other-vector");
  assert.equal(await page.getByRole("link", { name: "课程教材向量化" }).count(), 0);
  await go(0);

  for (const [label, operation] of [[/^文字识别（OCR）/, "ocr"], [/^检索重排/, "rerank"]]) {
    await saveCatalog(() => panel.getByRole("checkbox", { name: label }).check());
    if (operation === "rerank") {
      await saveCatalog(() => panel.getByLabel("服务接口协议").selectOption("cohere_v2"));
    }
    if (operation === "ocr") {
      await panel.getByRole("button", { name: "关联已有课程连接" }).click();
      await panel.getByLabel("选择已有课程连接").selectOption(legacyId);
      await saveCatalog(() => panel.getByRole("button", { name: "关联连接", exact: true }).click());
      await panel.getByRole("link", { name: "管理已关联的模型" }).waitFor();
    }
    await panel.getByRole("link", { name: "管理模型", exact: true }).click();
    await materials.getByRole("tab", { name: label, selected: true }).waitFor();
    const provider = editor.getByRole("combobox", { name: "已配置的提供方" });
    await provider.waitFor();
    assert.equal(await provider.inputValue(), "connection:test-dt-A");
    await editor.getByLabel("配置名称").fill(`Account A ${operation}`);
    await editor.getByRole("combobox", { name: "模型 ID" }).fill(`test-${operation}-a`);
    assert.equal(await editor.getByRole("checkbox", { name: /启用此模型|允许发送学习材料/ }).count(), 0);
    await editor.getByRole("button", { name: "保存模型" }).click();
    await editor.getByRole("button", { name: "设为默认", exact: true }).waitFor();
    assert.equal(await editor.getByText("dt-vector-model", { exact: true }).count(), 0);
    if (operation === "ocr") await go(0);
  }

  await go(1);
  assert.equal(await panel.getByText("课程教材向量化", { exact: true }).count(), 0);
  assert.equal(await panel.locator("iframe").count(), 0);

  const config = await get(course + "/model-configuration");
  assert.deepEqual(config.profiles.map(profile => profile.operation).sort(), ["ocr", "rerank"]);
  assert(config.profiles.every(profile => profile.enabled && profile.allow_private_material));
  assert.deepEqual(config.profiles.find(profile => profile.model === "test-ocr-a").roles, ["ocr"]);
  assert.deepEqual(config.profiles.find(profile => profile.model === "test-rerank-a").roles, ["rerank"]);
  assert.deepEqual(config.mappings, []);
  const saved = (await get(catalogPath)).catalog.connections;
  assert.deepEqual(saved.map(value => value.leornian_course_connections ?? []), [[legacyId], []]);
  assert(!JSON.stringify(saved).includes("offline-provider-A"));
  await go(0, "ocr");
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await panel.evaluate(el => el.getBoundingClientRect().right <= window.innerWidth + 1));
  await panel.getByLabel("当前课程连接").selectOption(legacyId);
  await saveCatalog(() => panel.getByRole("button", { name: "解除提供方关联" }).click());
  await panel.getByRole("link", { name: "管理模型", exact: true }).click();
  await editor.getByRole("heading", { name: "Account A ocr" }).waitFor();
  // The incoming settings pane is already visible while it slides in from the right.
  await page.waitForFunction(el => el.getBoundingClientRect().right <= window.innerWidth + 1,
    await editor.elementHandle(), { timeout: 2500 });
  assert(await editor.evaluate(el => el.getBoundingClientRect().right <= window.innerWidth + 1));
  const afterUnlink = await get(course + "/model-configuration");
  assert.deepEqual(afterUnlink.profiles, config.profiles);
  assert.deepEqual(afterUnlink.mappings, []);

  await page.goto(url("/settings/task-models"));
  await assignments.getByRole("button", { name: "搜索、语音、图片与视频" }).click();
  for (const title of ["联网搜索", "语音合成", "语音识别", "图片生成", "视频生成"]) {
    await allocation(title).waitFor();
  }
  assert(await assignments.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await saveCatalog(() => choose("语音合成", "tts:sample-voices:voice-b"));
  assert.equal((await get(catalogPath)).catalog.services.tts.active_model_id, "voice-b");
  await allocation("语音合成").click();
  const configureVoice = assignments.getByRole("link", { name: "添加或配置模型" });
  const voiceLink = new URL(await configureVoice.getAttribute("href"), origin);
  assert.equal(voiceLink.searchParams.get("service"), "tts");
  assert.equal(voiceLink.searchParams.get("provider"), "connection:test-dt-A");
  await page.goto(url("/settings/voice?service=tts&profile=sample-voices&model=voice-b"));
  const voicePage = page.locator('[data-settings-section="voice"]');
  const voiceId = voicePage.getByRole("combobox", { name: "模型 ID", exact: true });
  await page.waitForFunction(input => input.value === "offline-speech-b", await voiceId.elementHandle());
  await page.goto(url("/settings/embedding"));
  await materials.getByRole("tab", { name: "嵌入模型", selected: true }).waitFor();
  for (const [tab, operation] of [[/文字识别/, "ocr"], [/检索重排/, "rerank"]]) {
    await materials.getByRole("tab", { name: tab }).click();
    await editor.getByRole("button", { name: "设为默认", exact: true }).click();
    await editor.getByRole("button", { name: /默认模型/ }).waitFor();
    const latest = await get(course + "/model-configuration");
    assert.equal(latest.mappings.find(item => item.role === operation).profile_id,
      config.profiles.find(item => item.operation === operation).id);
  }
  assert.equal((await get(catalogPath)).catalog.services.embedding.active_model_id, "dt-other-vector");
  await go(1);
  const footer = page.locator('footer[aria-label="提供方操作"]');
  await footer.getByRole("button", { name: "移除提供方" }).waitFor();
  assert.equal(await footer.getByRole("button", { name: "保存模型设置" }).count(), 0);
  assert.equal(await saveStatus.count(), 1);
  assert.equal(await page.getByRole("link", { name: "快速配置资料模型" }).count(), 0);
  assert(await footer.evaluate(element => element.scrollWidth <= element.clientWidth + 1));
  const updated = (await get(catalogPath)).catalog;
  const materialSource = updated.connections.find(row => row.id === providers[1].id);
  const extraModels = [{ id: "scan-b", services: ["ocr"] }, { id: "vectors-b", services: ["embedding"] },
    { id: "rank-b", services: ["rerank"] }];
  materialSource.discovery = { status: "connected", models: [...materialSource.discovery.models, ...extraModels],
    selected_model_ids: ["shared-id", ...extraModels.map(row => row.id)] };
  materialSource.service_overrides.embedding = { enabled: true, binding: "custom" };
  assert((await request.put(url(catalogPath), { data: { catalog: updated } })).ok());
  await page.goto(url("/settings/task-models"));
  const summary = page.getByRole("region", { name: "资料模型", exact: true });
  const allow = summary.getByRole("button", { name: "允许并使用" });
  async function selectMaterial(title, option) {
    await allocation(title).click();
    await optionsFor(title).getByRole("option", { name: option, exact: true }).click();
  }
  async function assignMaterial(operation, button = allow) {
    const pending = page.waitForResponse(response => isWrite(response, course + "/model-role-mappings/" + operation));
    await button.click();
    assert((await pending).ok());
    await summary.getByText("正在保存…").waitFor({ state: "hidden" });
  }
  await allocation("文字识别（OCR）").waitFor();
  const beforeAssignment = writes.length;
  await selectMaterial("文字识别（OCR）", "Course account B · scan-b");
  assert.deepEqual(writes.slice(beforeAssignment), []);
  await assignMaterial("ocr");
  await selectMaterial("嵌入模型", "Course account B · vectors-b");
  assert(await allow.isDisabled());
  await summary.getByLabel("向量维度").fill("768");
  await saveCatalog(() => allow.click());
  await selectMaterial("检索重排", "Course account B · rank-b");
  await summary.getByLabel("重排接口协议").selectOption("cohere_v2");
  assert(await summary.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  const rankingPath = course + "/model-role-mappings/rerank";
  await page.route(url(rankingPath), route => route.fulfill({ status: 409, json: { message: "Mapping changed" } }), { times: 1 });
  await allow.click();
  await summary.getByText(/Mapping changed/).waitFor();
  const partial = await get(course + "/model-configuration");
  const assignedModel = (state, role) => state.profiles.find(item =>
    item.id === state.mappings.find(mapping => mapping.role === role)?.profile_id)?.model;
  assert.equal(assignedModel(partial, "ocr"), "scan-b");
  assert.equal(assignedModel(partial, "rerank"), "test-rerank-a");
  const quickCatalog = (await get(catalogPath)).catalog;
  const vectors = quickCatalog.services.embedding;
  const vector = vectors.profiles.find(item => item.id === vectors.active_profile_id).models.find(item => item.id === vectors.active_model_id);
  assert.equal(vector.model, "vectors-b");
  assert.equal(Number(vector.dimension), 768);
  assert.equal(vector.provider_ref.connection_id, providers[1].id);
  assert.equal(quickCatalog.services.llm.active_model_id, "dt-language-1");
  const beforeRetry = writes.length;
  await assignMaterial("rerank", summary.getByRole("button", { name: "重试", exact: true }));
  const complete = await get(course + "/model-configuration");
  assert.equal(assignedModel(complete, "rerank"), "rank-b");
  assert.equal(complete.profiles.length, partial.profiles.length);
  assert.equal(writes.slice(beforeRetry).filter(path => path.includes("model-role-mappings")).length, 1);
  assert(!writes.slice(beforeRetry).includes(catalogPath));
  await page.goto(url("/settings/task-models"));
  const defaultBox = await allocation("默认模型").boundingBox();
  for (const [label, model] of [["文字识别（OCR）", "scan-b"], ["嵌入模型", "vectors-b"], ["检索重排", "rank-b"]]) {
    const control = summary.getByRole("combobox", { name: label, exact: true });
    assert.match(await control.textContent(), new RegExp(model));
    const box = await control.boundingBox();
    assert(Math.abs(box.x - defaultBox.x) < 2 && Math.abs(box.width - defaultBox.width) < 2);
  }
  const embeddingSelect = summary.getByRole("combobox", { name: "嵌入模型", exact: true });
  await selectMaterial("嵌入模型", "Course account A · Other embedding");
  await summary.getByLabel("向量维度").waitFor();
  assert.match(await embeddingSelect.textContent(), /Other embedding/);
  assert(await summary.getByLabel("向量维度").isDisabled());
  await saveCatalog(() => allow.click());
  assert.equal((await get(catalogPath)).catalog.services.embedding.active_model_id, "dt-other-vector");
  assert.deepEqual((await get(course + "/model-configuration")).mappings, complete.mappings);
  await page.goto(url("/programming/connections"));
  await page.waitForURL(value => value.pathname === "/settings/connections");
  await page.goto(url("/settings/knowledge"));
  await page.locator('[data-settings-section="knowledge"]').getByText("结果重排", { exact: true }).waitFor();
  assert.equal(await page.locator('[data-settings-section="knowledge"] a[href="/settings/task-models?focus=Reranking"]').count(), 0);
  await page.goto(url("/settings/task-models?focus=Reranking"));
  await allocation("检索重排").waitFor();
  assert.equal(await page.locator('iframe[title="课程材料模型"]').count(), 0);
  await page.goto(url("/settings/search"));
  await page.getByRole("button", { name: /新建搜索配置|Add search configuration/i }).waitFor();
  assert.equal(await page.getByText(/网页抓取后端|Web fetch backend/i).count(), 0);
  assert.equal(await page.getByText(/编程课程教材搜索|Course material search/i).count(), 0);
  assert(!writes.some(path => path.startsWith(course + "/model-connections/") && path.endsWith("/tests")));
  assert.deepEqual(await get(course + "/model-connection-tests"), []);

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(url("/settings/connections"));
  const providerPage = page.locator('[data-settings-section="connections"]');
  const heading = providerPage.getByRole("heading", { level: 1 });
  await heading.waitFor();
  const useDarkPalette = () => page.evaluate(() => {
    const root = document.documentElement;
    root.classList.remove("theme-snow", "theme-glass");
    root.classList.add("dark");
  });
  await useDarkPalette();
  assert(await heading.evaluate(el => {
    const content = el.closest(".dt-preferences-content");
    const gutter = parseFloat(getComputedStyle(content).paddingLeft);
    return el.getBoundingClientRect().left >= content.getBoundingClientRect().left + gutter - 1;
  }));
  await page.getByRole("button", { name: "添加提供方", exact: true }).click();
  const add = page.getByRole("region", { name: "添加提供方" });
  await add.getByRole("button", { name: "自定义配置", exact: true }).waitFor();
  await add.getByRole("button", { name: "模型厂商", exact: true }).click();
  await add.getByRole("searchbox").fill("deepseek.com");
  await add.getByRole("button", { name: /DeepSeek/ }).first().click();
  await add.getByLabel("API Key", { exact: true }).waitFor();
  const apiLink = add.getByRole("link", { name: /官方 API 配置/ });
  assert.equal(await apiLink.getAttribute("href"), "https://platform.deepseek.com/api_keys");
  assert.equal(await apiLink.getAttribute("target"), "_blank");
  await add.getByRole("button", { name: "更换", exact: true }).click();
  await add.getByRole("button", { name: "自定义配置", exact: true }).click();
  await page.reload();
  await add.getByLabel("提供方名称").waitFor();
  assert.equal(await apiLink.count(), 0);
  const channelRows = page.getByRole("region", { name: "模型配置", exact: true });
  const modelIds = channelRows.getByRole("combobox", { name: "模型 ID", exact: true });
  const aliases = channelRows.getByRole("textbox", { name: "模型别名", exact: true });
  const windows = channelRows.getByRole("spinbutton", { name: "上下文长度", exact: true });
  const levels = channelRows.getByRole("combobox", { name: "推理强度", exact: true });
  const addRow = channelRows.getByRole("button", { name: "新增模型行", exact: true });
  assert.equal(await modelIds.count(), 1);
  assert.equal(await modelIds.inputValue(), "");
  assert.equal(await windows.inputValue(), "");
  assert.equal(await levels.inputValue(), "");
  assert.equal(await channelRows.getByRole("button", { name: "保存模型", exact: true }).count(), 0);
  assert.equal(await addRow.count(), 0);
  assert.equal(await add.getByLabel("上游模型 ID").count(), 0);
  await useDarkPalette();
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await add.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
    el.getBoundingClientRect().right <= window.innerWidth + 1));
  await page.setViewportSize({ width: 1440, height: 900 });
  await add.getByLabel("提供方名称").fill("Study relay");
  await add.getByLabel("提供方地址").fill("http://127.0.0.1:9/custom/invoke");
  await add.getByLabel("API Key", { exact: true }).fill("offline-relay-example");
  await add.getByLabel("使用完整接口地址").check();
  await add.getByText("认证方式和附加请求头", { exact: true }).click();
  await add.getByRole("combobox", { name: "认证方式" }).selectOption("custom");
  await add.getByLabel("认证请求头名称").fill("X-Study-Key");
  const discovery = path => path.pathname === "/api/settings/test-provider";
  const requests = [];
  const available = Array.from({ length: 21 }, (_, i) => ({
    id: `gateway/model-${String(i + 1).padStart(2, "0")}`,
    services: i === 20 ? ["embedding"] : [],
    ...(i === 0 ? { supported_reasoning_efforts: ["low", "high", "max"] } : {}),
    ...(i === 2 ? { supported_reasoning_efforts: ["medium", "xhigh"] } : {}),
  }));
  await page.route(discovery, async route => {
    const data = route.request().postDataJSON();
    requests.push(data.binding);
    assert.equal(data.auth_header, "X-Study-Key");
    assert.equal(data.api_key, "offline-relay-example");
    await route.fulfill({ json: { status: "connected", models: available } });
  });
  assert(!writes.includes("/api/settings/test-provider"));
  await add.getByRole("button", { name: "获取模型列表", exact: true }).click();
  const choices = page.getByRole("group", { name: "可用模型", exact: true });
  await choices.waitFor();
  assert.equal(await choices.getByRole("checkbox").count(), 21);
  assert.equal(await add.getByRole("button", { name: "添加所选模型" }).count(), 0);
  assert.equal(await choices.getByRole("checkbox", { checked: true }).count(), 0);
  assert.equal(await panel.getByRole("button", { name: /^按模型选择服务/ }).count(), 0);
  const filterModels = page.getByRole("searchbox", { name: "搜索模型…" });
  await filterModels.fill("model-01");
  assert.equal(await choices.getByRole("checkbox").count(), 1);
  await add.getByRole("button", { name: "全选筛选结果" }).click();
  await filterModels.fill("");
  await choices.getByRole("checkbox", { name: "gateway/model-18", exact: true }).check();
  await choices.getByRole("checkbox", { name: "gateway/model-21", exact: true }).check();
  const serviceFilter = add.getByLabel("筛选服务类型");
  await serviceFilter.selectOption("embedding");
  assert.equal(await choices.getByRole("checkbox").count(), 1);
  assert(await choices.getByRole("checkbox", { name: "gateway/model-21", exact: true }).isChecked());
  await choices.getByRole("button", { name: "调整 gateway/model-21 的服务类型" }).click();
  await choices.getByRole("checkbox", { name: "语音识别" }).check();
  await add.getByRole("region", { name: "语音识别", exact: true }).waitFor();
  await serviceFilter.selectOption("");
  assert(await panel.getByRole("checkbox", { name: /^嵌入模型/ }).isChecked());
  const refreshedListing = page.waitForResponse(response => discovery(new URL(response.url())));
  await add.getByRole("button", { name: "获取模型列表", exact: true }).click();
  await refreshedListing;
  assert(await choices.getByRole("checkbox", { name: "gateway/model-18", exact: true }).isChecked());
  await add.getByRole("region", { name: "嵌入模型", exact: true }).waitFor();
  assert.equal(await modelIds.count(), 2);
  assert.equal(await modelIds.first().inputValue(), "gateway/model-01");
  assert.deepEqual(await levels.first().locator("option").evaluateAll(items => items.map(item => item.value)),
    ["", "low", "high", "max"]);
  await levels.first().selectOption("high");
  await windows.first().fill("128000");
  await aliases.nth(1).fill("Relay 18");
  await addRow.click();
  assert.equal(await modelIds.count(), 3);
  await modelIds.last().fill("gateway/sample-v2");
  await modelIds.last().blur();
  await aliases.last().fill("Study model");
  await channelRows.getByRole("button", { name: /配置 Study model/ }).click();
  await add.getByLabel("设为默认语言模型").check();
  await saveCatalog(() => add.getByRole("button", { name: "添加", exact: true }).click());
  await page.reload();
  await page.getByRole("article").filter({ hasText: "Study relay" }).getByText(/默认模型.*Study model/).waitFor();
  const result = (await get(catalogPath)).catalog;
  const relay = result.connections.find(item => item.name === "Study relay");
  assert.equal(relay.endpoint_mode, "full");
  assert.equal(relay.auth_mode, "custom");
  assert.equal(relay.auth_header, "X-Study-Key");
  assert.deepEqual(relay.model_services["gateway/model-21"], ["embedding", "stt"]);
  assert.deepEqual(relay.discovery.selected_model_ids, ["gateway/model-01", "gateway/model-18", "gateway/model-21"]);
  assert(!JSON.stringify(result).includes("offline-relay-example"));
  const { profiles, active_profile_id, active_model_id } = result.services.llm;
  const active = profiles.find(item => item.id === active_profile_id).models.find(item => item.id === active_model_id);
  assert.equal(active.provider_ref.connection_id, relay.id);
  assert.equal(active.model, "gateway/sample-v2");
  assert.equal(active.name, "Study model");
  assert.equal((await get(course + "/tutor/availability")).ready, true);
  const gatewayProfiles = profiles.filter(item => item.provider_ref?.connection_id === relay.id);
  assert.deepEqual(gatewayProfiles.map(item => item.models[0].model).sort(),
    ["gateway/model-01", "gateway/model-18", "gateway/sample-v2"]);
  const imported = gatewayProfiles.find(item => item.models[0].model === "gateway/model-01").models[0];
  assert.equal(imported.reasoning_effort, "high");
  assert.equal(Number(imported.context_window ?? imported.context_window_tokens), 128000);
  assert.deepEqual((await get("/api/settings/llm-options")).options
    .find(item => item.model === "gateway/model-01").supported_reasoning_efforts, ["low", "high", "max"]);
  await page.getByRole("button", { name: /Study relay/ }).click();
  await choices.waitFor();
  assert.equal(await choices.getByRole("checkbox").count(), 21);
  assert(await choices.getByRole("checkbox", { name: "gateway/model-01", exact: true }).isChecked());
  assert(await choices.getByRole("checkbox", { name: "gateway/model-18", exact: true }).isChecked());
  const speech = page.getByRole("region", { name: "语音识别", exact: true });
  const speechSettings = speech.getByRole("button", { name: "配置 gateway/model-21", exact: true });
  await saveCatalog(() => speechSettings.click());
  await speech.getByText("服务计价", { exact: true }).click();
  await saveCatalog(() => speech.getByLabel("单价", { exact: true }).fill("0.15"));
  const priced = (await get(catalogPath)).catalog;
  assert.equal(priced.connections.find(row => row.id === relay.id).service_rates.stt["gateway/model-21"].price, 0.15);
  const candidate = priced.services.stt.profiles.find(profile => profile.provider_ref?.connection_id === relay.id);
  assert(candidate.provider_only);
  assert.notEqual(priced.services.stt.active_profile_id, candidate.id);
  const testSpeech = target => target.pathname === "/api/settings/tests/stt/start";
  const speechEvents = target => target.pathname === "/api/settings/tests/stt/voice-check/events";
  await page.route(testSpeech, route => {
    const selected = route.request().postDataJSON().catalog.services.stt;
    assert.equal(selected.active_profile_id, candidate.id);
    assert.equal(selected.active_model_id, candidate.models[0].id);
    assert(!selected.profiles.find(row => row.id === candidate.id).provider_only);
    return route.fulfill({ json: { run_id: "voice-check" } });
  });
  await page.route(speechEvents, route => route.fulfill({
    contentType: "text/event-stream",
    body: 'data: {"type":"response","snippet":"Welcome to the classroom."}\n\ndata: {"type":"completed","message":"OK"}\n\n',
  }));
  await speech.getByRole("button", { name: "开始测试（可能计费）" }).click();
  await speech.getByText("Welcome to the classroom.", { exact: true }).waitFor();
  assert.equal((await get(catalogPath)).catalog.services.stt.active_profile_id, priced.services.stt.active_profile_id);
  await page.unroute(testSpeech);
  await page.unroute(speechEvents);
  await speechSettings.click();
  const settingsIcons = channelRows.locator('button[data-action="settings"]');
  const boxes = await Promise.all([modelIds.first(), aliases.first(), windows.first(), levels.first(), settingsIcons.first()].map(el => el.boundingBox()));
  assert(boxes.every(box => Math.abs(box.y + box.height / 2 - boxes[0].y - boxes[0].height / 2) < 3));
  const settingsColumn = () => settingsIcons.first().evaluate(button => button.offsetLeft);
  const originalColumn = await settingsColumn();
  await addRow.click();
  assert.equal(await settingsColumn(), originalColumn);
  await modelIds.last().fill("gateway/model-01");
  await channelRows.getByRole("alert").filter({ hasText: "此渠道已配置这个模型" }).waitFor();
  async function rowIndex(model) {
    const index = (await modelIds.evaluateAll(items => items.map(item => item.value))).indexOf(model);
    assert(index >= 0, `Missing model row ${model}`);
    return index;
  }
  await modelIds.last().fill("gateway/model-03");
  await modelIds.last().blur();
  const third = await rowIndex("gateway/model-03");
  assert.deepEqual(await levels.nth(third).locator("option").evaluateAll(items => items.map(item => item.value)),
    ["", "medium", "xhigh"]);
  await levels.nth(third).selectOption("xhigh");
  await modelIds.nth(third).fill("gateway/model-04");
  await modelIds.nth(third).blur();
  assert.equal(await levels.nth(await rowIndex("gateway/model-04")).inputValue(), "");
  await channelRows.getByRole("button", { name: "移除模型 gateway/model-04", exact: true }).click();
  await choices.getByRole("checkbox", { name: "gateway/model-03", exact: true }).uncheck();
  assert.equal(await modelIds.count(), 3);
  await addRow.click();
  await modelIds.last().fill("gateway/model-04");
  await modelIds.last().blur();
  const fourth = await rowIndex("gateway/model-04");
  await saveCatalog(() => windows.nth(fourth).fill("96000"));
  assert.equal(await modelIds.count(), 4);
  await saveCatalog(() => windows.nth(fourth).fill("64000"));
  await page.reload();
  await choices.waitFor();
  assert.equal(await windows.nth(await rowIndex("gateway/model-04")).inputValue(), "64000");
  assert(await choices.getByRole("checkbox", { name: "gateway/model-04", exact: true }).isChecked());
  let confirmations = 0;
  const dismissDialog = async dialog => { confirmations++; await dialog.dismiss(); };
  page.on("dialog", dismissDialog);
  await channelRows.getByRole("button", { name: "移除模型 gateway/model-04", exact: true }).click();
  page.off("dialog", dismissDialog);
  assert.equal(confirmations, 0);
  assert(!(await choices.getByRole("checkbox", { name: "gateway/model-04", exact: true }).isChecked()));
  assert.equal(await modelIds.count(), 3);
  await choices.getByRole("checkbox", { name: "gateway/model-18", exact: true }).uncheck();
  await choices.getByRole("checkbox", { name: "gateway/model-02", exact: true }).check();
  await saveCatalog(() => choices.getByRole("checkbox", { name: "gateway/model-03", exact: true }).check());
  const refreshed = (await get(catalogPath)).catalog.services.llm;
  assert.equal(refreshed.active_model_id, active_model_id);
  assert.equal(refreshed.profiles.filter(item => item.provider_ref?.connection_id === relay.id).length, 3);
  assert.deepEqual(requests, ["custom", "custom"]);
  await page.unroute(discovery);
  await page.reload();
  await page.goto(url("/settings/services"));
  const chooseDefault = allocation("默认模型");
  await chooseDefault.waitFor();
  await chooseDefault.click();
  const options = await defaultChoices.getByRole("option").evaluateAll(rows => rows.map(row => row.getAttribute("aria-label")));
  assert(options.includes("Study relay · Study model"));
  assert(options.includes("Study relay · gateway/model-01"));
  assert(options.includes("Study relay · gateway/model-02"));
  assert(!options.some(name => /gateway\/model-(04|18|21)/.test(name)));
  await saveCatalog(() => defaultChoices.getByRole("option", { name: "Study relay · gateway/model-03", exact: true }).click());
  const chosen = (await get(catalogPath)).catalog.services.llm;
  assert.equal(chosen.profiles.find(profile => profile.id === chosen.active_profile_id).models
    .find(model => model.id === chosen.active_model_id).model, "gateway/model-03");
  assert.equal(chosen.profiles.filter(item => item.provider_ref?.connection_id === relay.id).length, 4);
  await page.goto(url(`/settings/connections?provider=${encodeURIComponent(`connection:${relay.id}`)}`));
  const relayAddress = page.getByLabel("提供方地址", { exact: true });
  await saveCatalog(async () => {
    await relayAddress.fill("http://127.0.0.1:9/v1");
    await relayAddress.blur();
  });
  await choices.waitFor({ state: "detached" });
  await page.goto(url("/settings/starters"));
  const advanced = page.locator("details.dt-preferences-advanced");
  await advanced.locator("summary").first().click();
  const traceCount = advanced.getByRole("spinbutton").last();
  const startersPath = "/api/settings/chat-starters";
  const startersURL = target => target.pathname === startersPath;
  const original = (await get(startersPath)).settings.trace_count;
  const next = original === 15 ? 16 : 15;
  let releaseFirst, firstArrived;
  const firstWrite = new Promise(resolve => { firstArrived = resolve; });
  const release = new Promise(resolve => { releaseFirst = resolve; });
  let held = false;
  const holdFirst = async route => {
    if (route.request().method() !== "PUT" || held) return route.fallback();
    held = true;
    firstArrived();
    await release;
    await route.continue();
  };
  await page.route(startersURL, holdFirst);
  await traceCount.fill(String(next));
  await firstWrite;
  try {
    await traceCount.fill(String(original));
    assert.equal(await traceCount.inputValue(), String(original));
    const finalWrite = page.waitForResponse(response =>
      isWrite(response, startersPath) && response.request().postDataJSON().trace_count === original);
    await page.getByRole("button", { name: "返回应用", exact: true }).click();
    releaseFirst();
    assert((await finalWrite).ok());
    await page.waitForURL(value => !value.pathname.startsWith("/settings"));
  } finally {
    releaseFirst();
  }
  await page.unroute(startersURL, holdFirst);
  assert.equal((await get(startersPath)).settings.trace_count, original);
  await page.goto(url("/settings/starters"), { waitUntil: "domcontentloaded" });
  await advanced.locator("summary").first().click();
  await traceCount.waitFor();
  assert.equal(await traceCount.inputValue(), String(original));
  const materialPreset = { id: "material-qwen", provider: "dashscope", name: "Offline Qwen",
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1", source_service: "llm",
    api_key: "offline-material-preset", api_version: "" };
  const latestCatalog = (await get(catalogPath)).catalog;
  const seeded = await request.put(url(catalogPath), { data: { catalog: {
    ...latestCatalog, connections: [...latestCatalog.connections, materialPreset],
  } } });
  assert(seeded.ok());
  await page.goto(url("/settings/task-models"));
  await selectMaterial("嵌入模型", "Offline Qwen · text-embedding-v4");
  assert.equal(await summary.getByLabel("向量维度").inputValue(), "1024");
  await saveCatalog(() => allow.click());
  await selectMaterial("文字识别（OCR）", "Offline Qwen · qwen3.5-ocr");
  await assignMaterial("ocr");
  await selectMaterial("检索重排", "Offline Qwen · qwen3-rerank");
  await assignMaterial("rerank");
  const presetConfig = await get(course + "/model-configuration");
  assert.equal(assignedModel(presetConfig, "ocr"), "qwen3.5-ocr");
  assert.equal(assignedModel(presetConfig, "rerank"), "qwen3-rerank");
  const presetVectors = (await get(catalogPath)).catalog.services.embedding;
  const presetVector = presetVectors.profiles.find(row => row.id === presetVectors.active_profile_id)
    .models.find(row => row.id === presetVectors.active_model_id);
  assert.equal(presetVector.model, "text-embedding-v4");
  assert.equal(presetVector.provider_ref.connection_id, "material-qwen");
  assert.equal(Number(presetVector.dimension), 1024);
  assert.deepEqual(await get(course + "/model-connection-tests"), []);
  assert(!writes.some(path => ["/api/settings/apply", "/api/settings/draft"].includes(path)));
  assert.equal(writes.filter(path => path === "/api/settings/test-provider").length, requests.length);
  console.log("OK: shared language and embedding defaults, material services and settings autosave");
}
