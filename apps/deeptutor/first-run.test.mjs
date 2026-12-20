import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { chatPermission, setupStep } from "./web/leornian/first-run-store.mjs";
import { wslStatus } from "./web/leornian/wsl-status.mjs";

test("resuming or completing setup does not grant execution; revoking invalidates the old grant", async () => {
  const root = await mkdtemp(join(tmpdir(), "leornian-setup-"));
  const owner = { actor: { id: "e50363e8-fdb3-4078-a0a3-b6392bf5c18a" }, token: "local-test-token" };
  try {
    assert.equal(await setupStep(root), "welcome");
    await setupStep(root, "environment");
    assert.equal(await setupStep(root), "environment");
    await setupStep(root, "complete");
    assert.equal(await chatPermission(root, owner), false);
    await chatPermission(root, owner, true);
    const saved = () => readFile(join(root, "workspace/chat-runner.json"), "utf8");
    const original = await saved();
    assert.equal(original.includes(owner.token), false);
    assert.equal(await chatPermission(root, { ...owner, token: "another-session" }), false);
    await chatPermission(root, owner, true);
    assert.equal(await saved(), original);
    await chatPermission(root, owner, false);
    assert.equal(await chatPermission(root, owner), false);
    await chatPermission(root, owner, true);
    assert.notEqual(JSON.parse(await saved()).grant_id, JSON.parse(original).grant_id);
  } finally { await rm(root, { recursive: true, force: true }); }
});

test("WSL detection is local, read-only, and does not equate WSL 1 with WSL 2", async () => {
  const calls = [];
  const invoke = async (_file, args) => {
    calls.push(args);
    return { stdout: Buffer.from(args[0] === "--status" ? "默认版本: 1\r\n" : "* Personal Running 2\r\n", "utf16le") };
  };
  assert.equal(await wslStatus("linux", invoke), "not_windows");
  assert.equal(await wslStatus("win32", invoke), "detected");
  assert.deepEqual(calls, [["--status"], ["--list", "--verbose"]]);
  assert.equal(await wslStatus("win32", async () => ({ stdout: Buffer.from("Default version: 1\r\n") })), "not_detected");
});
