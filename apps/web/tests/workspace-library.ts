import { execFileSync } from "node:child_process";
import path from "node:path";

// These cross-layer tests inspect the package installed from the backend lockfile.
const directory = execFileSync("uv", [
  "run", "--directory", path.resolve(process.cwd(), "../../backend"), "--no-sync", "python",
  "-c", "from importlib.util import find_spec; print(find_spec('deeptutor').submodule_search_locations[0])",
], { encoding: "utf8", windowsHide: true }).trim();

export const workspaceLibrary = (relative: string) => path.join(directory, relative);
