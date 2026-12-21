import { useEffect, useState } from 'react';
import type { components } from '@leornian/api-contracts';
import { nativeRequest, nativeStore, readAnswerDraft, saveAnswerDraft } from './native-client.mjs';
import { programTaskAnswer } from './native-practice';
import { NativeCompilation, NativeProgramPrompt } from './NativeProgramPractice';
import { Notice } from './LearningUI';

type S = components['schemas'];
type Question = S['GateView']['questions'][number];
type View = S['GateView'] | S['TransferView'];
type Answers = Record<string, string | S['ProgramFile'][]>;
type Check = S['GateSummary'] | S['TransferSummary'];
type Props = { snapshot: S['Snapshot']; pack: S['BankPack']; revision: number };
const statuses: Record<Check['status'], string> = {
  preparing: '正在核对题目独立性', ready: '新题已准备好', in_progress: '独立作答中',
  opened: '新情境练习中', submitted: '已提交，等待执行结果', passed: '已通过',
  not_passed: '本次未通过', cancelled: '已取消', blocked: '当前题目或来源条件不满足要求',
  error: '执行未完成',
};

function initial(question: Question) {
  if ('options' in question) return '';
  if (question.language === 'python_io') return question.starter_code;
  return question.language === 'sql_query' ? question.starter_query : question.files;
}

function Answer({ question, value, change, disabled, transfer }: {
  question: Question; value: Answers[string]; change: (value: Answers[string]) => void;
  disabled: boolean; transfer: boolean;
}) {
  const field = (label: string, text: string, edit: (value: string) => void, locked = false) =>
    <label key={label} className="block">{label}
      <textarea className="w-full rounded border bg-transparent p-2 font-mono" rows={6}
        spellCheck={false} value={text} readOnly={locked} onChange={event => edit(event.target.value)} />
    </label>;
  return <fieldset disabled={disabled}>
    {'environment' in question ? <NativeProgramPrompt task={question} purpose={transfer ? 'transfer' : 'assessment'} />
      : <><legend>{question.title}</legend><p className="whitespace-pre-wrap">{question.prompt}</p></>}
    {'options' in question ? question.options.map(option =>
      <label key={option.key} className="flex items-start gap-2 py-1">
        <input type="radio" name={question.slot} checked={value === option.key}
          onChange={() => change(option.key)} />{option.key} · {option.text}
      </label>) : typeof value === 'string'
      ? field(question.language === 'sql_query' ? 'SQL' : 'Python', value, change)
      : value.map(file => field(file.path, file.content, content =>
        change(value.map(item => item.path === file.path ? { ...item, content } : item)), file.read_only))}
  </fieldset>;
}

function payload(question: Question, value: Answers[string]) {
  if ('options' in question) return question.options.some(o => o.key === value) ? { selected_key: value } : null;
  if (question.language === 'python_io') return typeof value === 'string' && value.trim() &&
    new TextEncoder().encode(value).length <= 12000 ? { code: value } : null;
  const answer = programTaskAnswer(question, value);
  return answer ? { answer } : null;
}

function readDraft(key: string): Answers {
  const saved = readAnswerDraft(key);
  return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
}

function restoreAnswer(question: Question, saved: Answers[string] | undefined) {
  const starter = initial(question);
  if (typeof starter === 'string') return typeof saved === 'string' ? saved : starter;
  if (!Array.isArray(saved)) return starter;
  return starter.map(file => {
    const edit = saved.find(item => item?.path === file.path);
    return !file.read_only && typeof edit?.content === 'string' ? { ...file, content: edit.content } : file;
  });
}

function CheckPanel({ check, actorId, prepare, revision, transfer }: {
  check?: Check; actorId: string; prepare?: string; revision: number; transfer: boolean;
}) {
  const [view, setView] = useState<View>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [retry, reload] = useState(0);
  const draftKey = `leornian.assessment:${actorId}:${check?.id}`;
  const [answers, setAnswers] = useState<Answers>(() => readDraft(draftKey));
  const root = check ? `/v1/${transfer ? 'transfers' : 'gates'}/${check.id}` : '';
  useEffect(() => {
    if (!root) return;
    const abort = new AbortController();
    setView(undefined);
    setError('');
    void nativeRequest(root, { signal: abort.signal }).then((current: View) => {
      if (!abort.signal.aborted) setView(current);
    }).catch((e: Error) => { if (!abort.signal.aborted) setError(e.message); });
    return () => abort.abort();
  }, [root, check?.status, retry]);
  function edit(slot: string, value: Answers[string]) {
    const next = { ...answers, [slot]: value };
    setAnswers(next);
    if (!saveAnswerDraft(draftKey, next)) setError('此设备无法长期保存草稿，请保留当前页面。');
  }
  const current = view && ('gate' in view ? view.gate : view.transfer) || check;
  const questions = !view ? [] : 'questions' in view ? view.questions : view.question ? [view.question] : [];
  const values = questions.map(q => restoreAnswer(q, answers[q.slot]));
  const entries = questions.map((q, i) => payload(q, values[i]));
  const actions = new Set<string>(view?.allowed_actions);
  async function send(action: 'prepare' | 'start' | 'open' | 'submit' | 'cancel') {
    if (busy) return;
    setBusy(true);
    setError('');
    const key = crypto.randomUUID();
    try {
      if (action === 'prepare' && prepare) {
        const lookup = transfer ? `/v1/transfer-requests/${key}` : `${prepare}/${key}`;
        await nativeStore.write(prepare, { expected_plan_revision: revision }, { key, lookup });
        return;
      }
      if (!current) return;
      let path = `${root}/${action}`;
      let lookup = `${root}/${action === 'start' ? 'start-receipt' : action === 'open' ? 'opening' : 'cancellation'}`;
      let body: object = {};
      if (action === 'submit') {
        if (!entries.length || entries.some(answer => !answer)) return;
        const choice = 'selected_key' in entries[0]!;
        const project = 'answer' in entries[0]!;
        const answerPath = project ? 'program-submissions' : choice ? 'submissions' : 'execution-submissions';
        if (transfer) {
          path = `${project ? '/v2' : '/v1'}/transfers/${current.id}/${answerPath}`;
          lookup = `${root}/submissions/${key}`;
          body = entries[0]!;
        } else {
          path = `${project ? '/v2/gates' : '/v1/concept-gates'}/${current.id}/${answerPath}`;
          lookup = `${path}/${key}`;
          body = { [choice ? 'answers' : 'programs']: entries.map((answer, i) => ({
            slot: questions[i].slot, ...answer,
          })) };
        }
      }
      const result: View = await nativeStore.write(path, body, { key, lookup });
      setView(result);
      if (action === 'submit' || action === 'cancel') {
        try { localStorage.removeItem(draftKey); } catch { /* Storage may be disabled. */ }
        try { sessionStorage.removeItem(draftKey); } catch { /* The receipt is authoritative. */ }
      }
    } catch (e) { setError(e instanceof Error ? e.message : '请先核对原操作。'); }
    finally { setBusy(false); }
  }
  return <section className="bank-feedback" aria-label={transfer ? '新情境验证' : '独立考核'}>
    <strong>{transfer ? '新情境验证' : '独立考核'}</strong>
    {current && <p role="status">{statuses[current.status]}{view?.blocked_reason ? ` · ${view.blocked_reason}` : ''}</p>}
    {prepare && (!current || !('opened_at' in current ? current.opened_at : current.started_at)
      && ['cancelled', 'blocked'].includes(current.status)) &&
      <button type="button" disabled={busy} onClick={() => void send('prepare')}>
        {transfer ? '准备新情境任务' : '核对考核条件'}
      </button>}
    {(actions.has('open') || actions.has('start')) && <p>
      {transfer ? '保留原练习记录，单独验证新情境。' : '两题一起提交。开始后暂停 AI 帮助，取消后这组题不能再用于独立考核。'}
      <button type="button" disabled={busy} onClick={() => void send(transfer ? 'open' : 'start')}>
        {transfer ? '打开新题' : '开始独立考核'}
      </button>
    </p>}
    {questions.map((question, i) => {
      const result = view && ('gate' in view ? view.results.find(item => item.slot === question.slot) : view.result);
      return <div key={question.slot}>
        <Answer question={question} value={result?.selected_key ?? values[i]}
          change={value => edit(question.slot, value)} disabled={busy || !actions.has('submit')} transfer={transfer} />
        {result && <p>{result.correct ? '回答正确' : '需要再练'} · {result.explanation}</p>}
      </div>;
    })}
    {view && 'gate' in view && view.program_results?.map(row =>
      <div key={row.slot}><NativeCompilation result={row.compilation} />
        <p>{row.passed_cases} / 3 · {row.feedback || row.error_code || statuses[row.status]}</p>
      </div>)}
    {actions.has('submit') && <button type="button" disabled={busy || !entries.length || entries.some(a => !a)}
      onClick={() => void send('submit')}>{transfer ? '提交新题' : '提交两道考核'}</button>}
    {actions.has('cancel') && <button type="button" disabled={busy} onClick={() => void send('cancel')}>取消本次任务</button>}
    {error && <Notice>{error} <button type="button" onClick={() => reload(n => n + 1)}>重新读取</button></Notice>}
  </section>;
}

export function IndependentCheck({ snapshot, pack, revision }: Props) {
  const gate = snapshot.gates?.find(item => item.pack_id === pack.id);
  const transfer = snapshot.transfers?.find(item => item.source_pack_id === pack.id);
  const exam = snapshot.gates?.find(item => ['in_progress', 'submitted'].includes(item.status));
  if (pack.kind === 'response' || exam && exam.id !== gate?.id) return null;
  const choice = pack.kind === 'choice', python = pack.kind === 'python_io';
  const attempts = choice ? snapshot.choice_results : python ? snapshot.python_attempts : snapshot.program_attempts;
  const practice = attempts?.filter(item => item.pack_id === pack.id) ?? [];
  const prepared = ['practice_1', 'practice_2'].every(slot => practice.some(item => item.slot === slot));
  const remediation = choice
    ? snapshot.remediations?.find(item => item.pack_id === pack.id && item.transfer_required)
    : practice.find(item => item.slot === 'remediation_1' && 'status' in item && item.status === 'not_passed');
  const transferOwner = choice ? 'v1/remediations' : python ? 'v1/python-attempts' : 'v2/program-attempts';
  const request = choice ? 'gate-requests' : python ? 'execution-gate-requests' : 'program-gate-requests';
  const props = { actorId: snapshot.actor.id, revision };
  return <>
    {!exam && (transfer || remediation) && <CheckPanel {...props} key={transfer?.id ?? `transfer:${pack.id}`}
      check={transfer} transfer prepare={remediation ? `/${transferOwner}/${remediation.id}/transfer-requests` : undefined} />}
    {(gate || prepared && !remediation) && <CheckPanel {...props} key={gate?.id ?? `gate:${pack.id}`} check={gate}
      transfer={false} prepare={`/${choice || python ? 'v1' : 'v2'}/packs/${pack.id}/${request}`} />}
  </>;
}
