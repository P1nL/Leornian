import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { root } from "./paths.mjs";
import { publishWorkspaceOwner } from "./leornian/workspace-identity.mjs";

const state = join(root, ".local/deeptutor-owner");
const session = await readFile(join(state, "session.json"), "utf8").catch(error => {
  if (error.code !== "ENOENT") throw error;
});
if (session) await publishWorkspaceOwner(state, JSON.parse(session).actor.id);
