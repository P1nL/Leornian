import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import NodeTeachingWindow, { NODE_WINDOW_MS } from './NodeTeachingWindow';

function surface(onExpire: () => void, enabled = true, identity = 'first', after: string | null = null, draft?: string) {
  return <main data-chat-pane><button>正文</button><section data-artifact-id="exercise"><textarea aria-label="练习草稿" /></section>
    <div className="demo-composer-surface"><textarea aria-label="教学输入" /><button>工具</button><NodeTeachingWindow
      identity={identity} enabled={enabled} after={after} onExpire={onExpire} draft={draft} /></div></main>;
}
const tick = async (time: number) => { await act(async () => { vi.advanceTimersByTime(time); }); };
const focus = (element: HTMLElement) => act(() => { element.focus(); });
const blur = async (element: HTMLElement) => { await act(async () => { element.blur(); }); };

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'performance'] });
  vi.spyOn(document, 'hasFocus').mockReturnValue(true);
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

test('hover keeps progress while moving between controls and resumes with only the remaining time', async () => {
  const expire = vi.fn();
  render(surface(expire));
  const editor = screen.getByLabelText('教学输入'), frame = editor.parentElement!;
  const line = frame.querySelector('svg')!;
  await tick(2500);
  fireEvent.pointerEnter(frame);
  fireEvent.pointerLeave(editor);
  fireEvent.pointerEnter(screen.getByRole('button', { name: '工具' }));
  await tick(NODE_WINDOW_MS * 2);
  expect(line.dataset.countdownActive).toBe('true');
  expect(expire).not.toHaveBeenCalled();
  fireEvent.pointerLeave(frame);
  await tick(NODE_WINDOW_MS - 2501);
  expect(expire).not.toHaveBeenCalled();
  await tick(1);
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).toHaveBeenCalledOnce();
  expect(line.dataset.countdownActive).toBe('false');
});

test('programmatic focus does not take over; tab focus, IME and exercise editing pause', async () => {
  const expire = vi.fn();
  const view = render(surface(expire));
  const editor = screen.getByLabelText('教学输入'), practice = screen.getByLabelText('练习草稿');
  focus(editor);
  await tick(NODE_WINDOW_MS);
  expect(expire).toHaveBeenCalledOnce();
  await blur(editor);
  view.rerender(surface(expire, true, 'second'));
  fireEvent.keyDown(document.body, { key: 'Tab' }); focus(editor); fireEvent.keyUp(editor, { key: 'Tab' });
  fireEvent.compositionStart(editor); await tick(NODE_WINDOW_MS);
  fireEvent.compositionEnd(editor);
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).toHaveBeenCalledTimes(1);
  focus(practice);
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).toHaveBeenCalledTimes(1);
  await blur(practice); await tick(NODE_WINDOW_MS);
  expect(expire).toHaveBeenCalledTimes(2);
});

test('typing or restoring a draft dismisses the current countdown even after clearing it', async () => {
  const expire = vi.fn();
  const view = render(surface(expire));
  const editor = screen.getByLabelText('教学输入');
  const line = editor.parentElement!.querySelector('svg')!;
  expect(line.dataset.countdownActive).toBe('true');
  fireEvent.input(editor, { target: { value: ' ' } });
  expect(line.dataset.countdownActive).toBe('false');
  fireEvent.input(editor, { target: { value: '' } });
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).not.toHaveBeenCalled();

  view.rerender(surface(expire, false, 'second', null, '语音草稿'));
  view.rerender(surface(expire, true, 'second', null, ''));
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).not.toHaveBeenCalled();
});

test('waits for the delivered text to mount and never catches up across background or node changes', async () => {
  const expire = vi.fn();
  const view = render(surface(expire, true, 'one:after', 'turn-1'));
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).not.toHaveBeenCalled();
  await act(async () => {
    const reply = document.createElement('div'); reply.dataset.nodeReply = 'turn-1';
    view.container.querySelector('main')!.append(reply);
  });
  await tick(NODE_WINDOW_MS - 1);
  fireEvent(window, new window.Event('blur'));
  await tick(NODE_WINDOW_MS * 2);
  fireEvent(window, new window.Event('focus'));
  await tick(NODE_WINDOW_MS - 1);
  view.rerender(surface(expire, false, 'two'));
  await tick(NODE_WINDOW_MS * 2);
  expect(expire).not.toHaveBeenCalled();
  view.rerender(surface(expire, true, 'two'));
  await tick(NODE_WINDOW_MS); expect(expire).toHaveBeenCalledOnce();
});

test('DT click dismisses the current window and the next delivered reply starts a new one', async () => {
  const expire = vi.fn();
  const host = document.createElement('iframe');
  document.body.append(host);
  const lesson = host.contentDocument!;
  try {
    const composer = (after: string, enabled = true) =>
      <div className="dt-composer-surface"><textarea aria-label="课程输入" />
        <NodeTeachingWindow identity={`dt:${after}`} after={after} enabled={enabled} lessonDocument={lesson}
          onExpire={expire} />
      </div>;
    const deliver = (after: string) => act(async () => {
      const reply = lesson.createElement('article');
      reply.dataset.nodeReply = after;
      lesson.body.append(reply);
    });
    const view = render(composer('turn-1'));
    await tick(NODE_WINDOW_MS);
    expect(expire).not.toHaveBeenCalled();
    await deliver('turn-1');
    const editor = screen.getByLabelText('课程输入');
    const frame = editor.parentElement!, line = frame.querySelector('svg')!;
    expect(line.dataset.countdownActive).toBe('true');
    fireEvent.pointerEnter(frame);
    fireEvent.pointerDown(frame); fireEvent.pointerUp(frame); fireEvent.pointerLeave(frame);
    expect(document.activeElement).toBe(editor);
    expect(line.dataset.countdownActive).toBe('false');
    await blur(editor);
    await tick(NODE_WINDOW_MS * 2);
    expect(expire).not.toHaveBeenCalled();

    view.rerender(composer('turn-2', false));
    await tick(NODE_WINDOW_MS);
    expect(expire).not.toHaveBeenCalled();
    view.rerender(composer('turn-2'));
    await deliver('turn-2');
    expect(line.dataset.countdownActive).toBe('true');
    await tick(NODE_WINDOW_MS);
    expect(expire).toHaveBeenCalledOnce();
  } finally { cleanup(); host.remove(); }
});
