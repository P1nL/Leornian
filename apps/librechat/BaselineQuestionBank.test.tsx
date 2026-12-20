import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { BaselineQuestionBank, useQuestionBankPane } from './BaselineQuestionBank';
import { generationMessages } from './generation-relay';

const live = vi.hoisted(() => ({ state: {} as any, request: vi.fn(), mobile: false, close: vi.fn(),
  listeners: new Set<(actor: string, pack: string | null) => void>() }));
vi.mock('./NativeLearning', () => ({ useNative: () => live.state }));
vi.mock('./native-client.mjs', () => ({ nativeRequest: live.request, nativeStore: {
  onBankUpdate: (listener: (actor: string, pack: string | null) => void) => {
    live.listeners.add(listener); return () => live.listeners.delete(listener);
  },
} }));
vi.mock('~/hooks/Nav/useDrawerViewport', () => ({ default: () => live.mobile }));
vi.mock('~/hooks/Nav/useSidebarToggle', () => ({ default: () => ({ setSidebarOpen: live.close }) }));
const route = { id: 'route', goal_id: 'goal', active: { revision: 2, document: { title: 'Python 入门' } },
  latest: { revision: 2, document: { title: 'Python 入门' } } };
const pack = { id: 'published', revision: 2, plan_revision: 2, node_key: 'loop', kind: 'choice',
  status: 'published', predecessor_id: 'draft', supply_task_id: 'task', created_at: '2026-11-25T01:00:00Z' };
const old = { ...pack, id: 'draft', revision: 1, predecessor_id: null, status: 'changes_required' };
const nodes = [{ title: '循环', node_key: 'loop', position: 1, plan_revision: 2, packs: [pack, old] },
  { title: '函数', node_key: 'func', position: 2, plan_revision: 2, packs: [] }];
const notes = ['检查题目条件是否有多种解释。'];
const report = { pack_id: 'published', status: 'published', published_at: pack.created_at, qualifications: {},
  stages: [{ role: 'ambiguity', status: 'succeeded', started_at: pack.created_at, completed_at: pack.created_at,
    public_notes: notes, independence: 'supported', decisions: { practice_1: 'pass' } }] };
const titles = () => live.request.mock.calls.map(([path]) => path);

beforeEach(() => {
  vi.spyOn(window.HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => null);
  live.mobile = false;
  live.close.mockReset().mockImplementation((_open, done) => done());
  live.state = { connection: '已连接', snapshot: { actor: { id: 'learner' }, goals: [{ id: 'goal' }], plans: [route], runs: [], packs: [], gates: [] } };
  live.request.mockReset().mockImplementation(async (path) => {
    if (path === '/v1/plans/route/question-bank') return nodes;
    if (path === '/v1/packs/published/generation') return report;
    if (path === '/v1/packs/draft/generation') return { ...report, pack_id: 'draft', status: 'changes_required', published_at: null,
      stages: [{ ...report.stages[0], public_notes: [], independence: 'revise', decisions: { practice_1: 'revise' } }] };
    if (path === '/v1/packs/published/practice') return { questions: [{ title: '辨认输出', slot: 'practice_1', prompt: '哪一行会先输出？',
      options: [{ key: 'A', text: '第一行' }, { key: 'B', text: '第二行' }] }] };
    if (path === '/v1/packs/published/feedback') return [{ slot: 'practice_1', review_requested: true }];
    throw new Error(`Unexpected request ${path}`);
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function Chat({ sidebar }: { sidebar: boolean }) {
  const pane = useQuestionBankPane(), location = useLocation();
  return <>{sidebar && <aside><BaselineQuestionBank /></aside>}
    <main>{pane.messages ?? <p>原会话 {location.search}</p>}</main></>;
}

function openApp(initial = '/c/chat?node=original', sidebar = true) {
  const query = new QueryClient();
  const wrap = (show: boolean) => <QueryClientProvider client={query}><MemoryRouter initialEntries={[initial]}>
    <Chat sidebar={show} /></MemoryRouter></QueryClientProvider>;
  const view = render(wrap(sidebar));
  return { refresh: (show = sidebar) => view.rerender(wrap(show)) };
}

function bankEvent(packId: string | null, actorId = 'learner') {
  act(() => { for (const notify of live.listeners) notify(actorId, packId); });
}

async function openNode() {
  fireEvent.click(screen.getByRole('button', { name: 'Python 入门' }));
  const leaf = await screen.findByRole('button', { name: '1. 循环' });
  expect(leaf.hasAttribute('aria-expanded')).toBe(false);
  fireEvent.click(leaf);
}

test('a leaf opens the generation report in the conversation without a modal, practice exposure or teaching writes', async () => {
  openApp();
  expect(titles()).toEqual([]);
  await openNode();
  const timeline = await within(screen.getByRole('main')).findByRole('region', { name: '题目生成过程' });
  const title = screen.getByRole('heading', { name: '1. 循环' });
  expect(document.activeElement).not.toBe(title);
  expect(title.hasAttribute('tabindex')).toBe(false);
  expect(within(screen.getByRole('complementary')).queryByText('生成过程')).toBeNull();
  expect(screen.queryByRole('dialog')).toBeNull();
  fireEvent.click(within(timeline).getByText('题意与歧义').closest('summary')!);
  expect(within(timeline).getByText(notes[0])).toBeTruthy();
  expect(within(timeline).getByText('练习一')).toBeTruthy();
  expect(screen.queryByText('哪一行会先输出？')).toBeNull();
  fireEvent.change(screen.getByRole('combobox', { name: /题包版本/ }), { target: { value: 'draft' } });
  await screen.findByText('本版题包：需修订');
  expect(screen.queryByRole('button', { name: '已发布练习' })).toBeNull();
  expect(screen.queryByText(notes[0])).toBeNull();
  expect(titles()).toEqual(['/v1/plans/route/question-bank', '/v1/packs/published/generation', '/v1/packs/draft/generation']);
  fireEvent.click(screen.getByRole('button', { name: '返回会话' }));
  expect(screen.getByText('原会话 ?node=original')).toBeTruthy();
});

test('only explicitly opening published practice reads the original question body', async () => {
  const view = openApp();
  await openNode();
  fireEvent.click(await screen.findByRole('button', { name: '已发布练习' }));
  await screen.findByText('哪一行会先输出？');
  expect(screen.getByText('A. 第一行')).toBeTruthy();
  expect(titles().filter((path) => path.endsWith('/practice'))).toEqual(['/v1/packs/published/practice']);
  live.state.snapshot.gates = [{ status: 'in_progress' }];
  view.refresh();
  expect(screen.queryByText('哪一行会先输出？')).toBeNull();
  expect(screen.getByText('正式考核期间暂停查看练习。')).toBeTruthy();
});

test('feedback is bound to the displayed practice and pack revision', async () => {
  openApp();
  await openNode();
  fireEvent.click(await screen.findByRole('button', { name: '已发布练习' }));
  fireEvent.click(await screen.findByText('反馈这道题'));
  fireEvent.change(screen.getByLabelText('反馈类型'), { target: { value: 'ambiguous' } });
  fireEvent.change(screen.getByLabelText('反馈说明'), { target: { value: '缺少输入条件' } });
  fireEvent.click(screen.getByRole('button', { name: '提交反馈' }));
  expect(await screen.findByText('已记录反馈，题目已标记为待复核。')).toBeTruthy();
  const [path, request] = live.request.mock.calls.at(-1)!;
  expect(path).toBe('/v1/packs/published/feedback');
  expect(JSON.parse(request.body)).toEqual({ slot: 'practice_1', category: 'ambiguous', comment: '缺少输入条件' });
});

test('the relay keeps ticking when a page slide delivers hidden and visible together', async () => {
  const original = window.IntersectionObserver;
  let reportVisibility!: (values: boolean[]) => void;
  Object.defineProperty(window, 'IntersectionObserver', { configurable: true, value: class {
    constructor(private callback: IntersectionObserverCallback) {}
    observe(target: Element) {
      if (target.id !== 'relay-mesh') return;
      reportVisibility = values => this.callback(values.map(isIntersecting =>
        ({ target, isIntersecting } as IntersectionObserverEntry)), this as unknown as IntersectionObserver);
    }
    disconnect() {}
  } });
  try {
    openApp();
    await openNode();
    const relay = within(await screen.findByRole('region', { name: '出题协作图' }));
    reportVisibility([false, true]);
    const timeline = relay.getByRole('slider') as HTMLInputElement;
    const start = timeline.valueAsNumber;
    fireEvent.click(relay.getByRole('button', { name: '播放消息' }));
    await waitFor(() => expect(timeline.valueAsNumber).toBeGreaterThan(start));
  } finally {
    if (original) Object.defineProperty(window, 'IntersectionObserver', { configurable: true, value: original });
    else Reflect.deleteProperty(window, 'IntersectionObserver');
  }
});

test('generation opens the ten-role relay for this revision; icon controls, seeking and version changes stay local', async () => {
  openApp();
  await openNode();
  const relay = within(await screen.findByRole('region', { name: '出题协作图' }));
  expect(screen.queryByText('Python 入门 / 路线 v2')).toBeNull();
  expect(relay.queryByRole('heading', { name: '题包协作' })).toBeNull();
  expect(relay.getAllByRole('button', { pressed: false })).toHaveLength(10);
  expect(relay.queryByRole('button', { name: '复位' })).toBeNull();
  expect(relay.queryByText('示例回放')).toBeNull();
  const play = relay.getByRole('button', { name: '播放消息' });
  expect(play.textContent).toBe('');
  fireEvent.click(play);
  expect(relay.getByRole('button', { name: '暂停消息' }).dataset.playing).toBe('true');
  fireEvent.click(play);
  const slider = relay.getByRole('slider', { name: '消息时间轴' });
  fireEvent.keyDown(slider, { key: 'End' });
  const history = within(relay.getByRole('list', { name: '已发消息' }));
  expect(history.getAllByRole('listitem')).toHaveLength(3);
  expect(history.getByRole('listitem', { current: 'step' }).textContent).toBe('发布题包');
  expect(within(relay.getByRole('list', { name: '十个角色' })).getByRole('listitem', { current: true }).textContent).toBe('发布');
  fireEvent.click(relay.getByRole('button', { name: '重播消息' }));
  expect(history.getAllByRole('listitem')).toHaveLength(1);
  fireEvent.change(screen.getByRole('combobox', { name: /题包版本/ }), { target: { value: 'draft' } });
  await screen.findByText('本版题包：需修订');
  const draft = within(screen.getByRole('region', { name: '出题协作图' }));
  fireEvent.keyDown(draft.getByRole('slider'), { key: 'End' });
  expect(within(draft.getByRole('list', { name: '已发消息' })).getByRole('listitem', { current: 'step' }).textContent).toBe('需修订');
  expect(draft.queryByText('发布题包')).toBeNull();
  expect(titles()).toEqual(['/v1/plans/route/question-bank', '/v1/packs/published/generation', '/v1/packs/draft/generation']);
});

test('empty, unknown and partial sandbox reports never invent a result or publication', () => {
  const base = { pack_id: 'pack', status: 'qualifying' as const, published_at: null, stages: [], qualifications: {} };
  expect(generationMessages(base, true)).toEqual([]);
  const pending = { ...base, stages: [{ role: 'blind' as const, started_at: pack.created_at, completed_at: null,
    status: 'blocked_unknown' as const, public_notes: [] }] };
  expect(generationMessages(pending, true).map(({ to, text }) => [to, text])).toEqual([['blind', '盲解：等待核对原回执。']]);
  const qualified = { ...base, qualifications: { pending: 3, passed: 1, error: 1 } };
  expect(generationMessages(qualified, true).map(({ action, text }) => [action, text])).toEqual([
    ['送交验证', '独立作答进入沙盘验证。'], ['验证回执', '已返回 2/5，通过 1。'],
  ]);
  expect(generationMessages(qualified, false)).toEqual([]);
});

test('changing learner discards an open directory and ignores its late response', async () => {
  let resolveDirectory!: (result: typeof nodes) => void;
  live.request.mockImplementationOnce(() => new Promise((resolve) => { resolveDirectory = resolve; }));
  const view = openApp();
  fireEvent.click(screen.getByRole('button', { name: 'Python 入门' }));
  live.state = { snapshot: { actor: { id: 'another' }, goals: [], plans: [], packs: [], gates: [] } };
  view.refresh();
  resolveDirectory(nodes);
  await waitFor(() => expect(screen.getByText('有了学习路线后，就能在这里按节点查看题目。')).toBeTruthy());
  expect(screen.queryByText('1. 循环')).toBeNull();
});

test('a new revision in review preserves the earlier published practice entry', async () => {
  live.request.mockResolvedValueOnce([{ ...nodes[0], title: '第 1 节：循环', packs: [
    { ...pack, id: 'next', revision: 3, predecessor_id: 'published', status: 'reviewing' }, pack, old,
  ] }]);
  openApp();
  fireEvent.click(screen.getByRole('button', { name: 'Python 入门' }));
  fireEvent.click(await screen.findByRole('button', { name: '第 1 节：循环' }));
  fireEvent.click(await screen.findByRole('button', { name: '已发布练习（第 2 版）' }));
  await screen.findByText('哪一行会先输出？');
  expect(titles()).toContain('/v1/packs/published/practice');
  expect(titles()).not.toContain('/v1/packs/next/practice');
});

test('an empty node follows its first pack, sandbox receipts and publication; scrubbing stays put until return to live', async () => {
  const pending = { ...pack, id: 'working', status: 'qualifying', kind: 'python_io', node_key: 'func' };
  let directory = nodes;
  let progress: any = { pack_id: pending.id, status: 'qualifying', stages: [], qualifications: { pending: 5 }, published_at: null };
  live.request.mockImplementation(async (path) => {
    if (path.endsWith('/question-bank')) return directory;
    if (path === '/v1/packs/working/generation') return progress;
    throw Error(`Unexpected request ${path}`);
  });
  live.mobile = true;
  const app = openApp();
  fireEvent.click(screen.getByRole('button', { name: 'Python 入门' }));
  fireEvent.click(await screen.findByRole('button', { name: '2. 函数' }));
  expect(live.close).toHaveBeenCalledWith(false, expect.any(Function));
  await screen.findByText('等待阶段消息');
  expect(screen.getByRole('button', { name: '等待生题' })).toBeTruthy();
  expect(screen.queryByRole('button', { name: '直播中' })).toBeNull();
  app.refresh(false);
  directory = [nodes[0], { ...nodes[1], packs: [pending] }];
  bankEvent('working');
  const history = () => within(screen.getByRole('list', { name: '已发消息' }));
  await waitFor(() => expect(history().getByRole('listitem', { current: 'step' }).textContent).toBe('送交验证'));
  progress = { ...progress, qualifications: { pending: 4, passed: 1 } };
  bankEvent('working');
  await screen.findByText('已返回 1/5，通过 1。');
  const slider = screen.getByRole('slider') as HTMLInputElement;
  fireEvent.keyDown(slider, { key: 'Home' });
  const pauseAt = slider.value;
  progress = { ...progress, qualifications: { pending: 3, passed: 2 } };
  bankEvent('working');
  await screen.findByText('已返回 2/5 · 通过 2');
  expect(slider.value).toBe(pauseAt);
  expect(history().queryAllByRole('listitem')).toHaveLength(0);
  fireEvent.click(screen.getByRole('button', { name: '返回直播' }));
  expect(screen.getByText('已返回 2/5，通过 2。')).toBeTruthy();
  progress = { ...progress, status: 'published', published_at: pack.created_at };
  bankEvent('working');
  await waitFor(() => expect(history().getByRole('listitem', { current: 'step' }).textContent).toBe('发布题包'));
  expect(screen.queryByRole('button', { name: '直播中' })).toBeNull();
  expect(screen.getByRole('button', { name: '重播消息' })).toBeTruthy();
  expect(titles().every((path) => /\/(?:generation|question-bank)$/.test(path))).toBe(true);
});

test('a direct node URL without a sidebar restores the report after reconnect and ignores other actors', async () => {
  const app = openApp('/c/new?bankPlan=route&bankRev=2&bankNode=loop', false);
  await screen.findByRole('region', { name: '题目生成过程' });
  const count = live.request.mock.calls.length;
  bankEvent('published', 'someone-else');
  expect(live.request).toHaveBeenCalledTimes(count);
  const retry = { ...pack, id: 'retry', revision: 3, status: 'reviewing', predecessor_id: pack.id };
  live.request.mockImplementation(async (path) => path.endsWith('/question-bank')
    ? [{ ...nodes[0], packs: [retry, pack, old] }] : { ...report, pack_id: 'retry', status: 'reviewing', published_at: null });
  bankEvent(null);
  await screen.findByRole('option', { name: '第 3 版 · 六审中' });
  await screen.findByRole('button', { name: '直播中' });
  live.state = { ...live.state, connection: '重连中' }; app.refresh();
  expect(screen.getByRole('button', { name: '正在重连' })).toBeTruthy();
  live.state = { snapshot: { actor: { id: 'other' }, plans: [], goals: [] } }; app.refresh();
  expect(screen.queryByRole('region', { name: '出题协作图' })).toBeNull();
});
