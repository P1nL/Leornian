import { spawnSync } from "node:child_process";
import { join } from "node:path";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { upstream } from "./prepare.mjs";
const web = join(upstream, "web");
const parity = spawnSync(process.execPath, ["scripts/i18n_parity.mjs"], {
  cwd: web,
  stdio: "inherit",
  windowsHide: true,
});
if (parity.status !== 0) process.exit(parity.status ?? 1);
const catalog = (locale) =>
  JSON.parse(
    readFileSync(join(web, "locales", locale, "programming.json"), "utf8"),
  );
const en = catalog("en"),
  zh = catalog("zh");
const entries = (catalog, prefix = "") => Object.entries(catalog).flatMap(([key, value]) => {
  const path = `${prefix}${key}`;
  if (value && typeof value === "object") return entries(value, `${path}.`);
  assert(typeof value === "string" && value.trim(), `缺少课程界面文案：${path}`);
  return [path];
});
assert.deepEqual(entries(en).sort(), entries(zh).sort(), "课程界面的中英文字段不一致");
// Budgets cover uncompressed production entry scripts. Reader highlighter and math load on use.
for (const [path, kib] of [
  ["/programming/study", 1460],
  ["/programming/toolkit", 1460],
  ["/leornian-pane/index.html", 4120],
]) {
  const url = new URL(
      path,
      `http://127.0.0.1:${Number(process.env.DT_TEST_SHELL_PORT || 5184)}`,
    ),
    r = await fetch(url);
  if (!r.ok) throw Error(`No production build at ${path}: ${r.status}`);
  const html = await r.text();
  const scripts = [
    ...new Set(
      [...html.matchAll(/<script\b[^>]*?\bsrc="([^"]+)"/g)].map(
        (m) => new URL(m[1], url).href,
      ),
    ),
  ];
  if (!scripts.length) throw Error(`No entry scripts for ${path}`);
  let bytes = 0;
  for (const src of scripts) {
    if (new URL(src).origin !== url.origin)
      throw Error("Unexpected external entry script");
    const asset = await fetch(src);
    if (!asset.ok) throw Error(`Missing script for ${path}`);
    bytes += (await asset.arrayBuffer()).byteLength;
  }
  console.log(`${path}: ${Math.ceil(bytes / 1024)} / ${kib} KiB`);
  if (bytes > kib * 1024) process.exitCode = 1;
}
