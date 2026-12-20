import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import type { ComponentType, ReactNode } from 'react';
import { useParams } from 'react-router-dom';
import { History, Lightbulb } from 'lucide-react';
import { ArtifactFrame, Disclosure, Notice } from './LearningUI';
import * as UI from './LearningComponents';
import LearningCompositionV2 from './LearningCompositionV2';
import type { CodeWorkbenchContent, CompositionDraftV2, CompositionIntentV2, CompositionV2, ExampleWorkbench } from './LearningCompositionV2';
import { compositionContentKey, executableCode, initialCompositionDraftV2 } from './composition-v2-runtime.mjs';
import { nativeRequest, nativeStore, readArtifactDraft, saveAnswerDraft, NATIVE_CODE_REVIEW_CAPABILITY } from './native-client.mjs';
import { practiceChanged, practiceCommand, practiceReceipts, programAnswer, restorePracticeDraft, submittedReviewReceipts } from './native-practice';
import type { PracticeCommand } from './native-practice';
import { NativePracticeAttempts, NativePracticeProgress, NativePracticePrompt, NativePracticeRecord, NativePracticeSample } from './NativePractice';
import { NativeProgramLanguage } from './NativeProgramPractice';
import NativeExampleRun from './NativeExampleRun';
import { NativeAssistance } from './NativeAssistance';
import type { components } from '@leornian/api-contracts';
import { NativeDemo, type DemoCommand } from './NativeDemo';
import { NativeReviewReport, type ReviewReportCommand } from './NativeReviewReport';
import NativePlanAction from './NativePlanAction';

type Snapshot = components['schemas']['Snapshot'];
type Artifact = components['schemas']['CompositionArtifactView'] | components['schemas']['LearningArtifactView'];
type ArtifactSummary = components['schemas']['CompositionArtifactSummary'] | components['schemas']['LearningArtifactSummary'];
export type NativeArtifactFrameProps = Pick<ArtifactSummary, 'id' | 'kind' | 'state'> & {
  title: string; issue?: 'unknown' | 'unavailable'; children: ReactNode;
};
type NativeFrame = ComponentType<NativeArtifactFrameProps>;
type Source = components['schemas']['CompositionSourceView'];
export type RenderArtifactSource = (content: Source | null, error?: string) => ReactNode;
type Focus = components['schemas']['TeachingFocus'];
export const useNative = () => useSyncExternalStore(nativeStore.subscribe, nativeStore.getSnapshot);

export function selectedFocus(snapshot: Snapshot | null, conversationId?: string): Focus {
  if (!snapshot || !conversationId) return { kind: 'goal' };
  try {
    const data = JSON.parse(sessionStorage.getItem(`leornian.native.focus:${snapshot.actor.id}:${conversationId}`) ?? 'null');
    const conversation = snapshot.conversations.find((item) => item.id === conversationId);
    const plan = snapshot.plans.find((item) => item.goal_id === conversation?.goal_id);
    if (data?.plan_id === plan?.id && data.expected_plan_revision === plan?.active?.revision &&
      plan?.active?.document.nodes.some((node) => node.key === data.node_key)) return data;
  } catch {}
  return { kind: 'goal' };
}

function legacyDefinition(view: Extract<Artifact, { schema_version: 'learning_artifact.v1' }>): CompositionV2 {
  if (view.presentation.type === 'knowledge_check') return {
    schema_version: 'learning_composition.v2', title: view.title, layout: 'stack', states: { answer: { type: 'choice', value: [] } },
    components: [
      { id: 'answer', component: 'ChoiceAnswer', props: { label: view.title, state: 'answer', multiple: false,
        options: view.presentation.question.options.map((option) => ({ id: option.key, text: option.text })) } },
      { id: 'submit', component: 'ArtifactAction', props: { label: '提交回答', event: 'submit_answer', for_component: 'answer', primary: true } },
    ],
  };
  return {
    schema_version: 'learning_composition.v2', title: view.title, layout: 'stack',
    states: { code: { type: 'code', value: view.presentation.task.starter_code, read_only: false } },
    components: [
      ...(view.practice_only ? [] : [{ id: 'sample', component: 'DataTable' as const, props: {
        label: '公开样例，不代替完整评测', columns: ['输入', '样例输出'],
        rows: [[JSON.stringify(view.presentation.task.sample.input), String(view.presentation.task.sample.expected)]] } }]),
      { id: 'editor', component: 'CodeEditor', props: { label: 'Python 代码', state: 'code' } },
      { id: 'run', component: 'ArtifactAction', props: { label: '运行并评测', event: 'check_code', for_component: 'editor', primary: true } },
    ],
  };
}

function NativeArtifact({ view, actorId, renderSource, Frame }: {
  view: Artifact; actorId: string; renderSource?: RenderArtifactSource; Frame: NativeFrame;
}) {
  const state = useNative(), [error, setError] = useState('');
  const practiceOnly = view.practice_only;
  const contentKey = compositionContentKey(view);
  const definition = useMemo(() => view.schema_version === 'learning_artifact.v2'
    ? view.presentation.definition : legacyDefinition(view), [contentKey]);
  const saved = useMemo(() => {
    const value = readArtifactDraft(actorId, view, definition, initialCompositionDraftV2);
    if (view.schema_version === 'learning_artifact.v1' && view.result && !(practiceOnly && value.restored)) {
      if ('selected_key' in view.result) value.draft.values.answer = [view.result.selected_key];
      else value.draft.values.code = view.result.code;
    }
    if (view.schema_version === 'learning_artifact.v2' && !(practiceOnly && value.restored)) {
      restorePracticeDraft(definition, view.component_bindings ?? [], value.draft, value.restored);
    }
    return value;
  }, [actorId, contentKey, practiceOnly]);
  const [draft, setDraft] = useState<CompositionDraftV2>(saved.draft);
  const [busy, setBusy] = useState(false);
  const unknown = state.pending.some((pending) => pending.path.includes(`/learning-artifacts/${view.id}/`));
  const root = `/v2/conversations/${view.conversation_id}/learning-artifacts/${view.id}`;
  const terminal = ['cancelled', 'superseded'].includes(view.state);
  const bindings = view.schema_version === 'learning_artifact.v2' ? view.component_bindings ?? [] : [];
  useEffect(() => {
    if (practiceOnly) return;
    setDraft((previous) => {
      const next = { ...previous, values: { ...previous.values } };
      restorePracticeDraft(definition, bindings, next, true);
      return JSON.stringify(next.values) === JSON.stringify(previous.values) ? previous : next;
    });
  }, [view.revision, practiceOnly]);
  const send = async (action: PracticeCommand | DemoCommand | ReviewReportCommand | { action: 'respond' | 'run'; payload?: unknown }) => {
    if (practiceOnly || busy || unknown || terminal) return;
    setBusy(true); setError('');
    const clientActionId = crypto.randomUUID();
    try {
      await nativeStore.write(`${root}/actions`, { ...action, client_action_id: clientActionId, expected_artifact_revision: view.revision },
        { key: clientActionId, lookup: `${root}/actions/${clientActionId}` });
    } catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  };
  const act = (intent: CompositionIntentV2) => {
    let action: Parameters<typeof send>[0] | null;
    if (view.schema_version === 'learning_artifact.v1' && intent.type === 'submit_answer' &&
      intent.response.type === 'choice' && view.allowed_actions.includes('respond')) action = { action: 'respond', payload: { selected_key: intent.response.value[0] } };
    else if (view.schema_version === 'learning_artifact.v1' && intent.type === 'check_code' &&
      intent.submission.type === 'code' && view.allowed_actions.includes('run')) action = { action: 'run', payload: { code: intent.submission.code } };
    else action = practiceCommand(intent, bindings);
    if (action) void send(action);
  };
  const allowed = view.schema_version === 'learning_artifact.v1' ? [
    ...(view.allowed_actions.includes('respond') ? [{ component_id: 'answer', event: 'submit_answer' as const }] : []),
    ...(view.allowed_actions.includes('run') ? [{ component_id: 'editor', event: 'check_code' as const }] : []),
  ] : definition.components.flatMap((node) => {
    if (node.component !== 'ArtifactAction') return [];
    const { event, for_component } = node.props;
    const binding = bindings.find((item) => item.component_id === for_component);
    const target = definition.components.find((item) => item.id === for_component);
    const changed = binding && target && 'state' in target.props
      ? practiceChanged(binding, draft.values[target.props.state]) : true;
    const permitted = event === 'preview' ||
      (event === 'submit_answer' || event === 'submit_review') && binding?.allowed_actions.includes('respond') ||
      event === 'check_code' && changed && binding?.allowed_actions.includes('run');
    return permitted ? [{ component_id: for_component, event }] : [];
  });
  const codeWorkbenches: Record<string, CodeWorkbenchContent> = {};
  const exampleWorkbenches: Record<string, ExampleWorkbench> = {};
  for (const binding of bindings) {
    const presentation = binding.source.presentation;
    if (presentation.type !== 'code_workspace' && presentation.type !== 'program_practice') continue;
    const node = definition.components.find((item) => item.id === binding.component_id);
    if (!node || (node.component !== 'CodeEditor' && node.component !== 'CodeDiff')) continue;
    if (practiceOnly) {
      const value = draft.values[node.props.state];
      const program = presentation.type === 'program_practice';
      const answer = program ? programAnswer(binding, value) :
        typeof value === 'string' && executableCode(value) ? { code: value } : null;
      exampleWorkbenches[node.id] = {
        render: (editor) => <NativeExampleRun root={root} actorId={actorId} revision={view.revision}
          componentId={node.id} title={binding.source.title} code="" languages={[]} editor={editor}
          disabled={busy || unknown} practiceOnly description={<UI.Explanation><p>{presentation.task.prompt}</p></UI.Explanation>}
          sample={{ answer, language: program ? <NativeProgramLanguage task={presentation.task} /> : 'Python',
            tests: <NativePracticeSample binding={binding} />, history: <><NativePracticeAttempts binding={binding} />
              <NativePracticeRecord binding={binding} /></> }} />,
      };
      continue;
    }
    if (!definition.components.some((item) => item.component === 'ArtifactAction' &&
      item.props.event === 'check_code' && item.props.for_component === node.id)) continue;
    const unchanged = !practiceChanged(binding, draft.values[node.props.state]);
    const result = binding.result;
    codeWorkbenches[node.id] = {
      title: binding.source.title,
      language: presentation.type === 'program_practice'
        ? <NativeProgramLanguage task={presentation.task} /> : <span>Python</span>,
      tests: <NativePracticeSample binding={binding} />,
      tabs: [
        { id: 'assistance', label: '提示答疑', icon: Lightbulb, content: <NativeAssistance binding={binding}
          blocked={busy || unknown || terminal} onCommand={(command) => void send(command)} /> },
        { id: 'history', label: '运行记录', icon: History, content: <NativePracticeAttempts binding={binding} /> },
      ],
      hasResult: Boolean(result),
      busy: binding.state === 'running',
      runPhase: unchanged && result && 'status' in result
        ? result.status === 'passed' ? 'completed' : result.status === 'not_passed' ? 'attention' : 'idle' : 'idle',
    };
  }
  if (practiceOnly && view.schema_version === 'learning_artifact.v1' && view.presentation.type === 'code_workspace') {
    const task = view.presentation.task, code = String(draft.values.code ?? '');
    exampleWorkbenches.editor = { render: (editor) => <NativeExampleRun
      root={root} actorId={actorId} revision={view.revision} componentId="editor"
      title={task.title} code="" languages={[]} editor={editor} disabled={busy || unknown} practiceOnly
      description={<p>{task.prompt}</p>} sample={{ answer: executableCode(code) ? { code } : null,
        language: 'Python', tests: <UI.DataTable label="公开样例" columns={['输入', '参考输出']}
          rows={[[JSON.stringify(task.sample.input), String(task.sample.expected)]]} /> }} /> };
  }
  if (view.schema_version === 'learning_artifact.v2') {
    const workspace = view.presentation.example_workspace;
    const editors = new Set([...Object.keys(view.example_runners ?? {}), ...(workspace ? [workspace.editor] : [])]);
    const explanations = definition.components.filter((node) => node.component === 'Explanation');
    const singleGuide = editors.size === 1 && explanations.length === 1 && definition.components.every(
      (node) => editors.has(node.id) || node.component === 'Explanation' || node.component === 'SourceReference');
    for (const node of definition.components) {
      if (!editors.has(node.id) || codeWorkbenches[node.id] || (node.component !== 'CodeEditor' && node.component !== 'CodeDiff')) continue;
      const selected = workspace?.editor === node.id ? workspace : null;
      const props = node.props;
      exampleWorkbenches[node.id] = {
        descriptionId: selected?.description ?? (singleGuide ? explanations[0].id : undefined),
        render: (editor, description) => <NativeExampleRun key={`${actorId}:${root}:${view.revision}:${node.id}`}
          root={root} actorId={actorId} componentId={node.id} revision={view.revision} title={props.label}
          code={String(draft.values[props.state] ?? '')} editor={editor} description={description} workspace={selected}
          surface={view.example_run_surface} languages={view.example_runners?.[node.id] ?? []}
          practiceOnly={practiceOnly} disabled={busy || terminal || unknown} />,
      };
    }
  }
  return <Frame id={view.id} title={view.title} kind={view.kind} state={view.state} issue={unknown ? 'unknown' : undefined}>
    {practiceOnly && <p className="demo-muted">自由练习 · 可以继续尝试，不计入学习记录。</p>}
    {view.schema_version === 'learning_artifact.v1' && !exampleWorkbenches.editor && <UI.Explanation><p>{view.presentation.type === 'knowledge_check'
      ? view.presentation.question.prompt : view.presentation.task.prompt}</p></UI.Explanation>}
    <LearningCompositionV2 definition={definition} binding={view} draft={draft} allowedActions={allowed}
      codeWorkbenches={codeWorkbenches} exampleWorkbenches={exampleWorkbenches}
      readOnly={terminal} practiceOnly={practiceOnly} status={unknown ? 'unknown' : busy || !practiceOnly && view.schema_version === 'learning_artifact.v1' && view.state === 'running' ? 'busy' : view.state === 'cancelled' ? 'cancelled' : 'ready'}
      lockedComponents={practiceOnly ? [] : bindings.filter((binding) => !binding.allowed_actions.some((action) =>
        action === 'respond' || action === 'run')).map((binding) => binding.component_id)}
      receipts={view.schema_version === 'learning_artifact.v2'
        ? [...(practiceOnly ? [] : practiceReceipts(view)), ...submittedReviewReceipts(view)] : []}
      beforeComponent={(id) => {
        const binding = bindings.find((item) => item.component_id === id);
        if (binding) return <NativePracticePrompt binding={binding} practiceOnly={practiceOnly} showSample={!codeWorkbenches[id]} />;
        const review = view.schema_version === 'learning_artifact.v2'
          ? view.review_bindings?.find((item) => item.component_id === id) : null;
        return review ? <div role="group" aria-label="代码审查的原始提交">
          <UI.Explanation title={review.task.title}><p>{review.task.prompt}</p></UI.Explanation>
          <p>固定第 {review.attempt.attempt_number} 次提交 · {review.attempt.id}</p>
          <UI.ResultFeedback label={review.attempt.status === 'error'
            ? `原执行异常（不是能力结论）：${review.attempt.feedback ?? ''}`
            : `原评测${review.recorded_correct ? '通过' : '未通过'}：${review.attempt.feedback ?? ''}`}
            columns={review.attempt.status === 'error' ? [] : ['通过用例', '总用例']}
            rows={review.attempt.status === 'error' ? [] : [[String(review.attempt.passed_cases), String(review.attempt.total_cases)]]} />
          <p className="demo-muted">批注是教学反馈，不改变原评分。修改或再次运行请回到原练习；此处不运行代码。</p>
        </div> : null;
      }}
      afterComponent={(id) => {
        if (renderSource && state.reader?.path === `${root}/sources/${id}`) {
          return renderSource(state.reader.content ?? null, state.reader.error);
        }
        const report = view.schema_version === 'learning_artifact.v2'
          ? view.review_reports?.find((item) => item.component_id === id) : null;
        if (report) return <NativeReviewReport report={report} blocked={busy || unknown || terminal}
          pending={state.pending.some((pending) => pending.path === `${root}/actions` &&
            'action' in pending.body && pending.body.action === 'complete_review')}
          onCommand={(command) => void send(command)} />;
        const binding = bindings.find((item) => item.component_id === id);
        const node = definition.components.find((item) => item.id === id);
        const demo = view.schema_version === 'learning_artifact.v2'
          ? view.demo_bindings?.find((item) => item.component_id === id) : null;
        if (demo) return <NativeDemo key={`${id}:${demo.completion_count ?? demo.completions?.length ?? 0}`}
          demo={demo} definition={definition} draft={draft} practiceOnly={practiceOnly}
          blocked={busy || unknown || terminal || view.state === 'running'}
          onHistory={(before) => nativeRequest(`${root}/demos/${id}/completions?demo_capability=learning_demo_events.v1&before=${before}&limit=20`)}
          onCommand={(command) => void send(command)} />;
        if (practiceOnly && binding) return <NativePracticeRecord binding={binding} />;
        return binding && node && 'state' in node.props ? <>
          <NativePracticeProgress binding={binding}
            code={String(draft.values[node.props.state] ?? '')} blocked={busy || unknown || terminal}
            value={draft.values[node.props.state]}
            showHistory={!codeWorkbenches[id]}
            onCommand={(command) => void send(command)} />
          {!codeWorkbenches[id] && <NativeAssistance binding={binding} blocked={busy || unknown || terminal}
            onCommand={(command) => void send(command)} />}
        </> : null;
      }}
      onDraftChange={(next) => {
        setDraft(next);
        if (!saveAnswerDraft(saved.key, next)) setError('浏览器无法长期保存草稿，请保持当前页面打开。');
      }}
      onAction={(intent) => void act(intent)}
      onSource={(_, componentId) => { void nativeStore.openSource(`${root}/sources/${componentId}`); }} />
    {view.schema_version === 'learning_artifact.v1' && view.result && <Disclosure title="原提交结果">{
      'correct' in view.result ? <UI.AnswerFeedback kind={view.result.correct ? 'correct' : 'incorrect'}>原选择：{view.result.selected_key}。{view.result.explanation}</UI.AnswerFeedback>
        : <UI.ResultFeedback label={view.result.status === 'queued' ? '已接收，等待原本机 Runner'
          : `${view.result.feedback ?? view.result.status} · ${view.result.passed_cases}/${view.result.total_cases}`} />
    }</Disclosure>}
    {error && <Notice>{error}</Notice>}
  </Frame>;
}

export function NativeArtifacts({ messageId, renderSource, frame: Frame = ArtifactFrame }: {
  messageId?: string; renderSource?: RenderArtifactSource; frame?: NativeFrame;
}) {
  const state = useNative(), { conversationId } = useParams();
  const [views, setViews] = useState<Artifact[]>([]), [error, setError] = useState('');
  const [unavailable, setUnavailable] = useState<{ summary: ArtifactSummary; message: string }[]>([]);
  const turnId = messageId?.endsWith(':assistant') ? messageId.slice(0, -':assistant'.length) : '';
  useEffect(() => {
    if (!conversationId || !turnId) return;
    const controller = new AbortController();
    void (async () => {
      const all: Artifact[] = [];
      const unavailable: { summary: ArtifactSummary; message: string }[] = [];
      let before = '';
      do {
        const page = await nativeRequest(`/v2/conversations/${conversationId}/learning-artifacts?limit=100${before ? `&before=${before}` : ''}`, { signal: controller.signal });
        for (const summary of page.filter((item: { source_turn_id: string }) => item.source_turn_id === turnId)) {
          try {
            all.push(await nativeRequest(`/v2/conversations/${conversationId}/learning-artifacts/${summary.id}?response_capability=learning_responses.v1&code_review_capability=${NATIVE_CODE_REVIEW_CAPABILITY}&program_capability=learning_programs.v2&direct_answer_capability=learning_direct_answers.v1&hint_capability=learning_hints.v1&demo_capability=learning_demo_events.v1&example_capability=learning_example_runs.v2`, { signal: controller.signal }));
          } catch (problem) {
            if (controller.signal.aborted) throw problem;
            unavailable.push({ summary, message: (problem as Error).message });
          }
        }
        before = page.length === 100 ? page.at(-1).id : '';
      } while (before);
      if (!controller.signal.aborted) { setViews(all); setUnavailable(unavailable); setError(''); }
    })().catch((problem) => { if (!controller.signal.aborted) { setViews([]); setUnavailable([]); setError(problem.message); } });
    return () => controller.abort();
  }, [conversationId, turnId, state.epoch]);
  if (!turnId || !state.snapshot) return null;
  const actorId = state.snapshot.actor.id;
  return <><NativePlanAction conversationId={conversationId} turnId={turnId} />
    {views.map((view) => <NativeArtifact key={`${actorId}:${compositionContentKey(view)}:${Boolean(view.practice_only)}`}
    view={view} actorId={actorId} renderSource={renderSource} Frame={Frame} />)}
    {unavailable.map((item) => <UnavailableArtifact key={item.summary.id} {...item} Frame={Frame} />)}
    {error && <Notice>{error}</Notice>}</>;
}

function UnavailableArtifact({ summary, message, Frame }: { summary: ArtifactSummary; message: string; Frame: NativeFrame }) {
  const state = useNative();
  const path = `/v2/conversations/${summary.conversation_id}/learning-artifacts/${summary.id}`;
  const unknown = state.pending.some((pending) => pending.path === `${path}/actions`);
  return <Frame id={summary.id} title="工件内容暂不可读" kind={summary.kind} state={summary.state} issue={unknown ? 'unknown' : 'unavailable'}>
    <Notice>当前绑定或来源权限需重新核对，不改读其他内容：{message}</Notice>
    {unknown && <Notice>原动作尚待只读核对，不会重发。</Notice>}
  </Frame>;
}
