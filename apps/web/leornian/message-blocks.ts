import type { components } from "@leornian/api-contracts";
import { validSimulation } from "./simulation";

type Schema = components["schemas"];
export type MessageBlock = NonNullable<Schema["Turn"]["content_blocks"]>[number];
export type Widget = Exclude<MessageBlock, { kind: "markdown" }>;
export type LocalValues = Record<string, number | string>;

const name = /^[a-zA-Z][a-zA-Z0-9_-]{0,47}$/;
const entrypoints = {
  python: "main.py", javascript: "main.js", typescript: "main.ts", java: "Main.java",
  go: "main.go", csharp: "Program.cs", c: "main.c", cpp: "main.cpp", rust: "main.rs", bash: "main.sh",
};
const languages = new Set(Object.keys(entrypoints));
const text = (s: unknown, max = 120) => typeof s === "string" && s.length > 0 && s.length <= max;
const values = (items: unknown) => Array.isArray(items) && items.length > 0 && items.length <= 48 &&
  items.every(x => typeof x === "number" ? Math.abs(x) <= 1e9 : typeof x === "string" && x.length <= 80);

function widget(json: string): Widget | null {
  if (json.length > 24000) return null;
  try {
    const w = JSON.parse(json);
    if (!w || w.v !== 1 || typeof w.id !== "string" || !name.test(w.id) || !text(w.title)) return null;
    if (w.group != null && (typeof w.group !== "string" || !name.test(w.group))) return null;
    if (w.revision === undefined) w.revision = 1;
    if (!Number.isInteger(w.revision) || w.revision < 1 || w.revision > 100000) return null;
    const fields: Record<string, string[]> = {
      slice: ["items"], quadratic: ["coefficients"], compare: ["rows"], timeline: ["rows"],
      simulation: ["axis", "parameters", "steps"],
      algorithm: ["frames", "source", "language"], code: ["source", "language"], study: ["goal"],
    };
    if (!Object.hasOwn(fields, w.kind)) return null;
    if (w.link != null && (!w.group || !Array.isArray(w.link) || !w.link.length || w.link.length > 6 ||
        new Set(w.link).size !== w.link.length ||
        !w.link.every((k: unknown) => typeof k === "string" && /^[a-zA-Z][a-zA-Z0-9_]{0,31}$/.test(k)))) return null;
    const allowed = new Set(["v", "id", "kind", "title", "group", "link", "revision", ...fields[w.kind]]);
    if (Object.keys(w).some(key => !allowed.has(key))) return null;
    switch (w.kind) {
      case "simulation":
        return validSimulation(w) ? w : null;
      case "slice":
        return values(w.items) ? w : null;
      case "quadratic":
        return Array.isArray(w.coefficients) && w.coefficients.length === 3 &&
          w.coefficients.every((x: unknown) => typeof x === "number" && Math.abs(x) <= 10) ? w : null;
      case "timeline":
      case "compare":
        return Array.isArray(w.rows) && w.rows.length >= 2 && w.rows.length <= 24 &&
          w.rows.every((r: Schema["ComparisonRow"]) => r && text(r.label) && text(r.text, 1600)
            && Object.keys(r).length === 2) ? w : null;
      case "code":
        return languages.has(w.language) && text(w.source, 12000) ? w : null;
      case "algorithm":
        if (w.language === undefined) w.language = "python";
        return languages.has(w.language) && (w.source == null || text(w.source, 12000)) &&
          Array.isArray(w.frames) && w.frames.length >= 2 && w.frames.length <= 64 &&
          w.frames.every((f: Schema["AlgorithmFrame"]) => f && text(f.label) && values(f.values)
            && Object.keys(f).length === 2) ? w : null;
      case "study":
        return text(w.goal, 240) && w.goal.trim().length >= 3 ? w : null;
    }
  } catch { return null; }
  return null;
}

function control(block: Widget, key: string) {
  if (block.kind === "quadratic" && /^[abc]$/.test(key)) {
    const index = "abc".indexOf(key);
    return { key: String(index), domain: `number:-10:10:${block.coefficients[index]}` };
  }
  if (block.kind === "simulation") {
    const p = block.parameters.find(item => item.key === key);
    if (p) return { key, domain: `number:${p.low}:${p.high}:${p.value}` };
  }
  if (key === "frame" && (block.kind === "algorithm" || block.kind === "timeline")) {
    return { key, domain: `step:${block.kind === "algorithm" ? block.frames.length : block.rows.length}` };
  }
  if (block.kind === "compare" && key === "term") return { key, domain: "text" };
  if (block.kind === "slice" && ["start", "stop", "step"].includes(key)) return { key, domain: "index" };
}

export function linkedControls(left: Widget, right: Widget): [string, string][] {
  if (!left.group || left.group !== right.group || !left.link?.length ||
      JSON.stringify(left.link) !== JSON.stringify(right.link)) return [];
  const keys: [string, string][] = [];
  for (const name of left.link) {
    const a = control(left, name), b = control(right, name);
    if (!a || !b || a.domain !== b.domain) return [];
    keys.push([a.key, b.key]);
  }
  return keys;
}

/** Only a closed, top-level fence can become interactive. Ordinary code examples stay literal. */
export function splitReply(content: string, streaming: boolean): MessageBlock[] {
  if (!content.includes("```leornian-ui")) return [{ kind: "markdown", text: content }];
  const blocks: MessageBlock[] = [];
  const ids = new Set<string>();
  let start = 0;
  let fence: { marker: string; start: number; body: number; inline: boolean } | undefined;
  for (const match of content.matchAll(/^( {0,3})(`{3,}|~{3,})([^\n]*)$/gm)) {
    const [line, spaces, marker, info] = match;
    const pos = match.index!;
    if (!fence) {
      fence = { marker, start: pos, body: pos + line.length + 1,
        inline: !spaces && marker === "```" && info.trim() === "leornian-ui" };
      continue;
    }
    if (marker[0] !== fence.marker[0] || marker.length < fence.marker.length || info.trim()) continue;
    if (fence.inline && !spaces && marker === "```" && ids.size < 8) {
      const parsed = widget(content.slice(fence.body, pos));
      if (parsed && !ids.has(parsed.id)) {
        if (fence.start > start) blocks.push({ kind: "markdown", text: content.slice(start, fence.start) });
        ids.add(parsed.id);
        blocks.push(parsed);
        start = pos + line.length;
      }
    }
    fence = undefined;
  }
  const end = streaming && fence?.inline ? fence.start : content.length;
  if (start < end) blocks.push({ kind: "markdown", text: content.slice(start, end) });
  return blocks;
}

export function sliceIndices(size: number, start: number | null, stop: number | null, step: number) {
  if (!Number.isSafeInteger(step) || !step) return [];
  const bound = (i: number) => {
    const offset = i < 0 ? i + size : i;
    return step > 0 ? Math.max(0, Math.min(size, offset)) : Math.max(-1, Math.min(size - 1, offset));
  };
  const first = start === null ? (step > 0 ? 0 : size - 1) : bound(start);
  const end = stop === null ? (step > 0 ? size : -1) : bound(stop);
  const indices: number[] = [];
  for (let i = first; step > 0 ? i < end : i > end; i += step) indices.push(i);
  return indices;
}

export function codeProject(language: Schema["EditorBlock"]["language"], source: string) {
  const path = entrypoints[language];
  return { language, entrypoint: path, files: [{ path, content: source }] };
}
