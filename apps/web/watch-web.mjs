import { watch } from "node:fs";
import { resolve } from "node:path";
import { courseUI, root, web } from "./paths.mjs";

export function watchWeb(buildPane, webInputs) {
  let timer, building = false, rebuild = false, stopped = false;

  async function refresh() {
    building = true;
    rebuild = false;
    try {
      webInputs = await buildPane();
      console.log("课程面板已更新，打开的课程页面会自动刷新面板。");
    } catch (error) {
      webInputs = undefined;
      console.error("前端更新失败，仍使用上一次完成的课程面板。", error.message);
    } finally {
      building = false;
      if (rebuild && !stopped) timer = setTimeout(refresh, 200);
    }
  }

  function monitor(directory, webPath) {
    return watch(directory, { recursive: true }, (_, name) => {
      if (name && /\.(?:test|spec)\.[^.]+$/.test(name)) return;
      if (name && webPath && webInputs && !webInputs.has(`${webPath}/${name.replaceAll("\\", "/")}`)) return;
      rebuild = true;
      clearTimeout(timer);
      if (!building) timer = setTimeout(refresh, 200);
    });
  }
  const watchers = [
    ...["pane", "src", "styles"].map(path => monitor(resolve(courseUI, path))),
    monitor(resolve(root, "packages/api-contracts/src")),
    ...["components", "context", "features", "hooks", "leornian", "lib", "shared", "vendor"]
      .map(path => monitor(resolve(web, path), path)),
  ];

  return () => {
    stopped = true;
    clearTimeout(timer);
    for (const watcher of watchers) watcher.close();
  };
}
