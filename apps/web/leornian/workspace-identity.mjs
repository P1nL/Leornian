import { randomUUID } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import { join } from "node:path";

export async function publishWorkspaceOwner(state, actor) {
  if (!/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(actor))
    throw Error("Invalid local workspace identity");
  const directory = join(state, "workspace");
  const file = join(directory, "identity.json"), data = JSON.stringify({ actor });
  const saved = await readFile(file, "utf8").catch(e => {
    if (e.code !== "ENOENT") throw e;
  });
  if (saved === data) return;
  await mkdir(directory, { recursive: true, mode: 0o700 });
  const temporary = `${file}.${randomUUID()}.tmp`;
  await writeFile(temporary, data, { flag: "wx", mode: 0o600 });
  await rename(temporary, file);
}
