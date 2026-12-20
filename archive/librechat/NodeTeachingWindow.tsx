import { useLayoutEffect, useRef, useState } from 'react';

export const NODE_WINDOW_MS = 8000;

export default function NodeTeachingWindow({ identity, after, enabled, onExpire, lessonDocument, draft,
  lineClassName = 'baseline-window-line', hintClassName }: {
  identity: string; after: string | null; enabled: boolean; onExpire: () => void;
  lessonDocument?: Document; draft?: string; lineClassName?: string; hintClassName?: string;
}) {
  const rect = useRef<SVGRectElement>(null);
  const current = useRef({ identity, after, enabled, onExpire, draft });
  const synchronize = useRef<(() => void) | undefined>(undefined);
  const [visible, setVisible] = useState(false);
  useLayoutEffect(() => {
    current.current = { identity, after, enabled, onExpire, draft };
    synchronize.current?.();
  }, [identity, after, enabled, onExpire, draft]);

  useLayoutEffect(() => {
    const line = rect.current!;
    const surface = line.closest<HTMLElement>('.demo-composer-surface, .dt-composer-surface')!;
    const pane = lessonDocument ?? surface.closest('[data-chat-pane]') ?? document;
    const editor = surface.querySelector('textarea')!;
    const controller = new window.AbortController();
    const pointerOptions = { signal: controller.signal };
    const options = { ...pointerOptions, capture: true };
    let hovered = Boolean(window.matchMedia?.('(any-hover: hover)').matches && surface.matches(':hover'));
    let focused = false, tabbing = false, composing = false, pointerFocus = false;
    let foreground = document.hasFocus(), retired = '', armed = '';
    let timer: number | undefined, animation: Animation | undefined;
    let remaining = NODE_WINDOW_MS, deadline = 0;
    const paused = () => hovered || focused || composing;
    const ready = () => {
      const config = current.current, active = document.activeElement;
      return config.enabled && retired !== config.identity && foreground && !document.hidden &&
        !(config.draft ?? editor.value).length &&
        !active?.closest('[role="dialog"], [data-artifact-id]') &&
        !lessonDocument?.activeElement?.closest('[role="dialog"], [data-artifact-id]') &&
        !lessonDocument?.querySelector('[aria-modal="true"]:not([hidden])') &&
        !document.querySelector('[aria-modal="true"]:not([hidden])') &&
        (!config.after || Boolean(pane.querySelector(`[data-node-reply="${config.after}"]`)));
    };
    const pause = () => {
      if (timer === undefined) return;
      window.clearTimeout(timer);
      timer = undefined;
      remaining = Math.max(0, deadline - performance.now());
      if (animation) {
        animation.pause();
        animation.currentTime = NODE_WINDOW_MS - remaining;
      }
    };
    const stop = () => {
      if (!armed) return;
      pause();
      animation?.cancel();
      animation = undefined;
      armed = '';
      setVisible(false);
    };
    const dismiss = () => {
      retired = current.current.identity;
      stop();
    };
    const sync = () => {
      const { identity: key, draft } = current.current;
      if (draft ?? editor.value) { dismiss(); return; }
      if (!ready()) { stop(); return; }
      if (key !== armed) {
        stop();
        armed = key;
        remaining = NODE_WINDOW_MS;
        const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
        animation = line.animate?.([{ strokeDashoffset: reduced ? 0 : 1 }, { strokeDashoffset: 0 }],
          { duration: NODE_WINDOW_MS, easing: 'linear', fill: 'both' });
        animation?.pause();
        setVisible(true);
      }
      if (paused()) { pause(); return; }
      if (timer !== undefined) return;
      animation?.play();
      deadline = performance.now() + remaining;
      timer = window.setTimeout(() => {
        if (armed !== key || current.current.identity !== key) return;
        if (!ready() || paused()) { pause(); sync(); return; }
        dismiss();
        current.current.onExpire();
      }, remaining);
    };
    surface.addEventListener('pointerenter', (event) => {
      if (event.pointerType !== 'touch') { hovered = true; sync(); }
    }, pointerOptions);
    surface.addEventListener('pointerleave', (event) => {
      if (event.pointerType !== 'touch') { hovered = false; sync(); }
    }, pointerOptions);
    document.addEventListener('pointerdown', (event) => {
      const target = event.target as Element;
      pointerFocus = surface.contains(target);
      if (pointerFocus) {
        focused = true;
        dismiss();
        if (!target.closest('button,input,textarea,select,a')) editor.focus();
      } else if (!surface.contains(document.activeElement)) focused = false;
      sync();
    }, options);
    document.addEventListener('pointerup', () => { pointerFocus = false; }, options);
    document.addEventListener('keydown', (event) => {
      tabbing = event.key === 'Tab';
      if (surface.contains(event.target as Node)) { focused = true; sync(); }
    }, options);
    document.addEventListener('keyup', () => { tabbing = false; }, options);
    document.addEventListener('focusin', (event) => {
      focused = surface.contains(event.target as Node) && (focused || pointerFocus || tabbing);
      sync();
    }, options);
    document.addEventListener('focusout', (event) => {
      if (!surface.contains(event.relatedTarget as Node | null)) focused = false;
      queueMicrotask(() => { if (!controller.signal.aborted) sync(); });
    }, options);
    surface.addEventListener('compositionstart', () => { composing = true; focused = true; sync(); }, options);
    surface.addEventListener('compositionend', () => { composing = false; sync(); }, options);
    surface.addEventListener('input', () => { if (editor.value) dismiss(); else sync(); }, options);
    window.addEventListener('blur', () => { foreground = false; sync(); }, pointerOptions);
    window.addEventListener('focus', () => { foreground = true; sync(); }, pointerOptions);
    document.addEventListener('visibilitychange', sync, options);
    const observer = new MutationObserver(sync);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true,
      attributeFilter: ['data-node-reply', 'aria-modal', 'hidden'] });
    if (lessonDocument?.body) {
      observer.observe(lessonDocument.body, { childList: true, subtree: true, attributes: true,
        attributeFilter: ['data-node-reply', 'aria-modal', 'hidden'] });
      lessonDocument.addEventListener('focusin', sync);
      lessonDocument.addEventListener('focusout', sync);
    }
    synchronize.current = sync;
    sync();
    return () => {
      controller.abort(); observer.disconnect(); synchronize.current = undefined;
      window.clearTimeout(timer);
      animation?.cancel();
      lessonDocument?.removeEventListener('focusin', sync);
      lessonDocument?.removeEventListener('focusout', sync);
    };
  }, [lessonDocument]);
  return <>
    <svg aria-hidden="true" className={lineClassName} data-countdown-active={visible}>
      <rect ref={rect} x="0" y="0" width="100%" height="100%" rx="20" pathLength="1" />
    </svg>
    {visible && <span className={hintClassName}>稍后续讲 · 悬停暂停，点击取消倒计时</span>}
  </>;
}
