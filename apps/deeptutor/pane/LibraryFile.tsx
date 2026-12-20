import { useEffect, useState } from "react";
import { ReadPlaceholder } from "./CourseUI";
import { Library } from "lucide-react";
import { materialFileFormat } from "../../librechat/native-material-upload.mjs";
import { Button, Field, InlineAlert, selectClass } from "./dt-ui";
import { CourseFold } from "./CourseUI";

type FileEntry = { type: string; name: string; size: number };
const segment = (s: string) =>
  s !== "" && s !== "." && s !== ".." && !/[\\\0]/.test(s);
const address = (path: string) => {
  const url = new URL("/api/knowledge-bases/" + path, location.origin);
  const search = new URLSearchParams(window.parent.location.search);
  url.searchParams.set(
    "dt_workspace",
    search.get("dt_workspace") ??
      search.get("workspace") ??
      sessionStorage.getItem("deeptutor:workspace") ??
      "",
  );
  return url;
};
async function read(path: string, signal?: AbortSignal) {
  const res = await fetch(address(path), {
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
  if (res.status === 404 && path === "list")
    throw Error("此 Leornian 工作区未启用知识库。可在下方直接选择原文件。");
  if (!res.ok) throw Error(`无法读取知识库资料（${res.status}）。`);
  return res;
}
export default function LibraryFile({
  choose,
}: {
  choose: (file: File, label: string) => void;
}) {
  const [open, toggle] = useState(false),
    [libs, setLibs] = useState<string[]>([]),
    [kb, select] = useState("");
  const [entries, list] = useState<FileEntry[] | null>(null),
    [name, selectName] = useState(""),
    [error, show] = useState(""),
    [busy, lock] = useState(false);
  useEffect(() => {
    if (!open) return;
    const ctl = new AbortController();
    void read("list", ctl.signal)
      .then((r) => r.json())
      .then((v) => {
        if (!ctl.signal.aborted)
          setLibs(
            (Array.isArray(v) ? v : (v.knowledge_bases ?? []))
              .map((x: { name: string }) => x.name)
              .filter((x: string) => segment(x) && !x.includes("/")),
          );
      })
      .catch((e) => {
        if (!ctl.signal.aborted) show(e.message);
      });
    return () => ctl.abort();
  }, [open]);
  useEffect(() => {
    if (!kb) return;
    const ctl = new AbortController();
    list(null);
    selectName("");
    show("");
    void read(encodeURIComponent(kb) + "/files", ctl.signal)
      .then((r) => r.json())
      .then((v) => {
        if (!ctl.signal.aborted)
          list(
            v.files.filter(
              (f: FileEntry) =>
                f.type === "file" &&
                f.size > 0 &&
                f.size <= 20_000_000 &&
                f.name.split("/").every(segment) &&
                materialFileFormat(f.name),
            ),
          );
      })
      .catch((e) => {
        if (!ctl.signal.aborted) show(e.message);
      });
    return () => ctl.abort();
  }, [kb]);
  return (
    <CourseFold title="从知识库选教材" icon={Library} onOpen={toggle}>
      {open && (
        <div className="space-y-2">
          <Field label="知识库">
            <select
              className={selectClass}
              value={kb}
              disabled={busy}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">选择知识库</option>
              {libs.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </Field>
          {kb && (
            <Field label="原文件">
              <select
                className={selectClass}
                value={name}
                disabled={busy || !entries?.length}
                onChange={(e) => selectName(e.target.value)}
              >
                <option value="">选择原文件</option>
                {entries?.map((f) => (
                  <option key={f.name}>{f.name}</option>
                ))}
              </select>
            </Field>
          )}
          {kb && !entries && !error && <ReadPlaceholder label="正在读取原文件…" />}
          {kb && entries?.length === 0 && <p className="course-hint">此库没有可导入的原文件。</p>}
          <Button
            size="sm"
            variant="secondary"
            loading={busy}
            disabled={!name}
            onClick={async () => {
              const expected = entries?.find((f) => f.name === name);
              if (!expected) return;
              lock(true);
              show("");
              try {
                const r = await read(
                  encodeURIComponent(kb) +
                    "/files/" +
                    name.split("/").map(encodeURIComponent).join("/"),
                );
                const declared = r.headers.get("content-length");
                if (declared !== null && Number(declared) !== expected.size)
                  throw Error("原文件大小已变化，请重新选择。");
                const blob = await r.blob();
                if (blob.size !== expected.size || blob.size > 20_000_000)
                  throw Error("文件大小与所选版本不符。");
                choose(
                  new File([blob], name.split("/").pop()!, { type: blob.type }),
                  `${kb} / ${name}`,
                );
              } catch (e) {
                show((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            选用文件并设置用途
          </Button>
          {error && <InlineAlert tone="danger">{error}</InlineAlert>}
        </div>
      )}
    </CourseFold>
  );
}
