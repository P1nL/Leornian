import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, rename, unlink, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";

export const setupSteps = ["welcome", "model", "environment", "complete"];

async function read(path, fallback) {
  try { return JSON.parse(await readFile(path, "utf8")); }
  catch (error) { if (error.code === "ENOENT") return fallback; throw error; }
}

async function save(path, value) {
  await mkdir(dirname(path), { recursive: true, mode: 0o700 });
  const temp = `${path}.${randomUUID()}.tmp`;
  await writeFile(temp, JSON.stringify(value), { flag: "wx", mode: 0o600 });
  await rename(temp, path);
}

export async function setupStep(directory, next) {
  const path = join(directory, "first-run.json");
  if (next !== undefined) {
    if (!setupSteps.includes(next)) throw new TypeError("Invalid setup step");
    await save(path, { step: next });
  }
  const saved = await read(path, {});
  return setupSteps.includes(saved?.step) ? saved.step : "welcome";
}

export async function chatPermission(directory, owner, enabled) {
  const path = join(directory, "workspace", "chat-runner.json");
  if (enabled === false) {
    await unlink(path).catch(error => { if (error.code !== "ENOENT") throw error; });
    return false;
  }
  const stored = await read(path, null);
  const digest = createHash("sha256").update(owner.token).digest("hex");
  if (stored?.actor === owner.actor.id && stored.session_digest === digest) return true;
  if (enabled !== true) return false;
  await save(path, { actor: owner.actor.id, session_digest: digest, grant_id: randomUUID() });
  return true;
}
