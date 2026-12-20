import { execFile } from "node:child_process";
import { join } from "node:path";
import { promisify } from "node:util";

const run = promisify(execFile);
export function wslText(buffer) {
  return buffer.toString(buffer.includes(0) ? "utf16le" : "utf8").replace(/\u0000/g, "");
}

export async function wslStatus(platform = process.platform, invoke = run) {
  if (platform !== "win32") return "not_windows";
  const executable = join(process.env.SystemRoot || "C:\\Windows", "System32", "wsl.exe");
  const options = { encoding: "buffer", windowsHide: true, timeout: 4000, maxBuffer: 65536 };
  try {
    const { stdout } = await invoke(executable, ["--status"], options);
    if (/[:：]\s*2[ \t]*$/m.test(wslText(stdout).replaceAll("\r", ""))) return "detected";
    const list = await invoke(executable, ["--list", "--verbose"], options);
    return /[ \t]2[ \t]*$/m.test(wslText(list.stdout).replaceAll("\r", "")) ? "detected" : "not_detected";
  } catch (error) {
    return error.killed || error.code === "ETIMEDOUT" ? "unknown" : "not_detected";
  }
}
