import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const launcher = readFileSync("run.mjs", "utf8");

test("development reads the workspace directly and passes through Node options", () => {
  const root = JSON.parse(readFileSync("../../package.json", "utf8"));
  assert.equal(root.scripts.dev, "node apps/web/run.mjs --watch --port 5184");
  assert.match(launcher, /\.\.\.process\.env/);
  assert.doesNotMatch(launcher, /NODE_OPTIONS:|--max-old-space-size|prepare\.mjs|\.local\/upstream/);
});

test("dev and acceptance isolate both the main application and the course pane", () => {
  for (const mode of ["dev", "acceptance"]) {
    assert.ok(launcher.includes(`.next-leornian-${mode}-\${port}`));
    assert.ok(launcher.includes(`leornian-pane-${mode}-\${port}`));
  }
  assert.match(launcher, /LEORNIAN_DEV_BUNDLER/);
  assert.match(launcher, /LEORNIAN_DEV_WARMUP/);
});
