import { createRequire } from "node:module";
import { cp, mkdir, readFile, readdir, rename, writeFile } from "node:fs/promises";
import { relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { root, upstream } from "./prepare.mjs";
import { clientRoot } from "../librechat/pinned-client.mjs";

const pinned = createRequire(resolve(clientRoot, "package.json")),
  resolveHere = resolve(clientRoot, "src/main.tsx");
const watchPort = process.argv.find(arg => arg.startsWith("--watch-port="))?.slice("--watch-port=".length);
const watch = watchPort !== undefined;
if (watch && (!/^\d{1,5}$/.test(watchPort) || Number(watchPort) < 1 || Number(watchPort) > 65535))
  throw Error("Invalid course pane watch port");
const pane = resolve(root, "apps/deeptutor/pane");
const webInputs = new Set();
const webRoots = [resolve(root, "apps/deeptutor/web"), resolve(upstream, "web")];
const acceptancePort = new URL(import.meta.url).searchParams.get("acceptance");
if (acceptancePort && !/^\d{1,5}$/.test(acceptancePort)) throw Error("Invalid acceptance port");
const published = resolve(upstream, "web/public", acceptancePort ? `leornian-pane-acceptance-${acceptancePort}`
  : watch ? `leornian-pane-dev-${watchPort}` : "leornian-pane");
const out = watch ? resolve(root, `.local/deeptutor-pane-watch-build-${watchPort}`) : published;
const { build } = await import(pathToFileURL(pinned.resolve("vite")).href);
await build({
  root: pane,
  configFile: false,
  envDir: false,
  base: "./",
  publicDir: false,
  logLevel: "warn",
  resolve: {
    alias: [
      { find: "~/components/Chat/Messages/Content/Markdown", replacement: resolve(pane, "Markdown.tsx") },
      { find: "~", replacement: resolve(clientRoot, "src") },
      { find: "@", replacement: resolve(upstream, "web") },
    ],
    dedupe: ["react", "react-dom"],
  },
  plugins: [
    {
      name: "shared-course-dependencies",
      enforce: "pre",
      load(id) {
        if (!watch || id.startsWith("\0")) return;
        const file = id.split("?")[0];
        for (const directory of webRoots) {
          const path = relative(directory, file).replaceAll("\\", "/");
          if (!path.startsWith("../") && !path.startsWith("node_modules/")) webInputs.add(path);
        }
      },
      async resolveId(id, importer, options) {
        if (
          !importer ||
          !/\/(?:apps\/|DeepTutor-product\/web\/(?:leornian|hooks|shared\/ui|components\/(?:activity|common|settings|layout)|vendor\/thinking-orbs)\/)/.test(importer.replaceAll("\\", "/")) ||
          /^(?:\.|\/|~|[a-zA-Z]:|virtual:|\0)/.test(id)
        )
          return;
        return this.resolve(id, resolveHere, { ...options, skipSelf: true });
      },
    },
  ],
  oxc: { jsx: { runtime: "automatic" } },
  define: { "process.env.NODE_ENV": '"production"', "process.env": "{}", global: "globalThis" },
  css: { postcss: { plugins: [] } },
  build: {
    outDir: out,
    emptyOutDir: true,
    reportCompressedSize: false,
    rolldownOptions: {
      onwarn(warn, report) {
        if (warn.code !== "MODULE_LEVEL_DIRECTIVE") report(warn);
      },
    },
  },
});
await mkdir(resolve(out, "licenses"), { recursive: true });
for (const [source, name] of [
  [resolve(upstream, "LICENSE"), "DeepTutor.txt"],
  [resolve(clientRoot, "../LICENSE"), "LibreChat.txt"],
  ...["PHOSPHOR-LICENSE.txt", "CCS-LICENSE.txt"].map((f) => [resolve(root, "apps/librechat", f), f]),
])
  await cp(source, resolve(out, "licenses", name));
// Compile the reused components' baseline CSS without building the retired web app.
const base = resolve(clientRoot, "src/style.css");
const sources = [pane, resolve(root, "apps/librechat")]
  .map(path => relative(resolve(base, ".."), path).replaceAll("\\", "/"));
const styleInputs = [
  pinned.resolve("@librechat/client/style.css"),
  base,
  resolve(clientRoot, "src/mobile.css"),
  pinned.resolve("katex/dist/katex.min.css"),
];
await build({
  root: clientRoot,
  configFile: false,
  envDir: false,
  base: "./",
  publicDir: false,
  logLevel: "warn",
  css: { postcss: { plugins: [pinned("@tailwindcss/postcss")({ base: clientRoot })] } },
  plugins: [{
    name: "course-compat-style-sources",
    enforce: "pre",
    resolveId(id) {
      if (id === "course-compat") return "\0course-compat";
    },
    async load(id) {
      if (id === "\0course-compat")
        return styleInputs.map(path => `import ${JSON.stringify(path.replaceAll("\\", "/"))};`).join("\n");
      return id === base.replaceAll("\\", "/")
        ? (await readFile(base, "utf8")) + sources.map(path => `\n@source "${path}";`).join("")
        : null;
    },
  }],
  build: {
    outDir: out,
    emptyOutDir: false,
    cssCodeSplit: false,
    reportCompressedSize: false,
    rolldownOptions: {
      input: "course-compat",
      output: {
        assetFileNames: "[name]-[hash][extname]",
      },
    },
  },
});
const html = resolve(out, "index.html");
const compat = (await readdir(out)).find(name => /^style-[\w-]+\.css$/.test(name));
if (!compat) throw Error("Missing course component styles");
const page = (await readFile(html, "utf8")).replace(
  "<head>",
  `<head><link rel="stylesheet" data-course-base href="./${compat}">`,
);
if (watch) {
  await cp(out, published, { recursive: true, filter: source => source !== html });
  await cp(resolve(pane, "dev-reload.mjs"), resolve(published, "dev-reload.mjs"));
  const next = resolve(published, "index.html.next");
  await writeFile(next, page.replace("</head>",
    `<meta name="course-pane-build" content="${Date.now()}"><script type="module" src="./dev-reload.mjs"></script></head>`));
  await rename(next, resolve(published, "index.html"));
  process.send?.({ webInputs: [...webInputs] });
} else {
  await writeFile(html, page);
}
