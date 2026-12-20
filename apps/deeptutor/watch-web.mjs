import { watch } from "node:fs";
import { resolve } from "node:path";
import { root, syncWebSources } from "./prepare.mjs";

export function watchWeb(buildPane, webInputs) {
  let timer, building = false, sync = false, rebuild = false, stopped = false;
  const changed = new Set();

  async function refresh() {
    building = true;
    const copy = sync;
    const files = rebuild ? undefined : new Set(changed);
    const build = rebuild || [...changed].some(path => !webInputs || webInputs.has(path));
    changed.clear();
    rebuild = false;
    sync = false;
    try {
      if (copy) await syncWebSources(files);
      if (stopped || !build) return;
      webInputs = await buildPane();
      console.log("课程面板已更新，打开的课程页面会自动刷新面板。");
    } catch (error) {
      webInputs = undefined;
      console.error("前端更新失败，仍使用上一次完成的课程面板。", error.message);
    } finally {
      building = false;
      if ((sync || rebuild) && !stopped) timer = setTimeout(refresh, 200);
    }
  }

  const watchers = [
    ["apps/deeptutor/web", true],
    ["apps/deeptutor/pane", false],
    ["apps/librechat", false],
    ["packages/api-contracts/src", true],
  ].map(([path, copy]) => watch(resolve(root, path), { recursive: true }, (_, name) => {
    if (name && /\.(?:test|spec)\.[^.]+$/.test(name)) return;
    if (path === "apps/deeptutor/web" && name) changed.add(name.replaceAll("\\", "/"));
    else rebuild = true;
    sync ||= copy || name === "NodeTeachingWindow.tsx";
    clearTimeout(timer);
    if (!building) timer = setTimeout(refresh, 200);
  }));

  return () => {
    stopped = true;
    clearTimeout(timer);
    for (const watcher of watchers) watcher.close();
  };
}
