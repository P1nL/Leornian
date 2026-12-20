import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, Bookmark, CalendarDays, CalendarPlus, Eye, FilePenLine, FileUp, History, MessageSquare, Quote } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { nativeRequest, nativeStore } from "../../librechat/native-client.mjs";
import { Button, EmptyState, Field, InlineAlert, inputClass, selectClass, SettingRow, SettingSection, StatusChip } from "./dt-ui";
import { CourseFold, DownloadLink, FilterPills, ReadPlaceholder, ToolHeading } from "./CourseUI";
import { SlidingPane } from "../web/leornian/SlidingPane";
import Markdown from "./Markdown";
import { isImeComposing } from "../../../.local/upstream/DeepTutor-product/web/lib/composer-keyboard";

type S = components["schemas"];
const kinds: Record<string, string> = {
  single_choice: "单选",
  multi_choice: "多选",
  true_false: "判断",
  fill_blank: "填空",
  short_answer: "简答",
};
const dimensions = {
  order: "讲解顺序",
  detail: "回答详略",
  questions: "提问频率",
  practice: "练习安排",
};
const styleHints: Record<keyof typeof dimensions, string> = {
  order: "新概念先看例子，还是先听原理。",
  detail: "先读简短回答，或让导师逐步展开。",
  questions: "选择导师在讲解中何时提问。",
  practice: "选择由谁发起下一道练习。",
};
const json = (method: string, body: unknown) => ({
  method,
  body: JSON.stringify(body),
});
const verdict = (v: boolean | null) =>
  v === null ? "待自行核对" : v ? "正确" : "错误";
function useRead<T>(actor: string, path: string) {
  return useQuery<T, Error>(
    ["study-tools", actor, path],
    ({ signal }) => nativeRequest(path, { signal }),
    { staleTime: 15000 },
  );
}
async function filePayload(f: File) {
  if (!f.size || f.size > 5 * 1024 * 1024)
    throw Error("请选择不超过 5 MB 的非空文件。");
  const bytes = new Uint8Array(await f.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 8192)
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return { filename: f.name, content_base64: btoa(binary) };
}
function Practice({ actor }: { actor: string }) {
  const [filter, select] = useState("all"),
    [page, setPage] = useState(0),
    [tag, setTag] = useState(""),
    [source, setSource] = useState("");
  const [file, setFile] = useState<S["ImportFile"] | null>(null),
    [preview, setPreview] = useState<S["ImportPreview"] | null>(null);
  const [busy, setBusy] = useState(false),
    [message, setMessage] = useState(""),
    [error, setError] = useState("");
  const rows = useRead<S["PersonalRecord"][]>(
    actor,
    `/v1/personal-practice?wrong=${filter === "wrong"}&favorites=${filter === "favorites"}&offset=${page * 25}&limit=25&tag=${encodeURIComponent(tag)}&source=${encodeURIComponent(source)}`,
  );
  const work = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="study-tools-section">
      <ToolHeading title="个人练习" description="按标签或来源查找练习，也可以单独回看错题和收藏。"
        action={<DownloadLink href="/leornian/v1/personal-practice/anki.tsv">导出 Anki 卡片</DownloadLink>} />
      <CourseFold title="从文件导入练习" icon={FileUp}>
        <Field label="题目文件" hint="支持 CSV、TSV、XLSX 和 JSON，每个文件最多 500 题。必填「题目」「答案」；多选题的题型写「多选」或 multi_choice，答案如 A,C。">
        <input
          className="course-file"
          type="file"
          accept=".csv,.tsv,.xlsx,.json"
          disabled={busy}
          onChange={(e) => {
            const f = e.target.files?.[0];
            setFile(null);
            setPreview(null);
            if (f)
              void work(async () => {
                const data = await filePayload(f);
                const result = await nativeRequest(
                  "/v1/personal-practice/preview",
                  json("POST", data),
                );
                setFile(data);
                setPreview(result);
              });
          }}
        />
        </Field>
        {preview && (
          <>
            <p className="course-hint">
              已识别 {preview.questions.length} 题，{preview.errors.length}{" "}
              行需要修改。
            </p>
            <ul className="study-scroll">
              {preview.questions.map((q, i) => (
                <li key={i}>
                  {kinds[q.question_type]} · {q.question} · 答案{" "}
                  {q.correct_answer}
                </li>
              ))}
              {preview.errors.map((x) => (
                <li className="course-invalid" key={`error-${x.row}`}>
                  第 {x.row} 行：{x.message}
                </li>
              ))}
            </ul>
            <Button
              size="sm"
              disabled={busy || !file || !!preview.errors.length}
              onClick={() =>
                void work(async () => {
                  await nativeRequest(
                    "/v1/personal-practice/import",
                    json("POST", file),
                  );
                  setPreview(null);
                  setFile(null);
                  setMessage("已导入个人练习。");
                  await rows.refetch();
                })
              }
            >
              确认导入
            </Button>
          </>
        )}
      </CourseFold>
      <div className="practice-toolbar">
      <FilterPills segmented label="筛选练习" value={filter} items={[["all", "全部"], ["wrong", "错题本"], ["favorites", "收藏"]]}
        onChange={v => { select(v); setPage(0); }} />
      <div className="practice-filters">
      <Field label="标签">
        <input
          className={inputClass}
          value={tag}
          onChange={(e) => {
            setPage(0);
            setTag(e.target.value);
          }}
          placeholder="全部标签"
        />
      </Field>
      <Field label="来源文件">
        <input
          className={inputClass}
          value={source}
          onChange={(e) => {
            setPage(0);
            setSource(e.target.value);
          }}
          placeholder="全部来源"
        />
      </Field>
      </div></div>
      {rows.isLoading && <ReadPlaceholder label="正在读取练习" />}
      {!rows.isLoading && !rows.error && !rows.data?.length && (
        <EmptyState
          compact
          className="course-empty"
          icon={filter === "favorites" ? <Bookmark size={19} /> : <BookOpen size={19} />}
          title={tag || source ? "没有符合条件的练习" : filter === "wrong" ? "还没有错题" : filter === "favorites" ? "还没有收藏的练习" : "暂无个人练习"}
          description={tag || source ? "换一个标签或来源文件，再试一次。" : filter === "wrong" ? "答错的题会留在这里，改对后也可以回顾。" : filter === "favorites" ? "在练习旁点「收藏」，就能在这里找到它。" : "展开「从文件导入练习」，选好文件后可以先预览题目。"}
        />
      )}
      {!!rows.data?.length && <div className="dt-load-result study-tools-section">{rows.data.map((r) => (
        <Exercise
          key={r.item.question_id}
          record={r}
          busy={busy}
          work={work}
          refresh={() => rows.refetch()}
        />
      ))}</div>}
      {(page > 0 || rows.data?.length === 25) && <div className="tool-actions">
        {page > 0 && (
          <Button size="sm" variant="ghost" onClick={() => setPage(page - 1)}>
            上一页
          </Button>
        )}
        {rows.data?.length === 25 && (
          <Button size="sm" variant="ghost" onClick={() => setPage(page + 1)}>
            下一页
          </Button>
        )}
      </div>}
      {(error || rows.error) && (
        <InlineAlert tone="danger">{error || rows.error?.message}</InlineAlert>
      )}
      {message && <InlineAlert tone="success">{message}</InlineAlert>}
    </section>
  );
}
function Exercise({
  record: r,
  busy,
  work,
  refresh,
}: {
  record: S["PersonalRecord"];
  busy: boolean;
  work: (f: () => Promise<void>) => Promise<void>;
  refresh: () => Promise<unknown>;
}) {
  const [answer, setAnswer] = useState(""),
    [receipt, setReceipt] = useState<S["PracticeReceipt"] | null>(null);
  const q = r.item,
    root = `/v1/personal-practice/${encodeURIComponent(q.question_id)}`;
  const pending = nativeStore
    .getSnapshot()
    .pending.find((p) => p.path === root + "/answers");
  return (
    <article className="tool-row practice-question">
      <div className="tool-item-head">
        <div className="tool-actions"><StatusChip>{kinds[q.question_type]}</StatusChip>
          {!!q.tags.length && <small>{q.tags.join("、")}</small>}</div>
        <Button
          variant="ghost"
          size="sm"
          icon={<Bookmark size={14} fill={r.favorite ? "currentColor" : "none"} aria-hidden />}
          aria-pressed={r.favorite}
          disabled={busy}
          onClick={() =>
            void work(async () => {
              await nativeRequest(root + `/favorite?value=${!r.favorite}`, {
                method: "PUT",
              });
              await refresh();
            })
          }
        >
          {r.favorite ? "取消收藏" : "收藏"}
        </Button>
      </div>
      {!!r.sources.length && <small>{r.sources.join("、")}</small>}
      <h3>{q.question}</h3>
      {!!Object.keys(q.options).length && <ul className="practice-options">{Object.entries(q.options).map(([k, v]) => (
        <li key={k}><b>{k}</b><span>{v}</span></li>
      ))}</ul>}
      <form
        className="tool-actions course-answer"
        onSubmit={(e) => {
          e.preventDefault();
          if (!answer.trim() || busy || pending) return;
          void work(async () => {
            const key = crypto.randomUUID();
            setReceipt(
              await nativeStore.write(
                root + "/answers",
                { answer, command_id: key },
                { key, lookup: `/v1/personal-practice/receipts/${key}` },
              ),
            );
            await refresh();
          });
        }}
      >
        <input
          className={inputClass}
          aria-label="我的答案"
          placeholder="我的答案"
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && isImeComposing(e)) e.preventDefault();
          }}
        />
        <Button
          size="sm"
          type="submit"
          disabled={busy || !answer.trim() || !!pending}
        >
          核对答案
        </Button>
      </form>
      {pending && (
        <Button
          size="sm"
          onClick={() =>
            void work(async () => {
              setReceipt(await nativeStore.reconcile(pending.key));
              await refresh();
            })
          }
        >
          核对原提交
        </Button>
      )}
      {receipt && (
        <InlineAlert tone={receipt.correct === null ? "info" : receipt.correct ? "success" : "warning"}>
          {verdict(receipt.correct)} · 参考答案：{q.correct_answer}{" "}
          {q.explanation}
        </InlineAlert>
      )}
      {!!r.attempts && (
        <small>
          已练 {r.attempts} 次 · 首次{verdict(r.first_correct)} · 最近
          {verdict(r.latest_correct)} · 曾错 {r.wrong} 次
        </small>
      )}
    </article>
  );
}
function Styles({ actor }: { actor: string }) {
  const [scope, setScope] = useState("");
  const courses = useRead<S["CourseProgress"][]>(actor, "/v1/course-progress");
  const subjects = {
    engineering: "工程", concept: "概念学习", mathematics: "数学", language: "语言",
    science: "科学", humanities: "人文", creation: "创作",
  };
  const opts = useRead<Record<string, string[]>>(
      actor,
      "/v1/teaching-style/options",
    ),
    history = useRead<S["StyleEdit"][]>(
      actor,
      `/v1/teaching-style?history=true${scope ? `&${scope}` : ""}`,
    );
  const query = scope ? `?${scope}` : "";
  const current = useRead<S["StyleEdit"][]>(actor, `/v1/teaching-style${query}`);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [status, setStatus] = useState("");
  return (
    <section className="study-tools-section tool-settings">
      <SettingSection title="讲解方式" description="这些选择用于以后的教学。你在当次对话提出的要求优先。">
      <SettingRow title="适用范围" description="课程偏好优先，其次是对应学科和全局偏好。" control={
        <select className={`${selectClass} max-w-56`} aria-label="适用范围" disabled={busy}
          value={scope} onChange={event => {
            setScope(event.currentTarget.value);
            setStatus("");
            setError("");
          }}>
          <option value="">全局</option>
          <optgroup label="学科">
            {Object.entries(subjects).map(([key, name]) =>
              <option key={key} value={`subject=${key}`}>{name}</option>)}
          </optgroup>
          <optgroup label="已确认课程">
            {courses.data?.filter(course => course.confirmed).map(course =>
              <option key={course.plan_id} value={`plan_id=${course.plan_id}`}>{course.title}</option>)}
          </optgroup>
        </select>
      } />
      {Object.entries(dimensions).map(([k, n]) => {
        const row = current.data?.find((x) => x.dimension === k);
        return (
          <SettingRow key={k} title={n} description={styleHints[k as keyof typeof dimensions]} control={
            <select
              className={selectClass}
              aria-label={n}
              value={row?.choice || ""}
              disabled={!current.data || !opts.data || busy}
              onChange={async (e) => {
                setBusy(true);
                setError("");
                setStatus("");
                try {
                  await nativeRequest(
                    `/v1/teaching-style/${k}${query}`,
                    json("PUT", {
                      expected_revision: row?.revision ?? 0,
                      choice: e.target.value,
                    }),
                  );
                  await Promise.all([current.refetch(), history.refetch()]);
                  setStatus("已保存。");
                } catch (err) {
                  setError((err as Error).message);
                  await current.refetch();
                } finally {
                  setBusy(false);
                }
              }}
            >
              <option value="">{scope ? "沿用上层偏好" : "未指定"}</option>
              {opts.data?.[k]?.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>} />
        );
      })}
      </SettingSection>
      {status && <InlineAlert tone="success">{status}</InlineAlert>}
      <SettingSection title="记录与依据" description="可以查看自己改过的设置、调试帮法的来源，以及针对单次讲解的反馈。">
      <CourseFold title="我的更正记录" icon={History}>
        {history.isLoading && <ReadPlaceholder label="正在查看更正记录" />}
        {history.data?.length === 0 && <p className="course-hint">尚未更改过讲解方式。</p>}
        {history.data && <div className="dt-load-result">{history.data.map((x) => (
          <div className="tool-record" key={x.dimension + x.revision}>
            <span>{dimensions[x.dimension]}：{x.choice || "已清除"}</span>
            <time dateTime={x.edited_at}>{new Date(x.edited_at).toLocaleString()}</time>
          </div>
        ))}</div>}
      </CourseFold>
      {!scope && <MemoryTrace actor={actor} />}
      </SettingSection>
      {(error || current.error || opts.error || history.error) && (
        <InlineAlert tone="danger">
          {error ||
            current.error?.message ||
            opts.error?.message ||
            history.error?.message}
        </InlineAlert>
      )}
    </section>
  );
}
function MemoryTrace({ actor }: { actor: string }) {
  const trace = useRead<S["DebugTrace"][]>(
    actor,
    "/v1/teaching-style/debug-trace",
  );
  const active = useRead<S["DebugDefault"][]>(
    actor,
    "/v1/teaching-style/debug-defaults",
  );
  const feedback = useRead<S["FeedbackRow"][]>(actor, "/v1/teaching-feedback");
  const modes: Record<string, string> = {
    hint: "提示",
    example: "示例",
    wait: "先自己尝试",
    clear: "清除",
  };
  return (
    <>
      <CourseFold title="调试帮法的依据" icon={Quote}>
        {active.data?.map((x) => (
          <div className="tool-record" key={x.condition}>
            <strong>
              {x.condition || "一般调试"}：{modes[x.mode]}
            </strong>
            <StatusChip>{x.basis === "stated" ? "本人明确指定" : "根据不同问题中的选择推断"}</StatusChip>
          </div>
        ))}
        {active.error && (
          <InlineAlert tone="danger">{active.error.message}</InlineAlert>
        )}
        {trace.error ? (
          <InlineAlert tone="danger">{trace.error.message}</InlineAlert>
        ) : trace.data?.length ? (
          <div className="dt-load-result">{trace.data.map((x) => (
            <div className="tool-row" key={x.turn_id}>
              <small>{x.condition || "调试时"} · {modes[x.mode]}</small>
              <blockquote>{x.quote}</blockquote>
              <a
                className="course-link"
                target="_top"
                href={`/programming/study#/c/${x.conversation_id}?turn=${x.turn_id}`}
              >
                查看原话
              </a>
            </div>
          ))}</div>
        ) : (
          trace.isLoading ? <ReadPlaceholder label="正在读取调试记录" /> : <p className="course-hint">没有已确认来源的调试记录。</p>
        )}
      </CourseFold>
      <CourseFold title="只针对当次的教学反馈" icon={MessageSquare}>
        {feedback.isLoading && <ReadPlaceholder label="正在读取教学反馈" />}
        {feedback.data?.length === 0 && <p className="course-hint">暂无历史讲解反馈。</p>}
        {feedback.data && <div className="dt-load-result">{feedback.data.map((f) => (
          <div className="tool-record" key={f.turn_id}>
            <span>{f.question}</span><StatusChip>{
              { helped: "有帮助", not_helped: "没有帮助", unsure: "暂不确定" }[
                f.value
              ]
            }</StatusChip>
          </div>
        ))}</div>}
        {feedback.error && (
          <InlineAlert tone="danger">{feedback.error.message}</InlineAlert>
        )}
      </CourseFold>
    </>
  );
}
function Notes({ actor }: { actor: string }) {
  const rows = useRead<S["StudyNote"][]>(actor, "/v1/study-notes"),
    [draft, setDraft] = useState({ id: "", title: "", body: "", revision: 0 });
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [status, setStatus] = useState("");
  const editor = useRef<HTMLTextAreaElement>(null),
    [selected, setSelected] = useState<{
      start: number;
      before: string;
    } | null>(null);
  const [replacement, changeReplacement] = useState("");
  const [instruction, setInstruction] = useState("");
  const [sourceTurn, chooseSource] = useState("");
  const sources = useQuery<S["PublishedNoteSource"][], Error>(
    ["published-note-sources", actor],
    ({ signal }) => nativeRequest("/v1/study-note-sources", { signal }),
    { enabled: !!selected },
  );
  const proposals = useQuery<S["ProposalView"][], Error>(
    ["note-proposals", actor, draft.id, draft.revision],
    ({ signal }) =>
      nativeRequest(`/v1/study-notes/${draft.id}/proposals`, { signal }),
    { enabled: draft.revision > 0 },
  );
  const suggestionPath = `/v1/study-notes/${draft.id}/suggestions`;
  const suggestions = useQuery<S["NoteSuggestion"][], Error>(
    ["note-suggestions", actor, draft.id],
    ({ signal }) => nativeRequest(suggestionPath, { signal }),
    {
      enabled: draft.revision > 0,
      refetchInterval: data => data?.some(s => isAwaitingSuggestion(s.state)) ? 1500 : false,
    },
  );
  const { pending } = useSyncExternalStore(nativeStore.subscribe, nativeStore.getSnapshot);
  const uncertain = pending.find(p => p.path === suggestionPath && p.status === "unknown");
  const activeSelection = suggestions.data?.some(s =>
    selected && s.base_revision === draft.revision && s.start_offset === selected.start
    && (isAwaitingSuggestion(s.state) || s.state === "unknown"),
  );
  const finished = suggestions.data?.filter(s => s.state === "ready").map(s => s.id).join(",");
  const refreshProposals = proposals.refetch;
  useEffect(() => {
    if (finished) void refreshProposals();
  }, [finished, refreshProposals]);
  const current = rows.data?.find((n) => n.id === draft.id);
  const clean =
    !!current &&
    current.revision === draft.revision &&
    current.body === draft.body &&
    current.title === draft.title;
  async function edit(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
      setSelected(null);
      changeReplacement("");
      await proposals.refetch();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="study-tools-section">
      <ToolHeading title="课程笔记" description="记录代码和思路，保存后可以审阅段落修改或导出笔记。" action={
        <select
          className={selectClass}
          aria-label="选择笔记"
          value={draft.id}
          onChange={(e) => {
            const n = rows.data?.find((n) => n.id === e.target.value);
            setDraft(n || { id: "", title: "", body: "", revision: 0 });
            setSelected(null);
            setInstruction("");
            setStatus("");
          }}
        >
          <option value="">新笔记</option>
          {rows.data?.map((n) => (
            <option key={n.id} value={n.id}>
              {n.title}
            </option>
          ))}
        </select>} />
      <CourseFold title="从文件新建笔记" icon={FileUp}>
        <Field label="从 Markdown 或聊天导出文本新建笔记" hint="支持 .md 和 .txt。选好文件后可在正文中预览，点「保存笔记」才会保存。">
        <input
          className="course-file"
          type="file"
          accept=".md,.txt"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            try {
              if (f.size > 400000) throw Error("文本超过笔记上限。");
              const b = await f.text();
              if (b.length > 100000) throw Error("笔记最多 10 万字。");
              setDraft({
                id: "",
                revision: 0,
                title: f.name.slice(0, 160),
                body: b,
              });
              setSelected(null);
              setStatus("已预览，保存后成为个人笔记。");
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        />
        </Field>
      </CourseFold>
      <div className="note-writing">
      <Field label="标题">
        <input
          className={inputClass}
          maxLength={160}
          placeholder="笔记标题"
          value={draft.title}
          onChange={(e) => setDraft({ ...draft, title: e.target.value })}
        />
      </Field>
      <Field label="笔记正文">
        <textarea
          className={inputClass}
          ref={editor}
          rows={8}
          maxLength={100000}
          value={draft.body}
          onChange={(e) => {
            setSelected(null);
            setDraft({ ...draft, body: e.target.value });
          }}
          placeholder="记录一段代码、一个错因，或下次想尝试的做法。"
        />
      </Field>
      <div className="tool-actions">
        <Button
          size="sm"
          disabled={busy || !draft.title.trim()}
          onClick={async () => {
            setBusy(true);
            setError("");
            try {
              const id = draft.id || crypto.randomUUID();
              setDraft({ ...draft, id });
              const saved = await nativeRequest(
                `/v1/study-notes/${id}`,
                json("PUT", {
                  title: draft.title,
                  body: draft.body,
                  expected_revision: draft.revision,
                }),
              );
              setDraft(saved);
              setStatus("笔记已保存。");
              await rows.refetch();
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          保存笔记
        </Button>
        {draft.revision > 0 && <>
          <DownloadLink href={`/leornian/v1/study-notes/${draft.id}/report.docx`}>导出 Word</DownloadLink>
          <DownloadLink href={`/leornian/v1/study-notes/${draft.id}/report.md`}>导出 Markdown</DownloadLink>
        </>}
      </div></div>
      {clean && (
        <CourseFold title="按段审阅修改建议" icon={FilePenLine}>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => {
              const el = editor.current!;
              const before = el.value.slice(el.selectionStart, el.selectionEnd);
              if (!before) {
                setError("请先在正文里选中要调整的段落。");
                return;
              }
              setSelected({
                start: Array.from(el.value.slice(0, el.selectionStart)).length,
                before,
              });
              changeReplacement(before);
              setInstruction("");
              chooseSource("");
              setError("");
            }}
          >
            使用正文中的选区
          </Button>
          {selected && (
            <>
              <blockquote className="course-quote">原文：{selected.before}</blockquote>
              <Field label="给导师的修改要求（可选）" hint="点击起草后，只将这段原文与修改要求发送给已配置的课程导师模型。">
                <input className={inputClass} value={instruction} maxLength={800}
                  onChange={e => setInstruction(e.currentTarget.value)}
                  placeholder="例如：保留代码，把循环退出条件说清楚" />
              </Field>
              <Button size="sm" variant="secondary"
                disabled={busy || !!uncertain || !suggestions.data || activeSelection
                  || !selected.before.trim() || Array.from(selected.before).length > 6000}
                onClick={() => void edit(async () => {
                  const id = crypto.randomUUID();
                  await nativeStore.write(suggestionPath, {
                    id, base_revision: draft.revision, start_offset: selected.start,
                    before_text: selected.before, instruction: instruction.trim(), allow_external: true,
                  }, { key: id, lookup: `${suggestionPath}/${id}` });
                  await suggestions.refetch();
                })}>
                请导师起草
              </Button>
              {Array.from(selected.before).length > 6000 &&
                <p className="course-hint">导师一次可修改不超过 6000 字，请缩小选区。</p>}
              <Field label="建议来源">
                <select
                  className={selectClass}
                  value={sourceTurn}
                  onChange={(e) => {
                    const id = e.target.value;
                    chooseSource(id);
                    changeReplacement(
                      sources.data?.find((x) => x.turn_id === id)?.reply ??
                        selected.before,
                    );
                  }}
                >
                  <option value="">自己撰写</option>
                  {sources.data?.map((x) => (
                    <option key={x.turn_id} value={x.turn_id}>
                      {x.question.slice(0, 65)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={sourceTurn ? "从导师原话中保留要采用的段落" : "建议改为"}>
                <textarea
                  className={inputClass}
                  value={replacement}
                  onChange={(e) => changeReplacement(e.target.value)}
                />
              </Field>
              <Button
                size="sm"
                disabled={busy || selected.before === replacement}
                onClick={() =>
                  void edit(async () => {
                    await nativeRequest(
                      `/v1/study-notes/${draft.id}/proposals`,
                      json("POST", {
                        id: crypto.randomUUID(),
                        base_revision: draft.revision,
                        start_offset: selected.start,
                        before_text: selected.before,
                        after_text: replacement,
                        source_turn_id: sourceTurn || null,
                      }),
                    );
                  })
                }
              >
                提交建议
              </Button>
            </>
          )}
          {(uncertain || suggestions.error || suggestions.data?.some(s => s.state === "unknown")) &&
            <Button size="sm" variant="secondary" disabled={busy} onClick={() =>
              void edit(async () => {
                if (uncertain) await nativeStore.reconcile(uncertain.key);
                await suggestions.refetch();
              })}>核对原建议请求</Button>}
          {uncertain && <InlineAlert tone="warning">提交回执未收到。请核对原请求，系统不会自动再发。</InlineAlert>}
          {suggestions.error && <InlineAlert tone="danger">{suggestions.error.message}</InlineAlert>}
          {suggestions.data?.filter(s => s.state !== "ready").slice(0, 4).map(s =>
            <div key={s.id} className="tool-record">
              <StatusChip>{suggestionStatus(s, draft.revision)}</StatusChip>
            </div>,
          )}
          {proposals.data
            ?.filter((p) => p.state === "pending")
            .map((p) => (
              <div key={p.id} className="tool-row">
                <small>
                  {p.generated ? "导师起草" : p.source_turn_id ? "来自已发布的导师讲解" : "个人修改"}
                  {p.base_revision !== draft.revision && " · 原段已变更"}
                </small>
                <del className="course-before">{p.before_text}</del>
                <ins className="course-after">{p.after_text}</ins>
                <div className="tool-actions">{[true, false].map((v) => (
                  <Button
                    size="sm"
                    key={String(v)}
                    variant={v ? "secondary" : "ghost"}
                    disabled={busy || (v && p.base_revision !== draft.revision)}
                    onClick={() =>
                      void edit(async () => {
                        setDraft(
                          await nativeRequest(
                            `/v1/study-notes/${draft.id}/proposals/${p.id}?accept=${v}`,
                            { method: "PUT" },
                          ),
                        );
                        await rows.refetch();
                      })
                    }
                  >
                    {v ? "接受修改" : "拒绝修改"}
                  </Button>
                ))}</div>
              </div>
            ))}
        </CourseFold>
      )}
      {draft.body && (
        <CourseFold title="排版预览" icon={Eye}>
          <Markdown content={draft.body} />
        </CourseFold>
      )}
      {(error || rows.error) && (
        <InlineAlert tone="danger">{error || rows.error?.message}</InlineAlert>
      )}
      {status && <InlineAlert tone="success">{status}</InlineAlert>}
    </section>
  );
}

function isAwaitingSuggestion(state: S["NoteSuggestion"]["state"]) {
  return state === "queued" || state === "dispatching";
}

function suggestionStatus(s: S["NoteSuggestion"], revision: number) {
  if (s.state === "stale" || (s.base_revision !== revision && isAwaitingSuggestion(s.state)))
    return "原段已变更";
  if (s.state === "unknown") return "导师建议结果暂未知";
  if (s.state === "queued") return "导师建议等候处理";
  if (s.state === "dispatching") return "导师正在起草";
  if (s.error_code === "no_change_suggested") return "导师建议保留原文";
  if (s.state === "failed") return "未生成修改建议";
  return "导师建议可审阅";
}

function Journal({ actor }: { actor: string }) {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const q = useRead<{ day: string; kind: string; total: number }[]>(
      actor,
      `/v1/study-journal?zone=${encodeURIComponent(zone)}`,
    ),
    entries = useRead<S["StudySchedule"][]>(actor, "/v1/study-schedule");
  const [title, name] = useState(""),
    [start, time] = useState(""),
    [weeks, repeat] = useState(1),
    [error, show] = useState(""),
    [busy, lock] = useState(false);
  async function run(f: () => Promise<unknown>) {
    lock(true);
    show("");
    try {
      await f();
      await Promise.all([q.refetch(), entries.refetch()]);
    } catch (e) {
      show((e as Error).message);
    } finally {
      lock(false);
    }
  }
  const days = new Map<string, { kind: string; total: number }[]>();
  for (const r of q.data ?? []) {
    if (!days.has(r.day)) days.set(r.day, []);
    days.get(r.day)!.push(r);
  }
  return (
    <section className="study-tools-section">
      <ToolHeading title="学习日程" description="按天查看学习安排、练习与复习记录。"
        action={<DownloadLink href="/leornian/v1/study-calendar.ics">导出学习与复习日历</DownloadLink>} />
      <CourseFold title="安排学习时间" icon={CalendarPlus}>
        <Field label="学习内容">
          <input
            className={inputClass}
            maxLength={120}
            value={title}
            onChange={(e) => name(e.target.value)}
          />
        </Field>
        <div className="tool-field-pair">
        <Field label={`开始时间（${zone}）`}>
          <input
            className={inputClass}
            type="datetime-local"
            value={start}
            onChange={(e) => time(e.target.value)}
          />
        </Field>
        <Field label="每周一次，共几次">
          <input
            className={inputClass}
            type="number"
            min={1}
            max={52}
            value={weeks}
            onChange={(e) => repeat(Number(e.target.value))}
          />
        </Field></div>
        <Button
          size="sm"
          disabled={busy || !title.trim() || !start || weeks < 1 || weeks > 52}
          onClick={() =>
            void run(async () => {
              await nativeRequest(
                "/v1/study-schedule",
                json("POST", {
                  id: crypto.randomUUID(),
                  title,
                  starts_local: start,
                  zone,
                  occurrences: weeks,
                }),
              );
              name("");
            })
          }
        >
          加入日历
        </Button>
        {entries.data?.map((r) => (
          <div className="tool-record" key={r.id}>
            <span>{r.title} · {r.starts_local.replace("T", " ")} · {r.occurrences} 次</span>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() =>
                void run(() =>
                  nativeRequest(`/v1/study-schedule/${r.id}`, {
                    method: "DELETE",
                  }),
                )
              }
            >
              取消安排
            </Button>
          </div>
        ))}
        {entries.error && <InlineAlert tone="danger">{entries.error.message}</InlineAlert>}
      </CourseFold>
      {error && <InlineAlert tone="danger">{error}</InlineAlert>}
      {q.error ? (
        <InlineAlert tone="danger">{q.error.message}</InlineAlert>
      ) : q.isLoading ? <ReadPlaceholder label="正在读取学习记录" /> : days.size ? (
        <div className="course-agenda dt-load-result">{Array.from(days, ([day, items]) => (
          <section key={day} className="agenda-day">
            <h3><time dateTime={day}>{day}</time></h3>
            <ul>{items.map(r => <li key={r.kind}><span>{r.kind}</span><StatusChip>{r.total}</StatusChip></li>)}</ul>
          </section>
        ))}</div>
      ) : (
        <EmptyState
          compact
          className="course-empty"
          icon={<CalendarDays size={19} />}
          title="还没有学习记录"
          description="可以先安排一次学习，之后的练习和复习也会按日期出现在这里。"
        />
      )}
    </section>
  );
}
export default function StudyTools({ actor, memoryOnly = false }: { actor: string; memoryOnly?: boolean }) {
  const [tab, setTab] = useState("练习");
  const tabs = ["练习", "笔记", "教学偏好", "学习日历"];
  if (memoryOnly) return <main className="study-tools"><Styles actor={actor} /></main>;
  return (
    <main className="study-tools">
      <FilterPills label="学习手册分类" value={tab} onChange={setTab}
        items={tabs.map(name => [name, name] as const)} />
      <div className="dt-content-switch">
      <SlidingPane paneKey={tab} order={tabs.indexOf(tab)} waitLabel={`正在读取${tab}…`}>
      {tab === "练习" ? (
        <Practice actor={actor} />
      ) : tab === "笔记" ? (
        <Notes actor={actor} />
      ) : tab === "教学偏好" ? (
        <Styles actor={actor} />
      ) : (
        <Journal actor={actor} />
      )}
      </SlidingPane>
      </div>
    </main>
  );
}
