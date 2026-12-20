import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";
const root = fileURLToPath(new URL("../../", import.meta.url));
const frontendPort = Number(process.argv[2] || 5184);
let workspaceKey = "";
try { workspaceKey = readFileSync(resolve(root, ".local/deeptutor-runtime/.course-bridge-key"), "utf8").trim(); }
catch {}
const components = [
  ["Leornian 后端", 8088, "/health/ready"],
  ["工作区 API", 8088, "/api/modules"],
  ["产品前端", frontendPort, "/programming/study"],
];
const checks = await Promise.all(
  components.map(async ([name, port, path]) => {
    try {
      const r = await fetch(`http://127.0.0.1:${port}${path}`, {
        signal: AbortSignal.timeout(4500),
        ...(path === "/api/modules" && { headers: { "X-Leornian-Workspace": workspaceKey } }),
      });
      const ok = r.ok && (path !== "/health/ready" || (await r.json()).ready === true);
      return { name, port, ok };
    } catch {
      return { name, port, ok: false };
    }
  }),
);
const docker = spawnSync(
  "docker",
  ["version", "--format", "{{.Server.Version}}"],
  { encoding: "utf8", timeout: 5000, windowsHide: true },
);
checks.push({
  name: "本机容器引擎",
  ok: docker.status === 0,
  version: docker.stdout?.trim() || null,
});
for (const [name, path] of [
  ["固定版本 DT", "web/package.json"],
  ["课程面板", "web/public/leornian-pane/index.html"],
  ["生产界面", "web/.next-leornian/BUILD_ID"],
])
  checks.push({
    name,
    ok: existsSync(resolve(root, ".local/upstream/DeepTutor-product", path)),
  });
console.log(
  JSON.stringify(
    {
      checks,
      logs: {
        backend:
          "docker compose --env-file .env -f infra/compose.yaml logs api worker material-worker relay",
        startup: resolve(root, ".runtime"),
      },
    },
    null,
    2,
  ),
);
process.exitCode = checks.some((x) => !x.ok) ? 1 : 0;
