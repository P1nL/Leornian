import { spawn, spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { prepare, root, upstream } from "./prepare.mjs";
import { watchWeb } from "./watch-web.mjs";

const args = process.argv.slice(2);
const buildOnly = args.includes("--build"), watch = !buildOnly && args.includes("--watch");
const bundler = process.env.LEORNIAN_DEV_BUNDLER === "webpack" ? "--webpack" : "--turbopack";
const acceptance = args.includes("--acceptance");
if (acceptance && (buildOnly || watch)) throw Error("固定验收模式不能和热更新或单独构建同时使用。");
const portOption = args.lastIndexOf("--port");
const port = portOption < 0 ? (acceptance ? 5185 : 5184) : Number(args[portOption + 1]);
if (!Number.isInteger(port) || port < 1 || port > 65535)
  throw Error("请输入有效的网页端口。");

const nativeBuild = buildOnly && args.includes("--native");
const web = join(upstream, "web");
const dist = acceptance ? `.next-leornian-acceptance-${port}` : nativeBuild ? ".next-leornian-native" : ".next-leornian";
const pane = acceptance ? `leornian-pane-acceptance-${port}` : watch ? `leornian-pane-dev-${port}` : "leornian-pane";
const next = join(web, "node_modules/next/dist/bin/next");
const api = new URL(process.env.LEORNIAN_API_URL || "http://127.0.0.1:8088");
if (api.protocol !== "http:" || !["127.0.0.1", "localhost", "[::1]"].includes(api.hostname)
    || api.pathname !== "/" || api.username || api.password || api.search || api.hash)
  throw Error("请配置本机 Leornian 服务地址。");
const workspace = process.env.LEORNIAN_WORKSPACE_HOME || join(root, ".local/deeptutor-runtime");
const env = {
  ...process.env,
  ...(nativeBuild ? { LEORNIAN_NATIVE_BUILD: "1" } : {}),
  LEORNIAN_PROJECT_ROOT: root,
  LEORNIAN_API_URL: api.origin,
  LEORNIAN_WORKSPACE_HOME: workspace,
  LEORNIAN_DT_STATE: process.env.LEORNIAN_DT_STATE || join(root, ".local/deeptutor-owner"),
  NEXT_TELEMETRY_DISABLED: "1",
  DEEPTUTOR_NEXT_DIST_DIR: watch ? `.next-leornian-dev-${port}` : dist,
  NEXT_PUBLIC_LEORNIAN_PANE_PATH: `/${pane}/index.html`,
  BACKEND_PORT: api.port || "80",
  FRONTEND_PORT: String(port),
  NEXT_PUBLIC_API_BASE: api.origin,
  NEXT_PUBLIC_API_BASE_EXTERNAL: api.origin,
  AUTH_ENABLED: "false",
  NEXT_PUBLIC_AUTH_ENABLED: "false",
  DEEPTUTOR_AUTH_ENABLED: "false",
};

if (watch) console.time("前端源码准备");
await prepare();
if (watch) console.timeEnd("前端源码准备");
if (!existsSync(next))
  throw Error("请先安装 DeepTutor 界面依赖，见 apps/deeptutor/README.md。");
if (acceptance) console.log(`正在构建固定验收版本（端口 ${port}，无热更新）…`);
if (acceptance) await import(`./build-pane.mjs?acceptance=${port}`);
else if (buildOnly || (!watch && !existsSync(join(web, "public", pane, "index.html")))) await import("./build-pane.mjs");
if (buildOnly || acceptance || (!watch && !existsSync(join(web, dist, "BUILD_ID")))) {
  const result = spawnSync(process.execPath, [join(web, "scripts/build.mjs")],
    { cwd: web, env, stdio: "inherit", windowsHide: true });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}
if (buildOnly) process.exit(0);

async function waitForBackend() {
  const deadline = Date.now() + (args.includes("--wait-backend") ? 120_000 : 0);
  let notified = false;
  for (;;) {
    const ready = await fetch(api.origin + "/health/ready", { signal: AbortSignal.timeout(4000) })
      .catch(() => null);
    if (ready?.ok && (await ready.json()).ready) return;
    if (Date.now() >= deadline)
      throw Error(`${api.origin} 后端尚未就绪。请在后端终端运行 .\\start.ps1 -Backend。`);
    if (!notified) console.log(`等待 ${api.origin} 后端就绪（最多 120 秒，不会启动或重启后端）…`);
    notified = true;
    await delay(1000);
  }
}
await waitForBackend();
const key = (await readFile(join(workspace, ".course-bridge-key"), "utf8")).trim();
if (!/^[0-9a-f]{64}$/.test(key)) throw Error("本机工作区身份文件无效。");
env.LEORNIAN_WORKSPACE_KEY = key;
const modules = await fetch(api.origin + "/api/modules", {
  headers: { "X-Leornian-Workspace": key }, signal: AbortSignal.timeout(4000),
});
if (!modules.ok) throw Error(`工作区检查返回 HTTP ${modules.status}，请检查 Leornian 后端及工作区配置。`);

let paneBuild;
function buildWatchedPane() {
  return new Promise((resolve, reject) => {
    let webInputs;
    paneBuild = spawn(process.execPath, [join(root, "apps/deeptutor/build-pane.mjs"), `--watch-port=${port}`],
      { cwd: root, stdio: ["inherit", "inherit", "inherit", "ipc"], windowsHide: true });
    paneBuild.on("message", message => {
      if (message.webInputs?.length) webInputs = new Set(message.webInputs);
    });
    paneBuild.once("error", error => { paneBuild = undefined; reject(error); });
    paneBuild.once("exit", code => {
      paneBuild = undefined;
      if (code === 0) resolve(webInputs);
      else reject(new Error(`课程面板构建退出：${code ?? "signal"}`));
    });
  });
}

let closeWatch;
if (watch) {
  const { configureTypeIncludes } = await import(pathToFileURL(join(web, "scripts/next-type-includes.mjs")));
  env.DEEPTUTOR_NEXT_TSCONFIG = `tsconfig.leornian-dev-${port}.json`;
  await writeFile(join(web, env.DEEPTUTOR_NEXT_TSCONFIG),
    configureTypeIncludes(await readFile(join(web, "tsconfig.json"), "utf8"), env.DEEPTUTOR_NEXT_DIST_DIR));
  console.time("课程面板构建");
  const webInputs = await buildWatchedPane();
  console.timeEnd("课程面板构建");
  closeWatch = watchWeb(buildWatchedPane, webInputs);
}
const origin = `http://127.0.0.1:${port}`;
async function warmPages(signal) {
  const deadline = Date.now() + 30_000;
  for (const path of ["/programming/study", "/co-writer", "/learning/reading", "/calendar", "/kanban", "/notebooks"]) {
    for (;;) {
      try {
        const response = await fetch(origin + path, {
          signal: AbortSignal.any([signal, AbortSignal.timeout(90_000)]), redirect: "manual",
        });
        await response.arrayBuffer();
        if (!response.ok) console.warn(`预热 ${path} 返回 HTTP ${response.status}`);
        break;
      } catch (error) {
        if (signal.aborted) return;
        if (path !== "/programming/study" || error.cause?.code !== "ECONNREFUSED" || Date.now() >= deadline) {
          console.warn(`停止后台预热 ${path}：${error.message}`);
          return;
        }
        await delay(300);
      }
    }
  }
}
console.log(`Leornian · ${origin}/programming/study`);
const site = spawn(process.execPath,
  [next, ...(watch ? ["dev", bundler] : ["start"]), "--hostname", "127.0.0.1", "--port", String(port)],
  { env, cwd: web, stdio: "inherit", windowsHide: true });
const warmup = new AbortController();
if (watch && process.env.LEORNIAN_DEV_WARMUP !== "0") void warmPages(warmup.signal);
const stop = () => {
  warmup.abort();
  closeWatch?.();
  paneBuild?.kill();
  site.kill();
};
process.once("SIGTERM", stop);
process.once("SIGINT", stop);
process.once("exit", stop);
site.once("exit", (code) => {
  warmup.abort();
  closeWatch?.();
  paneBuild?.kill();
  process.exitCode = code ?? 0;
});
