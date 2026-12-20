import { useEffect, useState, type ReactNode } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeft, ChevronRight, Folder, Layers } from 'lucide-react';
import type { components } from '@leornian/api-contracts';
import useDrawerViewport from '~/hooks/Nav/useDrawerViewport';
import useSidebarToggle from '~/hooks/Nav/useSidebarToggle';
import { useNative } from './NativeLearning';
import { nativeRequest } from './native-client.mjs';
import { Notice } from './LearningUI';
import { NativeProgramPrompt } from './NativeProgramPractice';
import { packStatuses, QuestionBankGeneration, QuestionBankRelayView } from './QuestionBankGeneration';
import { bankTarget, bankLocation, ongoing, useBankDirectory, useBankUpdates, useGenerationReport } from './question-bank-data';
import type { BankTarget } from './question-bank-data';
import './question-bank.css';

type Schema = components['schemas'];
type Pack = Schema['BankPack'];
type Node = Schema['BankNode'];
type Plan = Schema['LearningPlan'];
type Practice = Schema['PracticeSet']['questions'][number] | Schema['ResponsePracticeSet']['questions'][number]
  | Schema['PythonQuestion'] | Schema['ProgramCandidatePresentation']['task'];
type Mode = 'questions' | 'process';
const kinds: Record<Pack['kind'], string> = { choice: '单选题', response: '知识练习', python_io: 'Python 程序题',
  sql_query: 'SQL 查询题', python_project: 'Python 项目题', project_stdio: '程序题', web_project: '网页项目题', http_project: 'HTTP 项目题' };

function versionGroups(packs: Pack[]) {
  const roots = new Map<string, string>(), groups = new Map<string, Pack[]>();
  for (const pack of [...packs].sort((first, next) => first.revision - next.revision)) {
    roots.set(pack.id, pack.supply_task_id ?? (pack.predecessor_id && roots.get(pack.predecessor_id)) ?? pack.id);
  }
  for (const pack of packs) {
    const root = roots.get(pack.id)!;
    if (!groups.has(root)) groups.set(root, []);
    groups.get(root)!.push(pack);
  }
  return [...groups.values()].map((group) => group.sort((first, next) => next.revision - first.revision));
}

function usePracticeRead<T>(path: string) {
  const [value, setValue] = useState<T | null>(null), [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    void nativeRequest(path, { signal: controller.signal }).then((data: T) => {
      if (!controller.signal.aborted) setValue(data);
    }).catch((problem: Error) => {
      if (!controller.signal.aborted) { setValue(null); setError(problem.message); }
    });
    return () => controller.abort();
  }, [path, retry]);
  return { value, error, reload: () => setRetry((count) => count + 1) };
}

function ReadError({ error, reload }: { error: string; reload: () => void }) {
  return <Notice>{error} <button type="button" className="underline" onClick={reload}>重新读取</button></Notice>;
}

function PracticeBody({ question }: { question: Practice }) {
  if ('environment' in question) return <><NativeProgramPrompt task={question} />
    {'files' in question && question.files.map((file) => <details key={file.path}><summary>{file.path}</summary>
      <pre>{file.content}</pre></details>)}
    {'starter_query' in question && <pre>{question.starter_query}</pre>}</>;
  return <><p className="whitespace-pre-wrap">{question.prompt}</p>
    {'options' in question && <ul>{question.options.map((option) => <li key={'key' in option ? option.key : option.id}>
      {'key' in option ? `${option.key}. ` : ''}{option.text}</li>)}</ul>}
    {'items' in question && <ul>{question.items.map((item) => <li key={item.id}>{item.text}</li>)}</ul>}
    {'code' in question && <pre>{question.code}</pre>}
    {'starter_code' in question && <><pre>{question.starter_code}</pre>
      <p>公开样例：<code>{JSON.stringify(question.sample.input)}</code> → <code>{question.sample.expected}</code></p></>}
    {'response_type' in question && question.response_type === 'short' && <p className="demo-muted">这道简答题提供参考回答，不自动判分。</p>}
  </>;
}

const feedbackOptions = {
  incorrect: '题目或答案有误', ambiguous: '题意不清', out_of_scope: '超出所学范围',
  too_easy: '太简单', too_hard: '太难', helpful: '对我有帮助',
} satisfies Record<Schema['QuestionFeedback']['category'], string>;

function PracticeFeedback({ pack, slot }: { pack: Pack; slot: Practice['slot'] }) {
  const [category, setCategory] = useState<Schema['QuestionFeedback']['category']>('incorrect');
  const [comment, setComment] = useState('');
  const [status, setStatus] = useState('');
  const [saving, setSaving] = useState(false);
  const [record, setRecord] = useState<Schema['QuestionQuality']>();
  async function submit() {
    if (saving) return;
    setSaving(true);
    setStatus('正在提交…');
    try {
      const results: Schema['QuestionQuality'][] = await nativeRequest(`/v1/packs/${pack.id}/feedback`, {
        method: 'POST', body: JSON.stringify({ slot, category, comment: comment.trim() }),
      });
      const updated = results.find((entry) => entry.slot === slot);
      setRecord(updated);
      setStatus(updated?.review_requested ? '已记录反馈，题目已标记为待复核。' : '已记录反馈。');
      setComment('');
    } catch (error) {
      setStatus(error instanceof Error ? error.message : '提交失败，请重试。');
    } finally {
      setSaving(false);
    }
  }
  return <details className="bank-feedback">
    <summary>反馈这道题</summary>
    <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <select aria-label="反馈类型" value={category} disabled={saving}
        onChange={(event) => { setCategory(event.target.value as typeof category); setStatus(''); }}>
        {Object.entries(feedbackOptions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <textarea aria-label="反馈说明" maxLength={600} rows={2} placeholder="补充说明（选填）"
        disabled={saving} value={comment} onChange={(event) => setComment(event.target.value)} />
      <button type="submit" disabled={saving}>提交反馈</button>
      <span role="status">{status}</span>
      {record?.revised_in && <span>这道题已有修订稿。</span>}
    </form>
  </details>;
}

function PracticeBodies({ pack }: { pack: Pack }) {
  const endpoint = pack.kind === 'choice' ? `v1/packs/${pack.id}/practice`
    : pack.kind === 'response' ? `v2/packs/${pack.id}/response-practice`
      : pack.kind === 'python_io' ? `v1/packs/${pack.id}/execution-practice` : `v2/packs/${pack.id}/program-practice`;
  const { value, error, reload } = usePracticeRead<Practice[] | { questions: Practice[] }>(`/${endpoint}`);
  if (error) return <ReadError error={error} reload={reload} />;
  if (!value) return <p role="status" className="dt-load-line">正在读取已发布题面…</p>;
  const questions = Array.isArray(value) ? value : value.questions;
  return <section aria-label="已发布练习" className="bank-questions dt-load-result">
    {questions.map((question, index) => <article key={question.slot}>
      <h3>练习 {index + 1}{!('environment' in question) && ` · ${question.title}`}</h3><PracticeBody question={question} />
      <PracticeFeedback pack={pack} slot={question.slot} />
    </article>)}
    <p className="demo-muted">考核题在正式开考后显示，补救题按练习结果分配。</p>
  </section>;
}

const nodeTitle = (node: Node) => /^(?:第\s*[\d一二三四五六七八九十百零]+\s*[节课講讲章]|\d+\s*[.、])/.test(node.title)
  ? node.title : `${node.position}. ${node.title}`;

function noAccess(error: Error | null) {
  return !!error && 'status' in error && [401, 403, 404].includes(Number(error.status));
}

function Process({ actorId, pack, connected }: { actorId: string; pack: Pack; connected: boolean }) {
  const { data, error, refetch } = useGenerationReport(actorId, pack.id);
  return <>{error && <ReadError error={error.message} reload={() => void refetch()} />}
    {data && !noAccess(error) ? <QuestionBankGeneration report={data} executable={!['choice', 'response'].includes(pack.kind)}
      connected={connected && !error} /> : !error && <p role="status" className="dt-load-line">正在读取阶段记录…</p>}</>;
}

function NodeContents({ actorId, plan, node, examActive, connected }: {
  actorId: string; plan: Plan; node: Node; examActive: boolean; connected: boolean;
}) {
  const [chosen, setChosen] = useState(''), [mode, setMode] = useState<Mode>('process');
  const groups = versionGroups(node.packs);
  const pack = node.packs.find((item) => item.id === chosen) ??
    groups.find(([latest]) => ongoing(latest.status))?.[0] ?? groups[0]?.[0];
  if (!pack) return <QuestionBankRelayView report={null} executable={false} connected={connected} />;
  const group = groups.find((items) => items.some((item) => item.id === pack.id))!;
  const published = node.plan_revision === plan.active?.revision &&
    group.find((item) => item.status === 'published' && item.revision <= pack.revision);
  return <>
    <div className="bank-toolbar">
      <div role="group" aria-label="题包视图" className="bank-switch">
        <button type="button" aria-pressed={mode === 'process'} onClick={() => setMode('process')}>生成过程</button>
        {published && <button type="button" disabled={examActive} aria-pressed={mode === 'questions'}
          onClick={() => { setChosen(pack.id); setMode('questions'); }}>
          已发布练习{published.id !== pack.id && `（第 ${published.revision} 版）`}</button>}
      </div>
      {node.packs.length > 1 ? <label className="bank-versions">题包版本 <select value={chosen}
        onChange={(event) => { setChosen(event.target.value); setMode('process'); }}>
        <option value="">自动跟随</option>
        {groups.map((items) => <optgroup key={items[0].supply_task_id ?? items.at(-1)!.id}
          label={`${kinds[items[0].kind]} · ${new Date(items.at(-1)!.created_at).toLocaleString()}`}>
          {items.map((item) => <option key={item.id} value={item.id}>第 {item.revision} 版 · {packStatuses[item.status]}</option>)}
        </optgroup>)}
      </select></label> : null}
    </div>
    {mode === 'questions' && published ? examActive ? <Notice>正式考核期间暂停查看练习。</Notice>
      : <PracticeBodies key={published.id} pack={published} />
      : <Process key={pack.id} actorId={actorId} pack={pack} connected={connected} />}
  </>;
}

export function NodeSheet({ snapshot, plan, target, connected, children }: {
  snapshot: Schema['Snapshot']; plan: Plan; target: BankTarget; connected: boolean; children?: ReactNode;
}) {
  const { data, error, refetch } = useBankDirectory(snapshot.actor.id, plan);
  const node = !noAccess(error) && data?.find((item) => item.plan_revision === target.revision && item.node_key === target.nodeKey);
  return <>
    {(data || error) ? children : null}
    {error && <ReadError error={error.message} reload={() => void refetch()} />}
    {node ? <><h2>{nodeTitle(node)}</h2>
      <NodeContents actorId={snapshot.actor.id} plan={plan} node={node} connected={connected}
        examActive={snapshot.gates?.some((gate) => ['in_progress', 'submitted'].includes(gate.status)) ?? false} /></>
      : !error && <p role="status" className={data ? undefined : 'dt-load-line'}>{data ? '这个节点不在当前题库中。' : '正在读取节点…'}</p>}
  </>;
}

function QuestionBankWorkspace({ target }: { target: BankTarget }) {
  const { snapshot, connection } = useNative(), location = useLocation(), navigate = useNavigate();
  const plan = snapshot?.plans.find((item) => item.id === target.planId &&
    snapshot.goals.some((goal) => goal.id === item.goal_id));
  return <section className="bank-workspace bank-detail" aria-label="题库">
    <button type="button" className="bank-back" onClick={() =>
      navigate(bankLocation(location.pathname, location.search, null), { replace: true })}><ArrowLeft size={16} />返回会话</button>
    {snapshot && plan ? <NodeSheet key={JSON.stringify([snapshot.actor.id, target.planId, target.revision, target.nodeKey])}
      snapshot={snapshot} plan={plan} target={target} connected={connection === '已连接'} />
      : <p role="status" className={snapshot ? undefined : 'dt-load-line'}>{snapshot ? '这条路线不在当前题库中。' : '正在读取路线…'}</p>}
  </section>;
}

export function useQuestionBankPane() {
  useBankUpdates();
  const target = bankTarget(useLocation().search);
  if (!target) return {};
  return { view: { isLanding: false, column: 'messages' as const }, heading: '题库',
    messages: <QuestionBankWorkspace target={target} />, composer: null, badge: null, readOnlyNote: undefined,
    bandFooter: null, footer: null, renderMascot: undefined };
}

export function RouteNodes({ actorId, plan, target, openNode }: {
  actorId: string; plan: Plan; target: BankTarget | null; openNode: (target: BankTarget) => void;
}) {
  const { data, error, refetch } = useBankDirectory(actorId, plan);
  if (!data || noAccess(error)) return error ? <ReadError error={error.message} reload={() => void refetch()} /> : <p role="status" className="dt-load-line">正在读取节点…</p>;
  return <ol className="bank-nodes">{data.map((node) => {
    const current = target?.planId === plan.id && target.revision === node.plan_revision && target.nodeKey === node.node_key;
    return <li key={`${node.plan_revision}:${node.node_key}`}><button type="button" className="baseline-node"
      aria-current={current ? 'page' : undefined}
      onClick={() => openNode({ planId: plan.id, revision: node.plan_revision, nodeKey: node.node_key })}>
      <span>{nodeTitle(node)}</span>{node.plan_revision !== (plan.active ?? plan.latest).revision && <span>v{node.plan_revision}</span>}
    </button></li>;
  })}</ol>;
}

function BankLibrary({ snapshot }: { snapshot: Schema['Snapshot'] }) {
  const location = useLocation(), navigate = useNavigate(), mobile = useDrawerViewport(), { setSidebarOpen } = useSidebarToggle();
  const target = bankTarget(location.search);
  const [routeId, setRouteId] = useState(target?.planId ?? '');
  useEffect(() => { if (target?.planId) setRouteId(target.planId); }, [target?.planId]);
  const openNode = (node: BankTarget) => {
    const open = () => navigate(bankLocation(location.pathname, location.search, node));
    if (mobile) setSidebarOpen(false, open); else open();
  };
  const plans = snapshot.plans.filter((plan) => snapshot.goals.some((goal) => goal.id === plan.goal_id));
  return <>{plans.map((plan) => {
    const title = (plan.active ?? plan.latest).document.title, open = plan.id === routeId;
    return <section key={plan.id} className="bank-route">
      <button className="bank-route-toggle" aria-expanded={open} onClick={() => setRouteId(open ? '' : plan.id)}>
        <Folder size={17} /><span>{title}</span><ChevronRight size={15} /></button>
      {open && <RouteNodes actorId={snapshot.actor.id} plan={plan} target={target} openNode={openNode} />}
    </section>;
  })}{!plans.length && <p className="bank-empty">有了学习路线后，就能在这里按节点查看题目。</p>}</>;
}

export function BaselineQuestionBank() {
  const { snapshot } = useNative();
  return <section className="baseline-routes question-bank" aria-label="题库">
    <h2><Layers size={17} />题库</h2>
    {snapshot ? <BankLibrary key={snapshot.actor.id} snapshot={snapshot} /> : <p role="status" className="dt-load-line">正在读取路线…</p>}
  </section>;
}
