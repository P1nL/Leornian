import { mkdir, open, readFile, rename, writeFile } from "node:fs/promises";
import { dirname, isAbsolute, join, parse, resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { publishWorkspaceOwner } from "./workspace-identity.mjs";
import { chatPermission, setupStep, setupSteps } from "./first-run-store.mjs";
import { wslStatus } from "./wsl-status.mjs";
import { providerRegistry } from "@/lib/provider-registry";
import type { Catalog, ProviderOption } from "@/lib/model-catalog-types";

// Only used by the localhost, single-user deployment. Credentials never enter a frontend DTO.
const loopback = new Set(["127.0.0.1", "localhost", "[::1]"]);
const reply = (value: unknown, status = 200) =>
  Response.json(value, { status, headers: { "Cache-Control": "no-store" } });
type Owner = {
  actor: { id: string; display_name: string };
  token: string;
  expires_at: string;
};
const state = globalThis as typeof globalThis & {
  leornianOwnerInit?: Promise<Owner>;
  leornianRenewAt?: number;
};
function failure(status: number, message: string) {
  return Object.assign(new Error(message), { status });
}
function backend() {
  const u = new URL(process.env.LEORNIAN_API_URL || "http://127.0.0.1:8088");
  if (
    u.protocol !== "http:" ||
    !loopback.has(u.hostname) ||
    u.username ||
    u.password ||
    u.pathname !== "/" ||
    u.search ||
    u.hash
  )
    throw failure(503, "请配置本机 Leornian 服务地址。");
  return u.origin;
}
async function workspaceSetting(path: string) {
  const r = await fetch(`${backend()}/api/settings${path ? `/${path}` : ""}`, {
    headers: { "X-Leornian-Workspace": process.env.LEORNIAN_WORKSPACE_KEY || "" },
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(4000),
  });
  if (!r.ok) throw failure(503, "无法读取工作区设置。");
  return r.json();
}
const uuid = /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i;
async function courseMedia(request: Request, parts: string[], current: Owner) {
  const [, course, id, content] = parts;
  if (
    !uuid.test(course || "") ||
    !(
      (parts.length === 2 && ["GET", "POST"].includes(request.method)) ||
      (parts.length === 4 &&
        uuid.test(id) &&
        content === "content" &&
        request.method === "GET")
    )
  )
    return reply({}, 404);
  const r = await fetch(
    `${backend()}/v1/course-media/${current.actor.id}/${course}${id ? `/${id}/content` : ""}`,
    {
      method: request.method,
      headers: { Authorization: `Bearer ${current.token}`, "Content-Type": "application/json" },
      body: request.method === "POST" ? await request.text() : undefined,
      cache: "no-store",
      redirect: "error",
    },
  );
  return new Response(r.body, {
    status: r.status,
    headers: {
      "Content-Type": r.headers.get("content-type") || "application/json",
      "X-Content-Type-Options": "nosniff",
      "Cache-Control": "private, no-store",
    },
  });
}
function settings() {
  const root = process.env.LEORNIAN_PROJECT_ROOT;
  if (!root || !isAbsolute(root))
    throw failure(503, "请使用 Leornian 的启动入口。");
  const dir =
    process.env.LEORNIAN_DT_STATE || join(root, ".local", "deeptutor-owner");
  return {
    state: dir,
    owner: join(dir, "session.json"),
    location:
      process.env.LEORNIAN_RUNNER_LOCATION_FILE ||
      join(root, ".local", "runner-location.json"),
  };
}
async function readOwner() {
  try {
    return JSON.parse(await readFile(settings().owner, "utf8")) as Owner;
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw e;
  }
}
async function renew(token: string): Promise<Owner> {
  const r = await fetch(backend() + "/v1/local-sessions/refresh", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
    redirect: "error",
  });
  if (!r.ok)
    throw failure(r.status, "原学习身份未能续期，请恢复原身份后继续。");
  return r.json();
}
async function owner(request: Request): Promise<Owner> {
  const previous = await readOwner();
  if (previous) {
    if (Date.now() < (state.leornianRenewAt || 0)) return previous;
    let current: Owner;
    try {
      current = await renew(previous.token);
    } catch (e) {
      const original =
        process.env.LEORNIAN_DT_OWNER_TOKEN ||
        request.headers
          .get("cookie")
          ?.match(/(?:^|;\s*)leornian_local_session=([^;]+)/)?.[1];
      if (
        (e as { status?: number }).status !== 401 ||
        !original ||
        request.method !== "POST" ||
        !new URL(request.url).pathname.endsWith("/leornian/session")
      )
        throw e;
      current = await renew(decodeURIComponent(original));
    }
    if (current.actor.id !== previous.actor.id)
      throw failure(409, "学习身份不匹配。");
    const file = settings().owner,
      temp = `${file}.${randomUUID()}.tmp`;
    await writeFile(temp, JSON.stringify(current), { mode: 0o600, flag: "wx" });
    await rename(temp, file);
    state.leornianRenewAt = Date.now() + 3600_000;
    return current;
  }
  if (state.leornianOwnerInit) return state.leornianOwnerInit;
  if (
    request.method !== "POST" ||
    !new URL(request.url).pathname.endsWith("/leornian/session")
  )
    throw failure(401, "尚未连接本机学习空间。");
  const cookie = request.headers
    .get("cookie")
    ?.match(/(?:^|;\s*)leornian_local_session=([^;]+)/)?.[1];
  const offeredToken =
    process.env.LEORNIAN_DT_OWNER_TOKEN ||
    (cookie && decodeURIComponent(cookie));
  if (
    !offeredToken &&
    new URL(request.url).searchParams.get("existing") === "1"
  )
    throw failure(401, "尚未打开本机学习空间。");
  state.leornianOwnerInit = (async () => {
    const filename = settings().owner;
    await mkdir(dirname(filename), { recursive: true, mode: 0o700 });
    const h = await open(filename + ".init", "wx", 0o600).catch(() => {
      throw failure(409, "学习身份正在初始化，请稍后重新连接。");
    });
    try {
      const existing = await readOwner();
      if (existing) return existing;
      let current: Owner;
      if (offeredToken) {
        current = await renew(offeredToken);
      } else {
        const r = await fetch(backend() + "/v1/local-sessions", {
          method: "POST",
          redirect: "error",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ display_name: "本机学员" }),
        });
        if (!r.ok) throw failure(r.status, "未能创建本机学习空间。");
        current = await r.json();
      }
      await writeFile(filename, JSON.stringify(current), {
        flag: "wx",
        mode: 0o600,
      });
      state.leornianRenewAt = Date.now() + 3600_000;
      return current;
    } finally {
      await h.close();
      const { unlink } = await import("node:fs/promises");
      await unlink(filename + ".init");
    }
  })().finally(() => {
    delete state.leornianOwnerInit;
  });
  return state.leornianOwnerInit;
}
async function environmentLocation(request: Request) {
  const filename = settings().location;
  if (request.method === "GET") {
    try {
      return reply(JSON.parse(await readFile(filename, "utf8")));
    } catch (e) {
      if ((e as NodeJS.ErrnoException).code === "ENOENT")
        return reply({ directory: "" });
      throw e;
    }
  }
  if (request.method !== "PUT") return reply({}, 405);
  const body = await request.json();
  if (typeof body.directory !== "string")
    return reply({ message: "请输入本机绝对路径。" }, 422);
  const value = body.directory.trim();
  if (
    value &&
    (!isAbsolute(value) ||
      /^[\\/]{2}/.test(value) ||
      /[\x00-\x1f]/.test(value) ||
      (process.platform === "win32" && !/^[A-Za-z]:[\\/]/.test(value)))
  )
    return reply({ message: "请选择本机磁盘上的绝对路径。" }, 422);
  const directory = value ? resolve(value) : "";
  if (directory && directory === parse(directory).root)
    return reply({ message: "请选择磁盘内的文件夹。" }, 422);
  if (directory)
    await mkdir(join(directory, "Leornian-environments"), { recursive: true });
  await mkdir(dirname(filename), { recursive: true });
  const tmp = `${filename}.${randomUUID()}.tmp`;
  await writeFile(tmp, JSON.stringify({ directory }), {
    flag: "wx",
    mode: 0o600,
  });
  await rename(tmp, filename);
  return reply({ directory });
}
export async function handleLocal(request: Request, parts: string[]) {
  try {
    const url = new URL(request.url),
      host = request.headers.get("host") || "";
    const origin = request.headers.get("origin");
    if (
      !loopback.has(new URL("http://" + host).hostname) ||
      [
        "DEEPTUTOR_AUTH_ENABLED",
        "NEXT_PUBLIC_AUTH_ENABLED",
        "AUTH_ENABLED",
      ].some((k) => /^(1|true|on|yes)$/i.test(process.env[k] || "")) ||
      (origin && origin !== `http://${host}`) ||
      request.headers.get("sec-fetch-site") === "cross-site" ||
      (!["GET", "HEAD"].includes(request.method) &&
        !origin &&
        request.headers.get("sec-fetch-site") !== "same-origin")
    )
      return reply({ message: "此入口只供本机单人部署使用。" }, 403);
    if (parts.some((p) => !/^[\w.:-]+$/.test(p) || p === "." || p === ".."))
      return reply({}, 404);
    if (parts.length === 1 && parts[0] === "first-run") {
      if (request.method === "GET") return reply({ step: await setupStep(settings().state) });
      if (request.method !== "PUT") return reply({}, 405);
      const step = (await request.json()).step;
      if (!setupSteps.includes(step)) return reply({ message: "无效的设置步骤。" }, 422);
      return reply({ step: await setupStep(settings().state, step) });
    }
    if (parts.length === 1 && parts[0] === "wsl-status" && request.method === "GET") {
      return reply({ status: await wslStatus() });
    }
    if (parts.length === 1 && parts[0] === "first-run-model" && request.method === "GET") {
      const { catalog, providers }: { catalog: Catalog; providers: Record<string, ProviderOption[]> } = await workspaceSetting("");
      const provider = providerRegistry(catalog).some(({ provider: binding, service, source }) => {
        const option = providers[service ?? "llm"]?.find(item => item.value === binding);
        return Boolean(source.api_key?.length || Object.keys(source.extra_headers || {}).length
          || ("codex_account_binding" in source && source.codex_account_binding)
          || option?.requires_api_key === false || binding === "ollama"
          || /^https?:\/\/(?:localhost|127\.0\.0\.1|\[::1\])(?=[:/]|$)/i.test(source.base_url));
      });
      const llm = catalog.services.llm;
      const profile = llm.profiles.find(item => item.id === llm.active_profile_id && !item.provider_only);
      const model = Boolean(profile?.models.some(item => item.id === llm.active_model_id && item.model?.trim()));
      return reply({ provider, model });
    }
    if (parts.length === 1 && parts[0] === "chat-runner") {
      if (request.method !== "GET" && request.method !== "PUT") return reply({}, 405);
      const current = await owner(request);
      const enabled = request.method === "PUT" ? (await request.json()).enabled : undefined;
      if (request.method === "PUT" && typeof enabled !== "boolean") return reply({}, 422);
      return reply({ enabled: await chatPermission(settings().state, current, enabled) });
    }
    if (
      parts.length === 1 &&
      parts[0] === "service-status" &&
      request.method === "GET"
    ) {
      const ready = await fetch(backend() + "/health/ready", {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(3500),
      })
        .then(async (r) => r.ok && (await r.json()).ready === true)
        .catch(() => false);
      return reply({
        ready,
        course: backend(),
        frontend: `http://${host}`,
      });
    }
    if (parts[0] === "course-media")
      return await courseMedia(request, parts, await owner(request));
    if (parts.length === 1 && parts[0] === "workspace-usage" && request.method === "GET") {
      const current = await owner(request);
      const response = await fetch(`${backend()}/api/settings/workspace-usage${url.search}`, {
        headers: {
          Authorization: `Bearer ${current.token}`,
          "X-Leornian-Workspace": process.env.LEORNIAN_WORKSPACE_KEY || "",
        },
        cache: "no-store",
        redirect: "error",
        signal: request.signal,
      });
      return new Response(response.body, { status: response.status, headers: {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      } });
    }
    if (
      parts.length === 1 &&
      parts[0] === "media-usage" &&
      request.method === "GET"
    ) {
      const current = await owner(request);
      const target = new URL(
        `${backend()}/v1/course-media/usage/${current.actor.id}/year`,
      );
      for (const field of ["year", "zone"])
        if (url.searchParams.has(field))
          target.searchParams.set(field, url.searchParams.get(field)!);
      const r = await fetch(target, {
        headers: { Authorization: `Bearer ${current.token}` },
        cache: "no-store",
        redirect: "error",
      });
      return reply(await r.json(), r.status);
    }
    const isSession = parts.length === 1 && parts[0] === "session";
    const isLocation =
      parts.length === 1 && parts[0] === "environment-location";
    if (
      !isSession &&
      !isLocation &&
      (!["v1", "v2"].includes(parts[0]) ||
        !parts[1] ||
        parts[1] === "local-sessions")
    )
      return reply({}, 404);
    const current = await owner(request);
    if (isSession) {
      if (request.method !== "POST") return reply({}, 405);
      await publishWorkspaceOwner(settings().state, current.actor.id);
      return reply({ actor: current.actor });
    }
    if (isLocation) return await environmentLocation(request);
    const headers = new Headers({ Authorization: `Bearer ${current.token}` });
    for (const name of [
      "accept",
      "content-type",
      "idempotency-key",
      "last-event-id",
    ]) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const init: RequestInit & { duplex?: "half" } = {
      method: request.method,
      headers,
      redirect: "error",
      cache: "no-store",
      signal: request.signal,
    };
    if (request.body && !["GET", "HEAD"].includes(request.method)) {
      if (
        request.method === "POST" &&
        parts.length === 4 &&
        parts[1] === "material-demands" &&
        parts[3] === "uploads"
      ) {
        const data = await request.json();
        const policy = await workspaceSetting("chat-attachments");
        const cap = Number(policy?.effective?.max_file_bytes);
        if (!(cap > 0)) throw failure(503, "无法读取附件大小设置。");
        if (data.byte_size > Math.min(20_000_000, cap)) {
          const key = request.headers.get("idempotency-key");
          if (key && /^[\w-]{1,128}$/.test(key)) {
            // Let the course owner compare the original payload for an already committed key.
            const receipt = await fetch(
              `${backend()}/v1/material-demands/${parts[2]}/uploads/commands/${key}`,
              {
                headers: { Authorization: `Bearer ${current.token}` },
                cache: "no-store",
                redirect: "error",
              },
            );
            if (!receipt.ok && receipt.status !== 404)
              return reply({ message: "原上传暂时无法核对。" }, receipt.status);
            if (!receipt.ok)
              return reply({ message: "单个教材超过当前附件大小上限。" }, 413);
          } else
            return reply({ message: "单个教材超过当前附件大小上限。" }, 413);
        }
        init.body = JSON.stringify(data);
      } else if (
        request.method === "POST" &&
        parts[1] === "conversations" &&
        ((parts.length === 4 &&
          ["turns", "plan-requests"].includes(parts[3])) ||
          (parts.length === 5 &&
            parts[3] === "teaching-session" &&
            parts[4] === "continue"))
      ) {
        const data = await request.json(),
          prefs = await workspaceSetting("ui");
        init.body = JSON.stringify({
          ...data,
          response_language: prefs.response_language || undefined,
        });
      } else {
        init.body = request.body;
        init.duplex = "half";
      }
    }
    const r = await fetch(
      `${backend()}/${parts.map(encodeURIComponent).join("/")}${url.search}`,
      init,
    );
    const out = new Headers({
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "X-Accel-Buffering": "no",
      "Content-Type": r.headers.get("content-type") || "application/json",
    });
    if (r.headers.has("content-disposition"))
      out.set("content-disposition", r.headers.get("content-disposition")!);
    return new Response(r.body, { status: r.status, headers: out });
  } catch (e) {
    const error = e as Error & { status?: number };
    return reply(
      { message: error.status ? error.message : "本机学习服务或存储不可用。" },
      error.status || 503,
    );
  }
}
