import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import type { ReactNode } from 'react';
import * as Ariakit from '@ariakit/react';
import { Button, DropdownPopup } from '@librechat/client';
import { Ellipsis } from 'lucide-react';
import type { components } from '@leornian/api-contracts';
import { DemoDialog, Notice } from './LearningUI';
import { LearningComposerFrame, LearningTaskPopover, LearningWelcome } from './LearningChrome';
import { nativeRequest, nativeStore } from './native-client.mjs';
import { composerDraftKey, continueNode, defaultMaterialScope, intakeKey, prepareLearning, readCourseModel, readIntake, sendPlanningTurn, sendTeachingTurn, setCourseModel } from './native-intake.mjs';
import { NativeConversationContent, NativeSourcePanel, NativeTaskList, selectedFocus, useNative } from './NativeLearning';
import { courseReplyRuns, useTeachingState, writeTeachingControl, type ReplyConnection } from './NativeTeaching';
import NodeTeachingWindow from './NodeTeachingWindow';
import { BaselinePanelContent, baselinePanelTitles } from './BaselinePanels';
import { useBaselineAttachments } from './BaselineAttachments';
import { animateComposerArrival, observeMessageEntrances } from './baseline-motion';
import { beginPlanning } from './learning-routes.mjs';
import { bankTarget } from './question-bank-data';
import BaselineRagProgress from './BaselineRagProgress';
import './baseline-learning.css';
export { BaselineRoutes } from './BaselineRoutes';
export { BaselineQuestionBank, useQuestionBankPane } from './BaselineQuestionBank';
export { BaselineMaterials, BaselinePreferences, BaselineEnvironmentSettings } from './BaselinePanels';

export function BaselineConversationContent({ conversationId, children }: {
  conversationId?: string; children: ReactNode;
}) {
  const location = useLocation(), state = useNative();
  const contentRef = useRef<HTMLDivElement>(null);
  const entrances = useRef({ conversationId, seen: new Set<string>() });
  const focus = state.snapshot?.teaching_sessions?.find((item) => item.conversation_id === conversationId)?.focus;
  useLayoutEffect(() => {
    const pane = contentRef.current?.closest<HTMLElement>('[data-chat-pane]');
    const composer = pane?.querySelector<HTMLElement>('.demo-composer');
    if (!pane || !composer) return;
    // Reserve scroll space for the floating composer, including textarea resizes.
    const measure = () => pane.style.setProperty('--baseline-composer-height', `${composer.offsetHeight}px`);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(composer);
    return () => {
      observer.disconnect();
      pane.style.removeProperty('--baseline-composer-height');
    };
  }, [conversationId, focus?.node_key]);
  useLayoutEffect(() => {
    if (!contentRef.current) return;
    if (entrances.current.conversationId !== conversationId) {
      entrances.current = { conversationId, seen: new Set<string>() };
    }
    return observeMessageEntrances(contentRef.current, entrances.current.seen);
  }, [conversationId, focus?.node_key]);
  return <div key={`${conversationId}:${focus?.node_key ?? ''}`}
    ref={contentRef} data-baseline-conversation
    className={`flex min-h-0 flex-1 flex-col ${location.state?.learningNodeArrival ? 'baseline-node-arrival' : ''}`}>
    <NativeConversationContent conversationId={conversationId}>{children}</NativeConversationContent>
    <BaselineRagProgress key={conversationId} conversationId={conversationId} />
  </div>;
}

type Snapshot = components['schemas']['Snapshot'];
type TeachingFocus = components['schemas']['TeachingFocus'];
type PendingWrite = ReturnType<typeof nativeStore.getSnapshot>['pending'][number];
type LocalCourseMessage = {
  id: string; draftKey: string; text: string; previousTurns: ReadonlySet<string>; turnId?: string; stopped?: boolean;
};
const gallery = 'http://127.0.0.1:5182/__preview/artifacts';
const submissionGrace = 6000;
const readOnline = () => globalThis.navigator?.onLine !== false;
function subscribeOnline(notify: () => void) {
  window.addEventListener('online', notify);
  window.addEventListener('offline', notify);
  return () => {
    window.removeEventListener('online', notify);
    window.removeEventListener('offline', notify);
  };
}
function isCourseTurn(path: string) {
  return /^\/v1\/conversations\/[^/]+\/(turns|plan-requests)$/.test(path);
}
function connectionError(problem: unknown) {
  const error = problem as { name?: string; status?: number; code?: string } | null;
  return error?.name === 'TypeError' || error?.name === 'AbortError' || error?.name === 'TimeoutError'
    || (error?.code === 'request_failed' && [502, 503, 504].includes(error.status ?? 0));
}

function writeGraceRemaining(deadline: { current: number }) {
  deadline.current ||= Date.now() + submissionGrace;
  return Math.max(0, deadline.current - Date.now());
}

function waitForCourseConnection(signal: AbortSignal) {
  signal.throwIfAborted();
  const connected = () => readOnline() && nativeStore.getSnapshot().connection === '已连接';
  if (connected()) return Promise.resolve();
  return new Promise<void>((resolve, reject) => {
    const check = () => { if (connected()) { cleanup(); resolve(); } };
    const cancel = () => { cleanup(); reject(signal.reason); };
    const unsubscribe = nativeStore.subscribe(check);
    const cleanup = () => {
      unsubscribe();
      window.removeEventListener('online', check);
      signal.removeEventListener('abort', cancel);
    };
    window.addEventListener('online', check);
    signal.addEventListener('abort', cancel, { once: true });
    check();
  });
}

async function readCourseReceipt(key: string, signal: AbortSignal) {
  for (;;) {
    signal.throwIfAborted();
    try { return await nativeStore.reconcile(key, signal); }
    catch (problem) {
      signal.throwIfAborted();
      if (!connectionError(problem) && (problem as { status?: number }).status !== 404) throw problem;
      await new Promise(resolve => setTimeout(resolve, 650));
    }
  }
}

export function BaselineStart() {
  return <LearningWelcome />;
}

export function BaselineViewTitle({ children }: { children: ReactNode }) {
  const bank = bankTarget(useLocation().search);
  return <span className="truncate text-sm font-medium" aria-label={bank ? '当前题库' : '当前学习'}>{bank ? '题库' : children}</span>;
}

export function useCourseComposer(conversationId?: string, modelHint = '请在学习菜单中配置自己的模型', recoverConversation = false) {
  const state = useNative(), snapshot = state.snapshot as Snapshot | null, navigate = useNavigate();
  const isNew = !conversationId || conversationId === 'new';
  const teaching = useTeachingState(isNew ? undefined : conversationId);
  const pageLocation = useLocation();
  const pageKey = useRef(pageLocation.key);
  pageKey.current = pageLocation.key;
  const goalId = snapshot?.conversations.find((item) => item.id === conversationId)?.goal_id;
  const plan = snapshot?.plans.find((item) => item.goal_id === goalId);
  const params = new URLSearchParams(pageLocation.search);
  const planning = !plan?.active || params.get('stage') === 'planning';
  const session = snapshot?.teaching_sessions?.find((item) => item.conversation_id === conversationId) ?? teaching.session;
  const node = !isNew && !planning && session?.focus.kind === 'node' ? session.focus : null;
  const nodeMatches = (!params.get('node') || params.get('node') === node?.node_key) &&
    (!node || plan?.id === node.plan_id && plan?.active?.revision === node.expected_plan_revision);
  const [draft, setDraft] = useState({ key: '', value: '' }), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const actorId = snapshot?.actor.id;
  const [availability, setAvailability] = useState<{ actorId?: string; ready: boolean; role?: string; profile_id?: string; model_id?: string }>();
  const modelRole = planning ? 'planner.v1' : 'tutor.v1';
  const [catalogRevision, refreshModels] = useState(0);
  const ready = availability?.actorId === actorId && availability?.ready === true;
  const [progress, setProgress] = useState('');
  const key = actorId ? composerDraftKey(actorId, isNew ? 'new' : conversationId, node) : '';
  const text = draft.key === key ? draft.value : '';
  const setText = (value: string) => setDraft({ key, value });
  const attachments = useBaselineAttachments(isNew ? null : conversationId!, text, !recoverConversation);
  const sending = useRef(false);
  const sendTransport = useRef<AbortController | null>(null);
  const writeDeadline = useRef(0);
  const [localMessage, setLocalMessage] = useState<LocalCourseMessage | null>(null);
  const online = useSyncExternalStore(subscribeOnline, readOnline);
  const [stoppedWrite, setStoppedWrite] = useState('');
  const [leftInHistory, setLeftInHistory] = useState(() => new Set<string>());
  const [stoppedRun, setStoppedRun] = useState('');
  const [lostRead, setLostRead] = useState('');
  const [resumeIntake, setResumeIntake] = useState<{ key: string; text: string } | null>(null);
  const receiptRead = useRef<AbortController | null>(null);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const location = useRef(key);
  location.current = key;
  useLayoutEffect(() => {
    if (isNew || !pageLocation.state?.composerOrigin || !surfaceRef.current) return;
    const animation = animateComposerArrival(surfaceRef.current, pageLocation.state.composerOrigin);
    return () => animation?.cancel();
  }, [isNew, conversationId, pageLocation.key]);
  useEffect(() => {
    location.current = key;
    const saved = !recoverConversation && isNew ? readIntake(sessionStorage, actorId) : null;
    const recovered = saved?.attachment_draft && saved.text === '新学习计划' ? '' : saved?.text;
    setDraft({ key, value: key ? sessionStorage.getItem(key) ?? recovered ?? '' : '' });
    setError(key ? sessionStorage.getItem(`${key}:notice`) ?? '' : '');
    return () => {
      if (location.current !== key) return;
      location.current = '';
      sendTransport.current?.abort();
    };
  }, [key, isNew, actorId, recoverConversation]);
  useEffect(() => {
    const notice = state.composerNotice;
    if (!notice || notice.conversationId !== conversationId || (notice.draftKey && notice.draftKey !== key)) return;
    setError(notice.error);
    if (notice.error) {
      setDraft({ key, value: notice.text });
      try { if (key) sessionStorage.setItem(key, notice.text); } catch {}
    } else setDraft((value) => value.key === key && value.value.trim() === notice.text
      ? { key, value: '' } : value);
  }, [state.composerNotice, conversationId, key]);
  useEffect(() => {
    let current = true;
    void nativeRequest(recoverConversation ? `/v1/tutor/availability?role=${modelRole}` : '/v1/tutor/availability').then((value) => {
      if (current) setAvailability({ actorId, role: modelRole, ready: value.ready, profile_id: value.profile_id, model_id: value.model_id });
    }).catch((problem) => {
      if (current && (!recoverConversation || !connectionError(problem))) setAvailability({ actorId, ready: false });
    });
    return () => { current = false; };
  }, [actorId, state.epoch, recoverConversation, modelRole, catalogRevision]);
  const autoPath = `/v2/conversations/${conversationId}/teaching-session/continue`;
  const intake = recoverConversation && isNew && actorId ? readIntake(sessionStorage, actorId) : null;
  const inScope = (item: PendingWrite, intakeConversation = intake?.conversation_id) => {
    const scope = isNew ? intakeConversation : conversationId;
    return (isNew && item.path === '/v1/goals') || Boolean(scope && item.path.includes(`/conversations/${scope}/`));
  };
  const isReplyWrite = (item: PendingWrite) => isCourseTurn(item.path) || item.path === autoPath ||
    (item.path === '/v1/goals' && !intake?.attachment_draft);
  const pending = state.pending.filter((item) => inScope(item));
  const original = recoverConversation ? pending.findLast((item) => item.status === 'unknown' &&
    item.lookup && isReplyWrite(item) && !leftInHistory.has(item.key)) : undefined;
  const waitingToRead = original && original.key !== stoppedWrite ? original : undefined;
  const disconnected = recoverConversation && (!online || state.connection === '重连中');
  const replyRuns = recoverConversation && !isNew ? courseReplyRuns(snapshot, conversationId) : [];
  const liveRun = replyRuns.find(run => run.status === 'queued' || run.status === 'running');
  const unknownRun = !liveRun ? replyRuns.find(run => run.status === 'blocked_unknown') : undefined;
  const runWaitStopped = Boolean(liveRun && liveRun.id === stoppedRun);
  const replyConnection: ReplyConnection | undefined = runWaitStopped ? 'connection_lost'
    : disconnected && liveRun ? 'reconnecting' : undefined;
  const canRead = online && state.connection === '已连接';
  const local = localMessage?.draftKey === key ? localMessage : null;
  const receiptExpired = Boolean((original && original.key === stoppedWrite) || (lostRead && lostRead === key));
  const waitingForSnapshot = Boolean(local?.turnId && !snapshot?.turns.find(page =>
    page.conversation_id === conversationId)?.turns.some(turn => turn.id === local.turnId));
  const awaitingSnapshot = waitingForSnapshot && !local?.stopped;
  const localWaiting = Boolean(local && !local.turnId && !local.stopped &&
    (busy || waitingToRead || resumeIntake || !receiptExpired));
  const localTurn = local ? { ...local, reconnecting: disconnected && awaitingSnapshot,
    phase: local.stopped ? 'stopped' as const : local.turnId ? 'accepted' as const
      : localWaiting ? 'waiting' as const : 'connection_lost' as const } : null;
  const localReceipt = Boolean(local && !local.turnId && waitingToRead &&
    (waitingToRead.path === '/v1/goals' || isCourseTurn(waitingToRead.path)));
  const submissionStatus: 'checking' | 'reconnecting' | 'unconfirmed' | undefined =
    waitingToRead ? (canRead ? 'checking' : 'reconnecting')
      : original || (lostRead && lostRead === key) ? 'unconfirmed'
        : disconnected && !liveRun ? 'reconnecting' : undefined;
  const connectionInterrupted = Boolean(replyConnection || submissionStatus);
  const unresolved = pending.some((item) => item.path !== autoPath && !(recoverConversation &&
    item.status === 'unknown' && (leftInHistory.has(item.key) || item.key === stoppedWrite)));
  const confirmedSubmission = (entry: PendingWrite, receipt: { job_id?: string; turn_id?: string }, continueIntake = false) => {
    if (nativeStore.getSnapshot().snapshot?.actor.id !== actorId) return;
    if (location.current === key) { setError(''); setLostRead(''); }
    const { job_id: goalJob, turn_id: turnId } = receipt;
    if (entry.path === '/v1/goals' && isNew && actorId && goalJob) {
      const saved = readIntake(sessionStorage, actorId);
      if (saved?.request_key === entry.key) {
        sessionStorage.setItem(intakeKey(actorId), JSON.stringify({ ...saved, job_id: goalJob }));
        if (continueIntake && location.current === key && localWaiting && local?.text === saved.text) {
          setLostRead(key);
          setResumeIntake({ key, text: saved.text });
        }
      }
    }
    if (!actorId || !isCourseTurn(entry.path) || !('text' in entry.body) || typeof entry.body.text !== 'string') return;
    const sentConversation = entry.path.split('/')[3];
    const focus = entry.path.endsWith('/turns') && 'focus' in entry.body ? entry.body.focus as TeachingFocus : null;
    const sentKey = composerDraftKey(actorId, sentConversation, focus);
    const sentText = entry.body.text;
    if (turnId) setLocalMessage(current => current && current.draftKey === key && current.text === sentText
      ? { ...current, turnId } : current);
    if (sessionStorage.getItem(sentKey)?.trim() === sentText) sessionStorage.removeItem(sentKey);
    if (location.current === sentKey) setDraft((value) =>
      value.key === sentKey && value.value.trim() === sentText ? { key: sentKey, value: '' } : value);
    if (isNew && location.current === key && readIntake(sessionStorage, actorId)?.discussion_key === entry.key) {
      setCourseModel(sessionStorage, actorId, 'new', null);
      sessionStorage.removeItem(intakeKey(actorId));
      if (sessionStorage.getItem(key)?.trim() === sentText) sessionStorage.removeItem(key);
      navigate(`/c/${sentConversation}?stage=planning`);
    }
  };
  const confirmRef = useRef(confirmedSubmission);
  confirmRef.current = confirmedSubmission;
  const liveRunId = liveRun?.id;
  useEffect(() => {
    const transport = sendTransport.current;
    if (!disconnected || !busy || !transport) return;
    const timer = window.setTimeout(() => transport.abort(new DOMException('连接等待超时', 'TimeoutError')),
      writeGraceRemaining(writeDeadline));
    return () => window.clearTimeout(timer);
  }, [disconnected, busy]);
  useEffect(() => {
    if (!waitingToRead) return;
    const timer = window.setTimeout(() => {
      receiptRead.current?.abort();
      setStoppedWrite(waitingToRead.key);
    }, localReceipt ? writeGraceRemaining(writeDeadline) : submissionGrace);
    return () => window.clearTimeout(timer);
  }, [waitingToRead, localReceipt]);
  useEffect(() => {
    if (!waitingToRead || !canRead) return;
    const controller = new AbortController();
    receiptRead.current = controller;
    void readCourseReceipt(waitingToRead.key, controller.signal).then((receipt) => {
      if (nativeStore.getSnapshot().snapshot?.actor.id === actorId) {
        confirmRef.current(waitingToRead, receipt, true);
      }
    }).catch(() => {
      if (!controller.signal.aborted && readOnline() && nativeStore.getSnapshot().connection === '已连接') {
        setStoppedWrite(waitingToRead.key);
      }
    });
    return () => {
      controller.abort();
      if (receiptRead.current === controller) receiptRead.current = null;
    };
  }, [waitingToRead, canRead, actorId]);
  const blocked = !snapshot || busy || attachments.uploading || attachments.pending || unresolved ||
    (!isNew && (!nodeMatches || !teaching.ready));
  const runBlocksAction = Boolean(teaching.active && !teaching.automaticActive &&
    !(runWaitStopped && teaching.active.id === liveRun?.id));
  const sendBlocked = blocked || Boolean(waitingToRead || awaitingSnapshot || (liveRun && !runWaitStopped)) || (runBlocksAction && !unknownRun);
  const canSend = !disconnected || (online && (original?.key === stoppedWrite || runWaitStopped || lostRead === key)) ||
    (recoverConversation && !liveRun && !unknownRun && !original && !receiptExpired);
  const submit = async (value = text, selectedPassage: components['schemas']['MaterialRef'] | null = null,
    resumedIntake = false) => {
    if (location.current !== key || sending.current || sendBlocked || !canSend || !value.trim() || (!isNew && !ready)) return;
    if (resumedIntake && (!intake?.job_id || original)) return;
    const originalKey = key, input = value.trim();
    const firstModel = isNew && recoverConversation ? readCourseModel(sessionStorage, actorId, 'new') : null;
    if (recoverConversation && isNew && (input.length < 3 || input.length > 1200)) {
      setError('请填写 3–1200 字的学习目标。');
      return;
    }
    const submittedDraft = recoverConversation && text.trim() === input ? text : null;
    if (recoverConversation && !resumedIntake) {
      writeDeadline.current = 0;
      setLocalMessage({ id: crypto.randomUUID(), draftKey: key, text: input,
        previousTurns: new Set(snapshot?.turns.find(page => page.conversation_id === conversationId)?.turns.map(turn => turn.id)) });
    }
    const bounds = isNew ? surfaceRef.current?.getBoundingClientRect() : null;
    const composerOrigin = bounds
      ? { left: bounds.left, top: bounds.top, width: bounds.width, height: bounds.height } : null;
    const transport = recoverConversation ? new AbortController() : null;
    sendTransport.current = transport;
    const signal = transport && resumedIntake
      ? AbortSignal.any([transport.signal, AbortSignal.timeout(writeGraceRemaining(writeDeadline))]) : transport?.signal;
    const store = signal ? { ...nativeStore, write: (path: string, body: object, options?: Parameters<typeof nativeStore.write>[2]) =>
      nativeStore.write(path, body, { ...options, signal }) } : nativeStore;
    const request: typeof nativeRequest = signal
      ? (path, init) => nativeRequest(path, { ...init, signal }) : nativeRequest;
    sending.current = true; setBusy(true); setError(''); setLostRead(''); setResumeIntake(null); setProgress('正在创建学习计划…');
    try {
      if (submittedDraft !== null) {
        sessionStorage.removeItem(originalKey);
        setText('');
      }
      if (signal && (!readOnline() || nativeStore.getSnapshot().connection === '重连中')) await waitForCourseConnection(signal);
      if (original && original.key === stoppedWrite) {
        const sent = original.path === '/v1/goals' ? intake?.text
          : 'text' in original.body ? original.body.text : undefined;
        if (sent === input) {
          setStoppedWrite('');
          const receipt = await nativeStore.retryWrite(original.key, signal);
          if (!receipt) { setLocalMessage(null); return; }
          confirmedSubmission(original, receipt);
          if (original.path !== '/v1/goals') return;
        } else if (original.path !== '/v1/goals' && !isNew) {
          setLeftInHistory((previous) => new Set([...previous, original.key]));
        }
      }
      const priorRun = unknownRun ?? (runWaitStopped ? liveRun : undefined);
      if (priorRun) {
        const previous = snapshot?.turns.find((page) => page.conversation_id === conversationId)?.turns
          .find((turn) => turn.id === priorRun.turn_id);
        if (previous?.user_text === input && !previous.teaching_intent_id) {
          await nativeStore.refresh();
          setLocalMessage(null);
          if (unknownRun) {
            if (location.current === originalKey) {
              if (submittedDraft !== null) change(submittedDraft);
              setError('这条消息已提交，请查看原回复。');
            }
          } else {
            setStoppedRun('');
            if (location.current === originalKey) change('');
          }
          return;
        }
        if (!priorRun.cancel_requested) {
          await request(`/v1/runs/${priorRun.id}/cancel`, { method: 'POST' });
          await nativeStore.refresh();
        }
      }
      if (isNew) {
        const original = readIntake(sessionStorage, actorId);
        const result = await prepareLearning(input, {
          store, request, storage: sessionStorage,
          preservePreviousDraft: !recoverConversation,
          materialScope: original && (original.text === input || original.discussion_dispatched || original.attachment_draft)
            ? original.material_scope ?? null : defaultMaterialScope,
        });
        if (!('conversation' in result)) {
          setLocalMessage(null);
          setError(recoverConversation ? '目标已接收，仍在准备。' : '目标已接收，仍在准备。可再次发送以只读查询原任务。');
          return;
        }
        if (location.current !== originalKey || nativeStore.getSnapshot().snapshot?.actor.id !== actorId) return;
        const conversation = result.conversation!;
        const nextKey = `leornian.native.composer:${actorId}:${conversation.id}`;
        if (recoverConversation && !original?.discussion_dispatched) {
          setCourseModel(sessionStorage, actorId, conversation.id, firstModel);
        }
        if (!recoverConversation || !ready) sessionStorage.setItem(nextKey, input);
        if (ready) {
          await beginPlanning(conversation, input, {
            store, request, storage: sessionStorage, signal,
          });
          setCourseModel(sessionStorage, actorId, 'new', null);
          sessionStorage.removeItem(nextKey);
          sessionStorage.removeItem(intakeKey(actorId));
          sessionStorage.removeItem(originalKey);
          if (location.current === originalKey) navigate(`/c/${conversation.id}?stage=planning`, { state: { composerOrigin } });
        } else {
          setCourseModel(sessionStorage, actorId, 'new', null);
          sessionStorage.setItem(`${nextKey}:notice`, '学习目标已保存。配置模型后可在这里继续讨论学习路线。');
          sessionStorage.removeItem(intakeKey(actorId));
          sessionStorage.removeItem(originalKey);
          if (location.current === originalKey) navigate(`/c/${conversation.id}`, { state: { composerOrigin } });
        }
      } else {
        let receipt: components['schemas']['TurnAccepted'];
        if (planning) {
          receipt = await sendPlanningTurn(store, conversationId, input);
          if (readIntake(sessionStorage, actorId)?.conversation_id === conversationId) {
            sessionStorage.removeItem(intakeKey(actorId));
          }
        } else {
          const current = priorRun ? nativeStore.getSnapshot() : state;
          const latestSession = current.snapshot?.teaching_sessions?.find((item) => item.conversation_id === conversationId) ?? session;
          receipt = await sendTeachingTurn(store, conversationId, input,
            latestSession?.focus ?? selectedFocus(snapshot, conversationId), latestSession, selectedPassage);
        }
        if (recoverConversation) setLocalMessage(current => current?.draftKey === originalKey
          ? { ...current, turnId: receipt.turn_id } : current);
        sessionStorage.removeItem(originalKey);
        sessionStorage.removeItem(`${originalKey}:notice`);
        if (location.current === originalKey) setText('');
      }
    } catch (problem) {
      if (location.current === originalKey) {
        const saved = recoverConversation && isNew && actorId ? readIntake(sessionStorage, actorId) : null;
        const unconfirmed = recoverConversation && nativeStore.getSnapshot().pending.findLast((item) =>
          item.status === 'unknown' && isReplyWrite(item) && inScope(item, saved?.conversation_id) && !leftInHistory.has(item.key) &&
          (item.path === '/v1/goals' ? item.key === saved?.request_key : 'text' in item.body && item.body.text === input));
        if (recoverConversation && (unconfirmed || connectionError(problem))) {
          if (unconfirmed) {
            if (signal?.aborted) setStoppedWrite(unconfirmed.key);
          } else {
            setLostRead(originalKey);
            if (!signal?.aborted && !resumedIntake && saved?.job_id && !saved.attachment_draft && saved.text === input) {
              writeGraceRemaining(writeDeadline);
              setResumeIntake({ key: originalKey, text: input });
            }
          }
        } else {
          setLocalMessage(null);
          if (submittedDraft !== null || resumedIntake) change(submittedDraft ?? input);
          setError((problem as Error).message);
        }
      }
    }
    finally { sending.current = false; sendTransport.current = null; setBusy(false); }
  };
  const submitRef = useRef(submit);
  submitRef.current = submit;
  useEffect(() => {
    if (!resumeIntake) return;
    const timer = window.setTimeout(() => setResumeIntake(null), writeGraceRemaining(writeDeadline));
    return () => window.clearTimeout(timer);
  }, [resumeIntake]);
  useEffect(() => {
    if (resumeIntake?.key !== key || !canRead || sendBlocked || sending.current) return;
    setResumeIntake(null);
    if (local?.text === resumeIntake.text && !local.stopped) void submitRef.current(resumeIntake.text, null, true);
  }, [resumeIntake, key, canRead, sendBlocked, local]);
  const status = connectionInterrupted || localWaiting ? '' : attachments.uploading ? '正在上传资料…' : busy ? isNew ? progress : '正在提交…' : isNew ? ready ? '' : '先保存目标，再配置自己的模型'
    : ready ? '' : modelHint;
  const handoff = session?.node_window;
  const nodeKey = node && session && handoff ? `${key}:${session.revision}:${handoff.after_turn_id ?? 'opening'}` : '';
  const expired = async () => {
    if (!session || !conversationId) return;
    try { await continueNode(nativeStore, conversationId, session); }
    catch (problem) {
      if ((problem as { status?: number }).status === 409) { await nativeStore.refresh(); return; }
      if (location.current === key && (!recoverConversation || !connectionError(problem))) setError((problem as Error).message);
    }
  };
  const eligible = Boolean(nodeKey && nodeMatches && ready && draft.key === key && !text && !busy && !unresolved &&
    !attachments.uploading && !attachments.pending && !state.reader && !state.error && state.connection === '已连接' && !connectionInterrupted &&
    !state.pending.some((item) => item.path === autoPath) && !teaching.active && !teaching.teaching?.error &&
    !state.live?.[conversationId!]?.streaming && session?.mode === 'guided' && !session.paused && !session.active_branch_id &&
    (handoff?.next_step === 'opening' || handoff?.next_step === 'can_continue'));
  const ended = snapshot?.conversations.find((item) => item.id === conversationId)?.ended_nodes?.some((item) =>
    item.plan_id === node?.plan_id && item.plan_revision === node.expected_plan_revision && item.node_key === node.node_key);
  const finish = async () => {
    if (!node || !session || !conversationId || !handoff?.after_turn_id || blocked || runBlocksAction) return;
    const originalPage = pageKey.current;
    setBusy(true); setError('');
    try {
      const next = await writeTeachingControl(conversationId, session, {
        action: 'finish_node', focus: node, after_turn_id: handoff.after_turn_id,
      });
      if (pageKey.current === originalPage && nativeStore.getSnapshot().snapshot?.actor.id === actorId &&
        next.focus.node_key !== node.node_key)
        navigate(`/c/${conversationId}?node=${encodeURIComponent(next.focus.node_key)}`, { state: { learningNodeArrival: true } });
    } catch (problem) { if (location.current === key) setError((problem as Error).message); }
    finally { setBusy(false); }
  };
  const change = (value: string) => {
    if (!key || location.current !== key) return;
    setText(value);
    try { if (key) sessionStorage.setItem(key, value); }
    catch { setError('草稿暂时只保存在当前页面，浏览器存储不可用。'); }
  };
  const stopWaiting = localWaiting || awaitingSnapshot || replyConnection === 'reconnecting' ? () => {
    if (replyConnection === 'reconnecting' && liveRunId) setStoppedRun(liveRunId);
    if (!localWaiting && !awaitingSnapshot) return;
    sendTransport.current?.abort();
    receiptRead.current?.abort();
    if (original) setStoppedWrite(original.key);
    setResumeIntake(null);
    setLocalMessage(current => current?.draftKey === key ? { ...current, stopped: true } : current);
  } : undefined;
  return {
    key, value: localWaiting ? '' : text, change, submit, attachments, surfaceRef, status, isNew, ready,
    assignedModel: availability?.actorId === actorId && availability?.role === modelRole &&
      availability?.profile_id && availability.model_id
      ? { profile_id: availability.profile_id, model_id: availability.model_id } : null,
    refreshModels,
    placeholder: isNew ? '我想学习……' : planning ? '讨论学习目标、基础和路线安排……' : '围绕当前节点提问……',
    maxLength: isNew ? 1200 : 4000, disabled: busy || localWaiting || attachments.uploading || !snapshot,
    sendDisabled: sendBlocked || !canSend || (!isNew && !ready),
    liveRun,
    pacing: nodeKey ? { identity: nodeKey, after: handoff!.after_turn_id, enabled: eligible, onExpire: expired } : null,
    finishLabel: nodeMatches && node && handoff?.next_step === 'wrap_up' && !session?.active_branch_id && !ended
      ? plan?.active?.document.nodes.at(-1)?.key === node.node_key ? '结束本节' : '结束本节，进入下一节' : '',
    finishDisabled: blocked || runBlocksAction || !!text, finish,
    ended: !!(nodeMatches && node && ended && handoff?.next_step === 'wrap_up'),
    connectionInterrupted, replyConnection, localTurn, stopWaiting,
    submissionStatus: localTurn && (localTurn.phase !== 'accepted' || waitingForSnapshot) ? undefined : submissionStatus,
    notices: [
      unresolved && !recoverConversation && '原提交尚待核对。请在后台任务中读取原回执。',
      !connectionInterrupted && teaching.teaching?.error && '教学状态暂未同步，请重新读取当前学习；草稿保留。',
      !connectionInterrupted && error,
    ].filter((v): v is string => !!v),
  };
}

export function BaselineComposer({ conversationId }: { conversationId?: string }) {
  const c = useCourseComposer(conversationId);
  return <LearningComposerFrame value={c.value} onChange={c.change} onSubmit={() => void c.submit()}
    onAttachment={c.attachments.open} attachments={c.attachments.content} surfaceRef={c.surfaceRef}
    placeholder={c.placeholder} label="学习目标或问题" sendLabel="发送给 Tutor"
    status={c.pacing ? <>{c.status}<NodeTeachingWindow key={c.key} {...c.pacing} draft={c.value} /></> : c.status}
    maxLength={c.maxLength} disabled={c.disabled} sendDisabled={c.sendDisabled}>
    {c.finishLabel && <button type="button" className="baseline-finish-node" disabled={c.finishDisabled}
      onClick={() => void c.finish()}>{c.finishLabel}</button>}
    {c.ended && <p className="demo-muted">本节已结束，仍可继续提问。</p>}
    {c.notices.map((notice) => <Notice key={notice}>{notice}</Notice>)}
  </LearningComposerFrame>;
}

export function BaselineTasks(_props: Record<string, unknown>) {
  return <LearningTaskPopover><NativeTaskList /></LearningTaskPopover>;
}

export function BaselineSourcePanel(props: Parameters<typeof NativeSourcePanel>[0]) {
  return <NativeSourcePanel {...props} baseline />;
}

export function BaselineLearningMenu({ className = '' }: { className?: string; [key: string]: unknown }) {
  const [open, setOpen] = useState(false), [dialog, setDialog] = useState('');
  const id = useRef(`baseline-menu-${crypto.randomUUID()}`).current;
  const items = [['route', '查看当前路线'], ['records', '学习记录'], ['reviews', '到期复习'],
    ['materials', '教材与更新'], ['preferences', '学习方式与提醒'], ['models', '我的模型配置'],
    ['environment', '本机执行环境']]
    .map(([value, label]) => ({ id: value, label, onClick: () => { setOpen(false); setDialog(value); } }));
  items.push({ id: 'gallery', label: '学习工件一览', onClick: () => {
    setOpen(false); window.open(gallery, '_blank', 'noopener,noreferrer');
  } });
  return <>
    <DropdownPopup portal menuId={id} focusLoop unmountOnHide isOpen={open} setIsOpen={setOpen} items={items}
      trigger={<Ariakit.MenuButton aria-label="当前学习菜单"
        render={<Button size="icon" variant="header-action" className={`relative size-9 shrink-0 ${className}`} />}>
        <Ellipsis size={20} /></Ariakit.MenuButton>} />
    <DemoDialog open={Boolean(dialog)} onClose={() => setDialog('')} title={baselinePanelTitles[dialog] ?? '当前学习'}>
      <BaselinePanelContent panel={dialog} onClose={() => setDialog('')} />
    </DemoDialog>
  </>;
}
