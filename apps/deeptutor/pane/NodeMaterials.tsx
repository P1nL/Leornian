import { useEffect, useState } from "react";
import { BookMarked, Link2, List } from "lucide-react";
import type { components } from "@leornian/api-contracts";
import { nativeRequest, nativeStore } from "../../librechat/native-client.mjs";
import NativeMaterialIntake from "../../librechat/NativeMaterialIntake";
import NativeMaterialSources from "../../librechat/NativeMaterialSources";
import { Button, EmptyState, Field, InlineAlert, selectClass } from "./dt-ui";
import { CourseFold, FilterPills } from "./CourseUI";
import MaterialReader from "./MaterialReader";
import LibraryFile from "./LibraryFile";
type S = components["schemas"];
type Plan = S["LearningPlan"];
const purposes = {
  teaching: "对话教学",
  lesson: "节点课时",
  item_author: "出题",
  item_review: "独立审题",
} as const;
const identity = (r: S["MaterialRef"]) =>
  JSON.stringify([
    r.document_id,
    r.document_revision,
    r.block_id,
    r.span.start,
    r.span.end,
    r.content_digest,
  ]);
const usable = (d: S["DocumentVersion"], purpose: keyof typeof purposes) =>
  d.permission.status === "allowed" &&
  d.permission.purposes.includes(purpose) &&
  [d.permission.use_until, d.permission.retain_until].every((t) => !t || Date.parse(t) > Date.now());

export default function NodeMaterials({
  goalId,
  plan,
  node,
  epoch,
  actor, ask,
}: {
  goalId: string;
  plan?: Plan;
  node?: string | null;
  epoch: number;
  actor: string;
  ask?: (text:string, ref:S["MaterialRef"])=>Promise<void>;
}) {
  const [section, setSection] = useState<"library" | "binding" | "reader">(node ? "binding" : "library");
  return (
    <>
      <FilterPills segmented label="教材视图" value={section} onChange={setSection}
        items={[["library", "教材来源"], ["binding", "节点绑定"], ["reader", "阅读与划线"]]} />
      <div hidden={section !== "library"} className="course-material-library">
        <NativeMaterialIntake goalId={goalId} pickSource={choose=><LibraryFile choose={choose}/>} />
        <NativeMaterialSources goalId={goalId} />
      </div>
      {section === "reader" && <MaterialReader actor={actor} goal={goalId} epoch={epoch} ask={ask} onSources={() => setSection("library")} />}
      <div hidden={section !== "binding"}>
      {plan?.active && node ? (
        <Binding
          key={`${goalId}:${plan.id}:${plan.active.revision}:${node}`}
          goalId={goalId}
          plan={plan}
          node={node}
          epoch={epoch}
        />
      ) : (
        <EmptyState compact icon={<BookMarked size={18} />} title="尚未进入学习节点"
          description="从已确认的路线打开一个节点，就能按用途绑定教材段落。" />
      )}
      </div>
    </>
  );
}
function Binding({
  goalId,
  plan,
  node,
  epoch,
}: {
  goalId: string;
  plan: Plan;
  node: string;
  epoch: number;
}) {
  const rev = plan.active!.revision;
  const [docs, setDocs] = useState<S["DocumentVersion"][]>([]),
    [docId, setDocId] = useState("");
  const [purpose, setPurpose] = useState<keyof typeof purposes>("teaching");
  const [page, setPage] = useState<S["DocumentBlockPage"] | null>(null),
    [after, setAfter] = useState(-1);
  const [chosen, setChosen] = useState<S["MaterialRef"][]>([]),
    [bound, setBound] = useState<S["MaterialBinding"] | null>(null);
  const [loaded, setLoaded] = useState(""),
    [error, setError] = useState(""),
    [readError, setReadError] = useState(""),
    [feedback, setFeedback] = useState(""),
    [busy, setBusy] = useState(false),
    [reload, refresh] = useState(0);
  const selected = docs.find((d) => d.document_id === docId);
  const selectionKey = JSON.stringify([purpose, docId, selected?.revision, rev, node]);
  const endpoint = "/v1/material-bindings",
    target = new URLSearchParams({
      goal_id: goalId,
      plan_id: plan.id,
      plan_revision: String(rev),
      node_key: node,
      purpose,
    });
  const pending = nativeStore
    .getSnapshot()
    .pending.find(
      (p) =>
        p.path === endpoint &&
        "node_key" in p.body &&
        p.body.node_key === node &&
        "plan_id" in p.body &&
        p.body.plan_id === plan.id,
    );
  useEffect(() => {
    const c = new AbortController();
    const items: S["DocumentVersion"][] = [];
    void (async () => {
      let cursor = "";
      do {
        const list: S["DocumentVersion"][] = await nativeRequest(
          `/v1/goals/${goalId}/materials?limit=100${cursor ? `&after=${cursor}` : ""}`,
          { signal: c.signal },
        );
        items.push(...list);
        cursor = list.length === 100 ? list[list.length - 1].document_id : "";
      } while (cursor);
      if (!c.signal.aborted) setDocs(items);
    })().catch((e) => {
      if (!c.signal.aborted) {
        setDocs([]);
        setError(e.message);
      }
    });
    return () => c.abort();
  }, [goalId, epoch, reload]);
  useEffect(() => {
    const c = new AbortController();
    setLoaded("");
    setBound(null);
    setPage(null);
    setReadError("");
    void (async () => {
      const list: S["MaterialBinding"][] = await nativeRequest(`${endpoint}?${target}`, {
        signal: c.signal,
      });
      const blocks =
        selected && usable(selected, purpose)
          ? await nativeRequest(
              `/v1/documents/${selected.document_id}/versions/${selected.revision}/blocks?purpose=${purpose}&after=${after}&limit=12`,
              { signal: c.signal },
            )
          : null;
      if (!c.signal.aborted) {
        setBound(list[0] ?? null);
        setPage(blocks);
        setLoaded(selectionKey);
      }
    })().catch((e) => {
      if (!c.signal.aborted) setReadError(e.message);
    });
    return () => c.abort();
  }, [
    goalId,
    plan.id,
    rev,
    node,
    purpose,
    docId,
    selected?.revision,
    selected?.permission.revision,
    after,
    epoch,
    reload,
  ]);
  useEffect(() => {
    setChosen([]);
    setAfter(-1);
  }, [selectionKey, selected?.permission.revision]);
  useEffect(() => {
    const ends = [selected?.permission.use_until, selected?.permission.retain_until]
      .filter((t): t is string => Boolean(t))
      .map(Date.parse);
    if (!ends.length) return;
    const deadline = Math.min(...ends);
    let timer: ReturnType<typeof setTimeout>;
    const check = () => {
      const left = deadline - Date.now();
      if (left <= 0) {
        setPage(null);
        setChosen([]);
        setLoaded("");
      } else timer = setTimeout(check, Math.min(left, 2147483647));
    };
    check();
    return () => clearTimeout(timer);
  }, [selectionKey, selected?.permission.use_until, selected?.permission.retain_until]);
  const change = () => {
    setAfter(-1);
    setChosen([]);
    setFeedback("");
    setError("");
    setLoaded("");
  };
  const add = async () => {
    if (
      !selected ||
      !usable(selected, purpose) ||
      !chosen.length ||
      loaded !== selectionKey ||
      busy ||
      pending
    )
      return;
    setBusy(true);
    setError("");
    setFeedback("");
    const key = crypto.randomUUID(),
      refs = new Map((bound?.refs ?? []).map((r) => [identity(r), r]));
    for (const r of chosen) refs.set(identity(r), r);
    try {
      const result = await nativeStore.write(
        endpoint,
        {
          goal_id: goalId,
          plan_id: plan.id,
          plan_revision: rev,
          node_key: node,
          purpose,
          refs: [...refs.values()],
          expected_binding_revision: bound?.revision ?? 0,
        },
        { key, lookup: `${endpoint}/commands/${key}` },
      );
      setBound(result);
      setChosen([]);
      setFeedback(`已绑定到本节点 · 修订 ${result.revision}`);
      refresh((n) => n + 1);
    } catch (e) {
      setError((e as Error).message);
      refresh((n) => n + 1);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-label="绑定教材到节点" className="dt-binding">
      <header><h3>{plan.active!.document.nodes.find((n) => n.key === node)?.title ?? node}</h3>
        <p className="course-hint">选择用途和已授权的教材，再勾选这个节点需要的段落。</p></header>
      <Field label="使用环节">
        <select className={selectClass}
          value={purpose}
          onChange={(e) => {
            change();
            setPurpose(e.target.value as keyof typeof purposes);
          }}
        >
          {Object.entries(purposes).map(([k, n]) => (
            <option key={k} value={k}>
              {n}
            </option>
          ))}
        </select>
      </Field>
      <Field label="已授权教材">
        <select className={selectClass}
          value={docId}
          onChange={(e) => {
            change();
            setDocId(e.target.value);
          }}
        >
          <option value="">选择教材版本</option>
          {docs
            .filter((d) => usable(d, purpose))
            .map((d) => (
              <option key={d.document_id} value={d.document_id}>
                {d.title} · v{d.revision}
              </option>
            ))}
        </select>
      </Field>
      {loaded === selectionKey && (
        <p className="course-hint">此用途已绑定 {bound?.refs.length ?? 0} 个段落。新增段落保留原有绑定。</p>
      )}
      {bound?.refs.length ? (
        <CourseFold title="已绑定段落" icon={List}>
          <ul className="course-list">
            {bound.refs.map((r) => (
              <li key={identity(r)}>
                {docs.find((d) => d.document_id === r.document_id)?.title ?? "教材"} · v
                {r.document_revision} · 原文位置 {r.span.start}–{r.span.end}
              </li>
            ))}
          </ul>
        </CourseFold>
      ) : null}
      {selected &&
        usable(selected, purpose) &&
        page?.blocks.map((b) => (
          <label key={b.id} className="dt-block">
            <input
              type="checkbox"
              disabled={busy || bound?.refs.some((r) => identity(r) === identity(b.ref))}
              checked={
                chosen.some((r) => identity(r) === identity(b.ref)) ||
                !!bound?.refs.some((r) => identity(r) === identity(b.ref))
              }
              onChange={(e) =>
                setChosen((prev) =>
                  e.target.checked
                    ? [...prev, b.ref]
                    : prev.filter((r) => identity(r) !== identity(b.ref)),
                )
              }
            />
            {b.section_path.join(" / ")} {b.text.slice(0, 150)}
          </label>
        ))}
      {after !== -1 && <Button size="sm" variant="ghost" onClick={() => setAfter(-1)}>回到首段</Button>}
      {page?.next_after != null && <Button size="sm" variant="ghost" onClick={() => setAfter(page.next_after!)}>下一页段落</Button>}
      <Button size="sm" loading={busy} icon={<Link2 size={14} />}
        disabled={busy || !chosen.length || loaded !== selectionKey || !!pending}
        onClick={() => void add()}
      >
        绑定所选段落（{chosen.length}）
      </Button>
      {pending && (
        <Button size="sm" variant="secondary"
          disabled={busy}
          onClick={() =>
            void nativeStore
              .reconcile(pending.key)
              .then(() => refresh((n) => n + 1))
              .catch((e) => setError(e.message))
          }
        >
          核对原绑定
        </Button>
      )}
      {feedback && <InlineAlert tone="success">{feedback}</InlineAlert>}
      {(error || readError) && (
        <InlineAlert tone="danger" action={<Button size="sm" variant="ghost"
            onClick={() => {
              setError("");
              refresh((n) => n + 1);
            }}
          >
            重新读取
          </Button>}>{error || readError}</InlineAlert>
      )}
    </section>
  );
}
