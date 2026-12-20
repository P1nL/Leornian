import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import type { components } from "@leornian/api-contracts";
import { BookOpen, Highlighter, MessageSquare } from "lucide-react";
import { nativeRequest } from "../../librechat/native-client.mjs";
import { Button, EmptyState, Field, InlineAlert, inputClass, selectClass } from "./dt-ui";
import { CourseFold, ReadPlaceholder } from "./CourseUI";
import { SlidingPane } from "../web/leornian/SlidingPane";
import { langForFilename } from "../../../.local/upstream/DeepTutor-product/web/lib/code-languages";
import PdfPage from "./PdfPage";
const SourceCode = lazy(() => import("./SourceCode"));

type S = components["schemas"];
type Ref = S["MaterialRef"];
type Ask = (text: string, locator: Ref) => Promise<void>;
const usable = (d: S["DocumentVersion"]) =>
  d.content_state !== "purged" &&
  d.permission.status === "allowed" &&
  d.permission.purposes.includes("teaching") &&
  [d.permission.use_until, d.permission.retain_until].every(
    (t) => !t || Date.parse(t) > Date.now(),
  );
async function data<T>(path: string, c: AbortController): Promise<T> {
  return nativeRequest(path, { signal: c.signal });
}
async function digest(text: string) {
  return Array.from(
    new Uint8Array(
      await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)),
    ),
    (n) => n.toString(16).padStart(2, "0"),
  ).join("");
}
async function exactSelected(
  root: HTMLElement,
  block: S["DocumentBlock"],
): Promise<Ref | null> {
  const selected = window.getSelection();
  if (!selected || selected.rangeCount !== 1 || selected.isCollapsed)
    return null;
  const r = selected.getRangeAt(0);
  if (!root.contains(r.startContainer) || !root.contains(r.endContainer))
    return null;
  const prior = r.cloneRange();
  prior.selectNodeContents(root);
  prior.setEnd(r.startContainer, r.startOffset);
  const start = Array.from(prior.toString()).length,
    raw = r.toString(),
    length = Array.from(raw).length;
  if (
    !length ||
    length > 4000 ||
    Array.from(block.text)
      .slice(start, start + length)
      .join("") !== raw
  )
    return null;
  return {
    ...block.ref,
    selection_id: null,
    span: {
      start: block.ref.span.start + start,
      end: block.ref.span.start + start + length,
    },
    content_digest: await digest(raw),
  };
}
export default function MaterialReader({
  actor,
  goal,
  epoch,
  ask,
  onSources,
}: {
  actor: string;
  goal: string;
  epoch: number;
  ask?: Ask;
  onSources: () => void;
}) {
  const [docs, setDocs] = useState<S["DocumentVersion"][] | null>(null),
    [chosen, setChosen] = useState(""),
    [error, setError] = useState(""),
    [attempt, retry] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    let cursor = "";
    const found: S["DocumentVersion"][] = [];
    void (async () => {
      do {
        const items = await data<S["DocumentVersion"][]>(
          `/v1/goals/${goal}/materials?limit=100${cursor ? `&after=${cursor}` : ""}`,
          c,
        );
        found.push(...items.filter(usable));
        cursor = items.length === 100 ? items[99].document_id : "";
      } while (cursor && !c.signal.aborted);
      if (!c.signal.aborted) {
        setDocs(found);
        setError("");
      }
    })().catch((e) => {
      if (!c.signal.aborted) {
        setDocs([]);
        setError(e.message);
      }
    });
    return () => c.abort();
  }, [goal, epoch, attempt]);
  const doc = docs?.find((x) => x.document_id === chosen);
  return (
    <section className="dt-binding course-reader">
      <Field label="打开已授权教材">
        <select
          className={selectClass}
          value={chosen}
          disabled={!docs?.length}
          onChange={(e) => setChosen(e.target.value)}
        >
          <option value="">选择教材</option>
          {docs?.map((d) => (
            <option key={d.document_id} value={d.document_id}>
              {d.title} · v{d.revision}
            </option>
          ))}
        </select>
      </Field>
      {!docs && !error && <ReadPlaceholder label="正在读取教材" />}
      {docs?.length === 0 && !error && <EmptyState compact icon={<BookOpen size={18} />} title="还没有可阅读的教材"
        description="在「教材来源」添加原文件，并允许用于对话教学。"
        action={<Button size="sm" variant="secondary" onClick={onSources}>查看教材来源</Button>} />}
      {error && (
        <InlineAlert
          tone="danger"
          action={
            <Button size="sm" onClick={() => retry((n) => n + 1)}>
              重新读取
            </Button>
          }
        >
          {error}
        </InlineAlert>
      )}
      {doc && usable(doc) && (
        <div className="dt-content-switch" data-material-reader="" key={`${actor}:${goal}:${epoch}`}>
        <SlidingPane paneKey={`${doc.document_id}:${doc.revision}:${doc.permission.revision}`}
          order={docs?.indexOf(doc)} waitLabel="正在读取教材正文…">
        <Book
          key={`${actor}:${doc.document_id}:${doc.revision}:${doc.permission.revision}:${epoch}`}
          actor={actor}
          doc={doc}
          ask={ask}
        />
        </SlidingPane>
        </div>
      )}
    </section>
  );
}
function Book({
  actor,
  doc,
  ask,
}: {
  actor: string;
  doc: S["DocumentVersion"];
  ask?: Ask;
}) {
  const key = `leornian.read:${actor}:${doc.document_id}:${doc.revision}`,
    params = `document_id=${doc.document_id}&revision=${doc.revision}`;
  const [after, to] = useState(() => {
    const n = Number(localStorage.getItem(key) ?? -1);
    return Number.isInteger(n) && n >= -1 ? n : -1;
  });
  const [page, setPage] = useState<S["DocumentBlockPage"] | null>(null),
    [outline, setOutline] = useState<
      { section_path: string[]; ordinal: number }[]
    >([]),
    [marks, setMarks] = useState<S["ReaderMark"][]>([]);
  const [chosen, select] = useState<Ref | null>(null),
    [filter, setFilter] = useState(""),
    [question, setQuestion] = useState(""),
    [error, setError] = useState(""),
    [busy, lock] = useState(false),
    [expired, expire] = useState(false),
    [status, say] = useState("");
  const [version, refresh] = useState(0),
    [target, point] = useState<Ref | null>(null),
    generation = useRef(0);
  const [physical, showPage] = useState(0);
  const [reading, setReading] = useState(true);
  const language = langForFilename(doc.title);
  useEffect(() => {
    const ds = [doc.permission.use_until, doc.permission.retain_until]
      .filter(Boolean)
      .map((s) => Date.parse(s!));
    if (!ds.length) return;
    let t: ReturnType<typeof setTimeout>;
    const check = () => {
      const ms = Math.min(...ds) - Date.now();
      if (ms <= 0) {
        expire(true);
        setPage(null);
        select(null);
      } else t = setTimeout(check, Math.min(ms, 2147483647));
    };
    check();
    return () => clearTimeout(t);
  }, [doc]);
  useLayoutEffect(() => {
    generation.current++;
    select(null);
    setReading(true);
    setError("");
  }, [after, version]);
  useEffect(() => {
    const c = new AbortController();
    if (expired) return;
    void Promise.all([
      data<S["DocumentBlockPage"]>(
        `/v1/documents/${doc.document_id}/versions/${doc.revision}/blocks?purpose=teaching&after=${after}&limit=12`,
        c,
      ),
      data<{ section_path: string[]; ordinal: number }[]>(
        `/v1/material-reader/outline?${params}`,
        c,
      ),
      data<S["ReaderMark"][]>(`/v1/material-reader/marks?${params}`, c),
    ])
      .then(([p, o, m]) => {
        if (!c.signal.aborted) {
          setPage(p);
          setReading(false);
          setOutline(o);
          setMarks(m);
          localStorage.setItem(key, String(after));
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) {
          setPage(null);
          setReading(false);
          setError(e.message);
        }
      });
    return () => c.abort();
  }, [key, after, version, expired]);
  useEffect(
    () => () => {
      generation.current++;
    },
    [],
  );
  if (expired || !usable(doc)) return <InlineAlert tone="warning">教材使用期限已到。</InlineAlert>;
  async function act(fn: () => Promise<void>) {
    lock(true);
    setError("");
    say("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <>
      <div className="reader-navigation">
      <Field label="目录">
        <input
          className={inputClass}
          value={filter}
          placeholder="查找章节"
          onChange={(e) => setFilter(e.target.value)}
        />
      </Field>
      <select
        className={selectClass}
        aria-label="跳转章节"
        value=""
        onChange={(e) => {
          if (e.target.value !== "") {
            point(null);
            to(Number(e.target.value) - 1);
          }
        }}
      >
        <option value="">跳转至章节…</option>
        {outline
          .filter((x) =>
            x.section_path
              .join(" / ")
              .toLowerCase()
              .includes(filter.toLowerCase()),
          )
          .map((x) => (
            <option value={x.ordinal} key={x.ordinal}>
              {x.section_path.join(" / ") || "开篇"}
            </option>
          ))}
      </select>
      </div>
      {!!marks.length && (
        <CourseFold title={`我的划线（${marks.length}）`} icon={Highlighter}>
          {marks.map((m, i) => (
            <Button
              key={m.id}
              size="sm"
              variant="ghost"
              onClick={() =>
                void act(async () => {
                  const b = await nativeRequest("/v1/material-reader/resolve", {
                    method: "POST",
                    body: JSON.stringify(m.locator),
                  });
                  point(m.locator);
                  to(b.ordinal - 1);
                })
              }
            >
              划线 {i + 1} · 位置 {m.locator.span.start}
            </Button>
          ))}
        </CourseFold>
      )}
      {doc.upload_id &&
        doc.pages.some((p) => doc.format === "pdf" || p.region) && (
          <Field label="对照原图">
            <select
              className={selectClass}
              value={physical}
              onChange={(e) => showPage(Number(e.target.value))}
            >
              <option value={0}>仅阅读正文</option>
              {doc.pages
                .filter((p) => doc.format === "pdf" || p.region)
                .map((p) => (
                  <option key={p.number} value={p.number}>
                    {p.caption || p.parent_part || `第 ${p.number} 页`}
                    {p.printed_label ? ` · 印刷页 ${p.printed_label}` : ""}
                  </option>
                ))}
            </select>
          </Field>
        )}
      {!!physical && (
        <PdfPage
          url={`/leornian/v1/material-reader/${doc.document_id}/${doc.revision}/pages/${physical}.png`}
          label={`教材原图 · 位置 ${physical}`}
        />
      )}
      {reading && !error && <ReadPlaceholder label="正在读取教材正文…" overlay={!!page} />}
      {page && !page.blocks.length && <p className="course-hint">此处没有可阅读的段落。</p>}
      {page?.blocks.map((b) => {
        const mark = target?.block_id === b.id ? target : null,
          a = mark ? mark.span.start - b.ref.span.start : 0,
          z = mark ? mark.span.end - b.ref.span.start : 0,
          chars = Array.from(b.text);
        return (
          <article className="tool-row reader-passage" key={b.id}>
            <small>
              {b.section_path.join(" / ")}
              {b.source_page ? ` · 第 ${b.source_page} 页` : ""}
            </small>
            <pre
              className={`reader-original${language ? " reader-code" : ""}`}
              tabIndex={0}
              onMouseUp={(e) => {
                if (reading) return;
                const g = ++generation.current;
                select(null);
                void exactSelected(e.currentTarget, b).then((r) => {
                  if (g === generation.current) select(r);
                });
              }}
              onKeyUp={(e) => {
                if (e.key.startsWith("Arrow")) {
                  const g = ++generation.current;
                  void exactSelected(e.currentTarget, b).then((r) => {
                    if (g === generation.current) select(r);
                  });
                }
              }}
            >
              {mark ? (
                <>
                  {chars.slice(0, a).join("")}
                  <mark>{chars.slice(a, z).join("")}</mark>
                  {chars.slice(z).join("")}
                </>
              ) : language ? (
                <Suspense fallback={b.text}>
                  <SourceCode source={b.text} language={language} />
                </Suspense>
              ) : (
                b.text
              )}
            </pre>
          </article>
        );
      })}
      {chosen && (
        <div className="reader-selection">
          <Button
            size="sm"
            variant="secondary"
            icon={<Highlighter size={14} aria-hidden />}
            disabled={busy}
            onClick={() =>
              void act(async () => {
                const m = await nativeRequest("/v1/material-reader/marks", {
                  method: "PUT",
                  body: JSON.stringify({
                    id: crypto.randomUUID(),
                    locator: chosen,
                  }),
                });
                setMarks((v) => [...v, m]);
                point(chosen);
                say("划线已保存。");
              })
            }
          >
            保存划线
          </Button>
          {ask && (
            <>
              <Field label="就选中原文提问">
              <input
                className={inputClass}
                value={question}
                maxLength={4000}
                onChange={(e) => setQuestion(e.target.value)}
              />
              </Field>
              <Button
                size="sm"
                icon={<MessageSquare size={14} aria-hidden />}
                disabled={busy || !question.trim()}
                onClick={() =>
                  void act(async () => {
                    await ask(question.trim(), chosen);
                  })
                }
              >
                发送选区问题
              </Button>
            </>
          )}
        </div>
      )}
      <div className="tool-actions">
        {after >= 0 && (
          <Button size="sm" variant="ghost" onClick={() => to(-1)}>
            回到开头
          </Button>
        )}
        {page?.next_after != null && (
          <Button
            size="sm"
            variant="secondary"
            disabled={reading}
            onClick={() => to(page.next_after!)}
          >
            继续阅读
          </Button>
        )}
      </div>
      {error && (
        <InlineAlert
          tone="danger"
          action={
            <Button size="sm" onClick={() => refresh((n) => n + 1)}>
              重新读取
            </Button>
          }
        >
          {error}
        </InlineAlert>
      )}
      {status && <InlineAlert tone="success">{status}</InlineAlert>}
    </>
  );
}
