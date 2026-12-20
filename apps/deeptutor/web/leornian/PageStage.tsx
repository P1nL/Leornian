"use client";

import { Component, createContext, Suspense, useCallback, useContext, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { usePageBarOffers } from "@/components/layout/PageChrome";
import { WelcomeMark, WelcomeSlot } from "@/components/chat/home/ChatWelcome";
import { LeornianLogo } from "./LeornianLogo";
import { LoadProgress, useProgressCompletion } from "./LoadProgress";
import { motionQuery, slide, slideEase } from "./slide";
import { useSlideSurface } from "./useSlideSurface";
import { isWorkbenchPage, readingTabs, workbenchDetailParent } from "./workbench-routes";
import "./page-stage.css";

const Hold = createContext<((preserve?: boolean) => () => void) | null>(null);
const LocalLoading = createContext<boolean | "preserve">(false);
const LoadingDetails = createContext<HTMLDivElement | null>(null);
const LocalActions = createContext<HTMLDivElement | null>(null);
const StartupHandoff = createContext<(() => void) | null>(null);
export const StudySessionEntry = createContext<(() => void) | null>(null);

function slideOwlDown(owl: HTMLElement) {
  return owl.animate([{ transform: "translateY(0)" }, { transform: "translateY(100%)" }],
    { duration: 320, easing: slideEase, fill: "both" });
}

export function usePageWaiting(waiting: boolean, preserve = false) {
  const hold = useContext(Hold);
  useLayoutEffect(() => waiting ? hold?.(preserve) : undefined, [hold, waiting, preserve]);
}

export function usePageOpening(waiting: boolean, identity = "") {
  const hold = useContext(Hold);
  const local = useContext(LocalLoading);
  const opened = useRef<string | null>(null);
  useLayoutEffect(() => {
    if (!waiting) opened.current = identity;
    else if (local !== true && opened.current !== identity) return hold?.(local === "preserve");
  }, [hold, identity, waiting, local]);
}

function LoadingSurface({ children, slot }: { children?: ReactNode; slot?: (node: HTMLDivElement | null) => void }) {
  const { t } = useTranslation();
  return <div className="leornian-loading-surface" data-full-viewport={!slot || undefined}>
    <div className="leornian-loading-mark">
      <LeornianLogo alt="" width={60} height={60} motion="loading" />
      <div className="leornian-loading-details" ref={slot}>{children}</div>
      {!children && <span className="sr-only" role="status">{t("Loading...")}</span>}
    </div>
  </div>;
}

export function useStartupCheck(waiting: boolean, handoff: boolean) {
  const dismiss = useContext(StartupHandoff);
  usePageWaiting(waiting);
  useLayoutEffect(() => {
    if (handoff) dismiss?.();
  }, [dismiss, handoff]);
  return !!dismiss;
}

export function useStartupSidebar(loading: boolean, mobile: boolean) {
  const startup = useContext(StartupHandoff);
  const sidebar = useRef<HTMLElement>(null);
  const [entered, setEntered] = useState(false);
  const pending = !!startup && !mobile && !entered;
  usePageWaiting(pending);
  useLayoutEffect(() => {
    const node = sidebar.current;
    if (!pending || loading || !node) return;
    const preference = window.matchMedia(motionQuery);
    if (preference.matches || !node.animate) {
      setEntered(true);
      return;
    }
    let active = true;
    const finish = () => { if (active) setEntered(true); };
    const motion = node.animate([{ transform: "translateX(-100%)" }, { transform: "translateX(0)" }],
      { duration: 300, easing: slideEase, fill: "both" });
    void motion.finished.then(finish, () => {});
    preference.addEventListener("change", finish);
    return () => {
      active = false;
      preference.removeEventListener("change", finish);
      motion.cancel();
    };
  }, [pending, loading]);
  return { ref: sidebar, "data-startup-sidebar": startup && !mobile ? (pending && loading ? "waiting" : "visible") : undefined };
}

export function StartupOwl({ label, pending = true, children }: {
  label: string; pending?: boolean; children?: ReactNode;
}) {
  useProgressCompletion();
  const cover = useRef<HTMLDivElement>(null);
  const active = useRef(0);
  const [holds, setHolds] = useState(0);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const [finished, setFinished] = useState(false);
  const handoff = useRef(false);
  const dismiss = useCallback(() => {
    handoff.current = true;
    setFinished(true);
  }, []);
  const hold = useCallback(() => {
    setHolds(++active.current);
    return () => setHolds(--active.current);
  }, []);
  const waiting = pending || holds > 0;
  useLayoutEffect(() => {
    const owl = cover.current;
    if (finished || waiting || active.current || handoff.current || !owl) return;
    const preference = window.matchMedia(motionQuery);
    if (preference.matches || !owl.animate) {
      dismiss();
      return;
    }
    const animation = slideOwlDown(owl);
    let current = true;
    void animation.finished.then(() => { if (current) dismiss(); }, () => {});
    preference.addEventListener("change", dismiss);
    return () => {
      current = false;
      preference.removeEventListener("change", dismiss);
      animation.cancel();
    };
  }, [finished, waiting, dismiss]);
  return <StartupHandoff.Provider value={finished ? null : dismiss}>
    <Hold.Provider value={finished ? null : hold}><LoadingDetails.Provider value={finished ? null : slot}>
      <div className="contents" data-starting={!finished || undefined} inert={!finished && waiting}>{!pending && children}</div>
    </LoadingDetails.Provider></Hold.Provider>
    {(!finished || pending) && <div ref={cover} className="leornian-startup-owl" role="status" aria-label={label}
      inert={!waiting} aria-hidden={!waiting || undefined}>
      <div className="leornian-loading-mark">
        <LeornianLogo alt="" width={60} height={60} motion="loading" />
        <div className="leornian-loading-details" ref={setSlot} />
      </div>
    </div>}
  </StartupHandoff.Provider>;
}

export function WorkbenchPending({ label, overlay }: { label?: string; overlay?: boolean }) {
  const { t } = useTranslation();
  const starting = useContext(StartupHandoff);
  usePageWaiting(!!starting);
  return <LoadProgress label={label || t("Loading...")} overlay={overlay} className="leornian-workbench-pending" />;
}

export function useWorkbenchReveal<ElementType extends HTMLElement = HTMLDivElement>(
  loading: boolean, target?: RefObject<ElementType | null>,
) {
  const own = useRef<ElementType>(null);
  const region = target ?? own;
  const opened = useRef(!loading);
  useLayoutEffect(() => {
    if (loading || opened.current) return;
    opened.current = true;
    const node = region.current;
    if (!node?.animate || !node.closest('[data-page-phase="ready"]')) return;
    const preference = window.matchMedia(motionQuery);
    if (preference.matches) return;
    const animation = node.animate([{ clipPath: "inset(0 0 100% 0)" }, { clipPath: "inset(0)" }],
      { duration: 220, easing: slideEase });
    const stop = () => animation.cancel();
    preference.addEventListener("change", stop);
    return () => {
      preference.removeEventListener("change", stop);
      stop();
    };
  }, [loading, region]);
  return region;
}

export function RoutePending() {
  const hold = useContext(Hold);
  usePageWaiting(true, true);
  return hold ? null : <WorkbenchPending overlay />;
}

export function PagePending({ label, onCancel, blocking = false }: {
  label?: string; onCancel?: () => void; blocking?: boolean;
}) {
  const hold = useContext(Hold);
  const slot = useContext(LoadingDetails);
  const mode = useContext(LocalLoading);
  const actions = useContext(LocalActions);
  const local = !blocking && mode !== false;
  const { t } = useTranslation();
  usePageWaiting(!local || mode !== true, local && mode === "preserve");
  if (local) return <>
    {mode === true && <WorkbenchPending label={label} />}
    {onCancel && actions && createPortal(
      <button type="button" aria-label={t("Cancel")} onClick={onCancel} className="dt-load-cancel">{t("Cancel")}</button>,
      actions,
    )}
  </>;
  const details = label || onCancel ? <>
    <span className="sr-only" role="status">{label || t("Loading...")}</span>
    {onCancel && <button type="button" aria-label={t("Cancel")} onClick={onCancel}
      className="absolute inset-0 cursor-pointer rounded-lg focus-visible:outline-2 focus-visible:outline-[var(--ring)]" />}
  </> : null;
  if (!hold) return <LoadingSurface>{details}</LoadingSurface>;
  return slot && details ? createPortal(details, slot) : null;
}

function conversationPage(path?: string | null) {
  return !!path && (path === "/programming/study" || path === "/programming/study#/c/new" || /^\/chat(?:\/[^/]+)?$/.test(path));
}

function dockComposer(previous: HTMLElement, current: HTMLElement) {
  const source = previous.querySelector<HTMLElement>("[data-conversation-composer]");
  const input = current.querySelector<HTMLElement>("[data-conversation-composer]");
  const transcript = current.querySelector<HTMLElement>("[data-chat-scroll-root], [data-study-transcript]");
  if (!source || !input || !transcript) return null;
  if (!source.offsetWidth || !input.offsetWidth) return null;
  current.setAttribute("data-conversation-entry", "");
  const from = (source.querySelector(".dt-composer-surface") ?? source).getBoundingClientRect();
  const destination = (input.querySelector(".dt-composer-surface") ?? input).getBoundingClientRect();
  const originalHeight = source.querySelector("textarea")?.offsetHeight ?? 0;
  const height = input.querySelector("textarea")?.offsetHeight ?? 0;
  const shrink = Math.max(0, originalHeight - height);
  current.style.setProperty("--composer-start-width", `${source.offsetWidth}px`);
  current.style.setProperty("--composer-start-y", `${Math.min(0, from.top - destination.top + shrink)}px`);
  if (shrink) {
    current.style.setProperty("--composer-start-height", `${originalHeight}px`);
    current.style.setProperty("--composer-end-height", `${height}px`);
  }
  previous.setAttribute("data-welcome-exit", "");
  return transcript;
}

function clearDock(surface: HTMLElement | null) {
  if (!surface?.hasAttribute("data-conversation-entry")) return;
  surface.removeAttribute("data-conversation-entry");
  surface.style.removeProperty("--composer-start-width");
  surface.style.removeProperty("--composer-start-y");
  surface.style.removeProperty("--composer-start-height");
  surface.style.removeProperty("--composer-end-height");
}

type FrameProps = {
  pageKey?: string | null;
  frame: RefObject<HTMLDivElement | null>;
  previousBar: RefObject<HTMLElement | null>;
  children: ReactNode;
};

class PageFrame extends Component<FrameProps> {
  getSnapshotBeforeUpdate(previous: FrameProps) {
    if (previous.pageKey === this.props.pageKey) return null;
    const bar = this.props.frame.current?.querySelector<HTMLElement>(":scope > .dt-page-bar");
    return bar ? bar.cloneNode(true) as HTMLElement : null;
  }

  componentDidUpdate(previous: FrameProps, _state: unknown, snapshot: HTMLElement | null) {
    if (previous.pageKey !== this.props.pageKey) this.props.previousBar.current = snapshot;
  }

  render() {
    return <div ref={this.props.frame} className="leornian-page-frame">{this.props.children}</div>;
  }
}

function localSwitch(from: string, to: string) {
  if (readingTabs.includes(from) && readingTabs.includes(to)) {
    return { direction: readingTabs.indexOf(to) - readingTabs.indexOf(from), selector: '[data-reading-enter="view"]' };
  }
  if (conversationPage(from) && conversationPage(to)) {
    return { direction: to === "/chat" ? -1 : 1, selector: "[data-chat-scroll-root]" };
  }
  const reading = /^\/learning\/reading\/(?!topics$|materials$)([^/]+)(?:\/sessions\/[^/]+)?$/;
  const collection = from.match(reading)?.[1];
  if (collection && collection === to.match(reading)?.[1]) {
    return { direction: to.includes("/sessions/") ? 1 : -1, selector: "[data-chat-scroll-root]" };
  }
  const origin = workbenchDetailParent(from), destination = workbenchDetailParent(to);
  if (origin && readingTabs.includes(origin) && readingTabs.includes(to)) return { direction: -1, selector: "" };
  if (destination && readingTabs.includes(destination) && readingTabs.includes(from)) return { direction: 1, selector: "" };
  if (origin && destination && readingTabs.includes(origin) && readingTabs.includes(destination)) return { direction: 1, selector: "" };
  if (origin === to) return { direction: -1, selector: "" };
  if (destination && (destination === from || destination === origin)) return { direction: 1, selector: "" };
  return null;
}

export function PageStage({ pageKey, pageBar, standalone = false, children }: {
  pageKey?: string | null; pageBar?: ReactNode; standalone?: boolean; children: ReactNode;
}) {
  const startupHold = useContext(Hold);
  const startupSlot = useContext(LoadingDetails);
  const compactHeader = usePageBarOffers("meta");
  const parent = workbenchDetailParent(pageKey);
  const [returnTo, setReturnTo] = useState<string | null>(null);
  const returning = !!returnTo && !!pageKey && (pageKey === returnTo || (readingTabs.includes(returnTo) && readingTabs.includes(pageKey)));
  const [welcomeSlot, setWelcomeSlot] = useState<HTMLDivElement | null>(null);
  const [navigation, setNavigation] = useState({ from: pageKey, to: pageKey });
  if (navigation.to !== pageKey) {
    setNavigation({ from: navigation.to, to: pageKey });
  }
  const pair = (navigation.from === "/chat" && pageKey === "/programming/study") ||
    (navigation.from === "/programming/study" && pageKey === "/chat");
  const preserve = !!parent || returning ||
    (navigation.from !== pageKey && conversationPage(navigation.from) && conversationPage(pageKey));
  useLayoutEffect(() => {
    if (!returning) setReturnTo(parent);
  }, [parent, returning]);
  const starting = useRef(!!startupHold);
  const { sheet, tray, capture, trackScroll, clear, showPrevious, freeze } = useSlideSurface(standalone ? null : pageKey, preserve);
  const frame = useRef<HTMLDivElement>(null);
  const previousBar = useRef<HTMLElement | null>(null);
  const [studyEntry, setStudyEntry] = useState(0);
  const beginStudyEntry = useCallback(() => {
    if (!sheet.current?.querySelector("[data-chat-welcome]") || !freeze("/programming/study#/c/new")) return;
    const bar = frame.current?.querySelector<HTMLElement>(":scope > .dt-page-bar");
    previousBar.current = bar ? bar.cloneNode(true) as HTMLElement : null;
    setStudyEntry(value => value + 1);
  }, [freeze, sheet]);
  const welcomeLayer = useRef<HTMLDivElement>(null);
  const frameWelcome = useRef<HTMLDivElement>(null);
  const [welcomeHost, setWelcomeHost] = useState<HTMLDivElement | null>(null);
  const [welcomeSliding, setWelcomeSliding] = useState(false);
  const registerWelcome = useCallback((node: HTMLDivElement | null, sliding: boolean) => {
    setWelcomeSlot(node);
    setWelcomeSliding(!!node && sliding);
    if (node) setWelcomeHost(current => current ?? document.createElement("div"));
  }, []);
  const back = useRef<HTMLDivElement>(null);
  const moving = useRef<ReturnType<typeof slide> | null>(null);
  const interrupted = useRef<{ direction: number; remaining: number } | null>(null);
  const lastLocal = useRef<{ from: string; to: string; direction: number } | null>(null);
  const curtain = useRef<Animation | null>(null);
  const covered = useRef(false);
  const opened = useRef(false);
  const activeHolds = useRef(0);
  const [actions, setActions] = useState<HTMLDivElement | null>(null);
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const preservedHolds = useRef(0);
  const [waiting, setWaiting] = useState<"preserve" | "blocking" | null>(null);
  const [phase, setPhase] = useState<"preparing" | "waiting" | "covering" | "revealing" | "sliding" | "descending" | "ready">("ready");
  const hold = useCallback((keepPrevious = false) => {
    const update = (delta: number) => {
      activeHolds.current += delta;
      if (keepPrevious) preservedHolds.current += delta;
      setWaiting(!activeHolds.current ? null : preservedHolds.current === activeHolds.current ? "preserve" : "blocking");
    };
    update(1);
    return () => update(-1);
  }, []);

  useLayoutEffect(() => {
    const preference = window.matchMedia(motionQuery);
    const stop = (keepPrevious = false) => {
      clearDock(sheet.current);
      moving.current?.cancel();
      moving.current = null;
      interrupted.current = null;
      curtain.current?.cancel();
      curtain.current = null;
      if (!keepPrevious) clear();
    };
    const reduce = () => {
      if (!preference.matches) return;
      stop(activeHolds.current > 0 && activeHolds.current === preservedHolds.current);
      covered.current = activeHolds.current > preservedHolds.current;
      setPhase(covered.current ? "waiting" : preservedHolds.current ? "preparing" : "ready");
    };
    preference.addEventListener("change", reduce);
    return () => {
      preference.removeEventListener("change", reduce);
      stop();
    };
  }, [clear, sheet]);

  useLayoutEffect(() => {
    if (startupHold) {
      opened.current = true;
      return;
    }
    if (starting.current) {
      starting.current = false;
      if (!waiting) return;
    }
    if (!!waiting !== (activeHolds.current > 0)) return;
    const surface = sheet.current!, owl = back.current!, still = tray.current!;
    const motion = !!surface.animate && !window.matchMedia(motionQuery).matches;
    if (moving.current) {
      interrupted.current = { direction: moving.current.direction, remaining: moving.current.remaining() };
      moving.current.cancel();
      moving.current = null;
    }
    const old = showPrevious(node => {
      if (!frame.current) return node;
      node.querySelectorAll('[role="dialog"][aria-hidden="true"].fixed').forEach(drawer => drawer.remove());
      const previous = document.createElement("div");
      previous.className = "leornian-page-frame";
      const bar = previousBar.current;
      if (bar) {
        bar.querySelectorAll("[id], [autofocus]").forEach(element => {
          element.removeAttribute("id");
          element.removeAttribute("autofocus");
        });
        previous.append(bar);
      }
      previous.append(node);
      if (welcomeLayer.current?.firstChild || frameWelcome.current?.firstChild) {
        previous.append(welcomeLayer.current!.cloneNode(false));
      }
      return previous;
    });
    previousBar.current = null;
    const previousWelcome = old && conversationPage(old.key) && conversationPage(pageKey) &&
      old.node.querySelector<HTMLElement>("[data-chat-welcome]");
    const ready = () => {
      clearDock(surface);
      clear();
      interrupted.current = null;
      moving.current = null;
      setPhase("ready");
    };
    const reveal = () => {
      clear();
      interrupted.current = null;
      covered.current = false;
      setPhase("revealing");
      const animation = slideOwlDown(owl);
      curtain.current = animation;
      void animation.finished.then(() => {
        if (curtain.current !== animation) return;
        ready();
      }, () => {});
    };
    if (curtain.current && (covered.current || !waiting)) return;
    curtain.current?.cancel();
    curtain.current = null;
    if (waiting === "preserve" && !covered.current) {
      setPhase("preparing");
      return;
    }
    if (waiting) {
      setPhase("waiting");
      if (!opened.current || (!still.firstChild && !frame.current) || !motion || covered.current) {
        covered.current = true;
        clear();
        return;
      }
      const cover = () => {
        if (window.matchMedia(motionQuery).matches || !activeHolds.current) return;
        covered.current = true;
        setPhase("covering");
        const animation = owl.animate([{ transform: "translateY(100%)" }, { transform: "translateY(0)" }],
          { duration: 280, easing: slideEase, fill: "both" });
        curtain.current = animation;
        void animation.finished.then(() => {
          if (curtain.current !== animation) return;
          curtain.current = null;
          animation.cancel();
          clear();
          if (activeHolds.current) setPhase("waiting");
          else reveal();
        }, () => {});
      };
      if (!still.firstChild) return cover();
      const timer = window.setTimeout(cover, 200);
      return () => window.clearTimeout(timer);
    }
    opened.current = true;
    if (!motion) {
      covered.current = false;
      ready();
      return;
    }
    if (covered.current) return reveal();
    if (standalone || (old && old.key === pageKey)) return ready();
    const currentWelcome = surface.querySelector("[data-chat-welcome]");
    const landingChange = old && conversationPage(old.key) && conversationPage(pageKey) && (previousWelcome || currentWelcome);
    const local = landingChange ? { direction: previousWelcome ? 1 : -1, selector: "" }
      : old && pageKey && old.key !== pageKey ? localSwitch(old.key, pageKey) : null;
    if (old?.key === "/chat" && pageKey?.startsWith("/chat/") && old.node.querySelector("[data-chat-message-role]")) return ready();
    const last = lastLocal.current;
    const returningLocal = local && last && last.from === pageKey && last.to === old?.key;
    const direction = returningLocal && (!landingChange || interrupted.current) ? -last.direction : local?.direction ?? 0;
    lastLocal.current = local && old && pageKey ? { from: old.key, to: pageKey, direction } : null;
    const incoming = local?.selector && surface.querySelector<HTMLElement>(local.selector);
    const outgoing = local?.selector && old?.node.querySelector<HTMLElement>(local.selector);
    const partial = incoming && outgoing;
    const oldFrame = old?.node.closest<HTMLElement>(".leornian-page-frame") ?? old?.node;
    if (partial && old) {
      const rect = outgoing.getBoundingClientRect(), parent = still.getBoundingClientRect();
      still.style.clipPath = `inset(${rect.top - parent.top}px ${parent.right - rect.right}px ${parent.bottom - rect.bottom}px ${rect.left - parent.left}px)`;
      oldFrame!.style.visibility = "hidden";
      outgoing.style.visibility = "visible";
    }
    const running = interrupted.current;
    interrupted.current = null;
    const remaining = running?.remaining ?? 1;
    const reverse = running && direction && running.direction === -direction;
    const start = reverse ? 1 - remaining : running?.direction === direction ? remaining : 1;
    const transcript = previousWelcome && !currentWelcome && oldFrame ? dockComposer(oldFrame, surface) : null;
    setPhase(local ? "sliding" : "descending");
    const target = transcript ?? (partial ? incoming : frame.current ?? surface);
    moving.current = slide(target, partial ? outgoing : oldFrame ?? null,
      direction, start, !!running && !reverse, ready,
      transcript ? frame.current?.querySelector<HTMLElement>(":scope > .dt-page-bar") : null);
    if (transcript) return () => clearDock(surface);
  }, [waiting, pageKey, studyEntry, standalone, sheet, tray, clear, showPrevious, startupHold]);

  useLayoutEffect(() => {
    if (!welcomeHost) return;
    const previous = tray.current?.querySelector<HTMLElement>(".leornian-welcome-layer")
      ?? tray.current?.querySelector<HTMLElement>("[data-chat-welcome]");
    const current = welcomeSlot && sheet.current?.contains(welcomeSlot) ? welcomeSlot : null;
    if (!current && !previous && !activeHolds.current) {
      const layer = welcomeLayer.current;
      if (layer && welcomeHost.parentElement === layer && sheet.current?.querySelector("[data-chat-scroll-root]") &&
          layer.animate && !window.matchMedia(motionQuery).matches) {
        const exit = layer.animate([{ transform: "translateX(0)" }, { transform: "translateX(-100%)" }],
          { duration: 300, easing: slideEase, fill: "both" });
        let active = true;
        void exit.finished.then(() => {
          if (!active) return;
          welcomeHost.remove();
          setWelcomeHost(null);
        }, () => {});
        return () => { active = false; exit.cancel(); };
      }
      welcomeHost.remove();
      setWelcomeHost(null);
      return;
    }
    const shared = pair && previous && (phase === "preparing" || (phase === "sliding" && current && !welcomeSliding));
    const pinned = shared || (phase === "ready" && current && !welcomeSliding);
    const pane = welcomeSliding && current?.closest<HTMLElement>("[data-sliding-pane]");
    const target = pinned ? welcomeLayer.current : phase === "preparing" && previous ? previous
      : pane ? current : current ? frameWelcome.current ?? current : previous;
    if (pane && welcomeLayer.current) {
      const top = welcomeLayer.current.getBoundingClientRect().top - pane.getBoundingClientRect().top;
      welcomeHost.style.setProperty("--welcome-slide-top", `${top}px`);
    } else {
      welcomeHost.style.removeProperty("--welcome-slide-top");
    }
    if (target && welcomeHost.parentElement !== target) target.append(welcomeHost);
  }, [pageKey, pair, phase, sheet, tray, welcomeHost, welcomeSlot, welcomeSliding]);

  useLayoutEffect(() => {
    if (phase !== "ready" || !curtain.current) return;
    curtain.current.cancel();
    curtain.current = null;
  }, [phase]);

  const covering = !!waiting || phase === "preparing" || phase === "waiting" || phase === "covering";
  const showOwl = phase === "covering" || phase === "revealing" || (phase === "waiting" && covered.current);
  const content = <div key={pageKey} ref={capture} onScrollCapture={trackScroll} className="leornian-page-sheet"
    data-compact-header={compactHeader || undefined} inert={covering} aria-busy={covering || undefined}>
    <LocalLoading.Provider value={!startupHold && !standalone && (preserve ? "preserve" : !!pageBar || isWorkbenchPage(pageKey))}>
      <LocalActions.Provider value={startupHold ? null : actions}>
        <WelcomeSlot.Provider value={registerWelcome}>
          <StudySessionEntry.Provider value={pageKey === "/programming/study" ? beginStudyEntry : null}>
            <Suspense fallback={pageBar ? <RoutePending /> : <PagePending />}>{children}</Suspense>
          </StudySessionEntry.Provider>
        </WelcomeSlot.Provider>
      </LocalActions.Provider>
    </LocalLoading.Provider>
  </div>;
  return <Hold.Provider value={startupHold ?? hold}><LoadingDetails.Provider value={startupHold ? startupSlot : slot}>
    <div className="leornian-page-stage" data-page-standalone={standalone || undefined} data-page-phase={phase}
      data-reading-detail={parent === readingTabs[0] || undefined}>
      <div className="leornian-page-still" ref={tray} inert aria-hidden="true" />
      {phase === "preparing" && <WorkbenchPending overlay />}
      <div ref={setActions} className="dt-load-actions" />
      <div ref={back} className="leornian-page-back" hidden={!showOwl}
        aria-hidden={!covering || undefined} inert={!covering}>
        {!startupHold && <LoadingSurface slot={setSlot} />}
      </div>
      {pageBar ? <PageFrame pageKey={pageKey} frame={frame} previousBar={previousBar}>
        {pageBar}{content}
        <div ref={frameWelcome} className="leornian-welcome-layer" />
      </PageFrame> : content}
      <div ref={welcomeLayer} className="leornian-welcome-layer" />
      {welcomeHost && createPortal(<WelcomeMark />, welcomeHost)}
    </div>
  </LoadingDetails.Provider></Hold.Provider>;
}
