"use client";
import dynamic from "next/dynamic";
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { NotebookPen } from "lucide-react";
import { useTranslation } from "react-i18next";
import { FeaturePage, PageHeader } from "@/components/layout/FeaturePage";
import { notify } from "@/lib/notifications";
import { inputClass, SettingRow } from "@/components/settings/shared";
import { Button } from "@/shared/ui/Button";
import { InlineAlert } from "@/shared/ui/InlineAlert";
import { studyHref } from "./programming-pages";
import { useCourseHash, useOpenCourseLocation } from "./course-navigation";
import { PagePending, usePageOpening, useWorkbenchReveal, WorkbenchPending } from "./PageStage";
import { coursePageEvent, type StudyFrame } from "./study-contract";
import { isCourseHash, isCourseView, panePath, type PaneView } from "./pane-route";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { scopedUrl } from "@/lib/workspace-scope";
import { connectLearner, courseHost, knownCourseHost, mountCourseFrame, readDirectory, releaseCourseFrame, resetCourseScope, showPane } from "./course-host";

const StudyWorkspace = dynamic(() => import("./StudyWorkspace"), { ssr: false, loading: () => <PagePending /> });
type Alert = {
  id: string;
  state: string;
  payload: { baseline_revision: number; candidate_revision: number };
};
const views: Record<PaneView, string> = {
  toolkit: "学习手册",
  study: "课程学习",
  bank: "题库",
  notifications: "教材更新",
  "provider-models": "当前提供方的课程模型",
  roles: "课程材料模型",
  environment: "课程环境与安装许可",
  memory: "课程记忆",
};
type FrameTarget = { view: Exclude<PaneView, "provider-models">; connectionId?: never; operation?: never }
  | { view: "provider-models"; connectionId: string; operation: "ocr" | "rerank" };

export function Frame(target: FrameTarget) {
  const scope = useActiveWorkspaceId();
  return <OwnerFrame key={scope} scope={scope} {...target} />;
}

function OwnerFrame({ scope, ...target }: { scope: string } & FrameTarget) {
  const [actor, setActor] = useState(() => knownCourseHost(scope)?.actor ?? ""), [error, setError] = useState(""), [retry, setRetry] = useState(0);
  useEffect(() => {
    let live = true;
    void connectLearner(courseHost(scope)).then(id => { if (live) setActor(id); }, e => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [scope, retry]);
  usePageOpening(!actor && !error && target.view === "study");
  if (error)
    return (
      <InlineAlert tone="danger" title="课程暂时无法连接"
        action={<Button size="sm" variant="secondary" onClick={() => {
          setError(""); setRetry(i => i + 1);
        }}>重新连接</Button>}>
        {error}
      </InlineAlert>
    );
  if (!actor) return <WorkbenchPending label="正在连接课程…" />;
  return <ConnectedFrame key={actor} actor={actor} scope={scope} {...target} />;
}

function paneAddress(key: string) {
  const hash = location.hash || sessionStorage.getItem(key);
  return isCourseHash(hash) ? hash : "#/c/new";
}

function PaneSlot({ scope, frame: frameRef, source, restore, view, address }: {
  scope: string; frame: RefObject<StudyFrame | null>; source: string; restore: () => void; view: PaneView; address: () => string;
}) {
  const slot = useRef<HTMLDivElement>(null);
  const latest = useRef(restore);
  const hash = useCourseHash();
  const fullPage = isCourseView(view) || view === "toolkit";
  const target = fullPage && typeof window !== "undefined" ? `?view=${view}${isCourseHash(hash) ? hash : address()}` : null;
  const [readyAddress, setReadyAddress] = useState<string>();
  usePageOpening(Boolean(target && target !== readyAddress));
  useLayoutEffect(() => { latest.current = restore; }, [restore]);
  useLayoutEffect(() => {
    const parent = slot.current!, host = courseHost(scope);
    const el = frameRef.current = mountCourseFrame(host, parent, source);
    const read = () => setReadyAddress(el.coursePageReady);
    const loaded = () => { latest.current(); read(); };
    el.addEventListener(coursePageEvent, read);
    el.addEventListener("load", loaded);
    loaded();
    return () => {
      el.removeEventListener("load", loaded);
      el.removeEventListener(coursePageEvent, read);
      releaseCourseFrame(host, parent, el);
      frameRef.current = null;
    };
  }, [frameRef, scope, source]);
  useLayoutEffect(() => {
    if (frameRef.current) {
      frameRef.current.title = views[view];
      frameRef.current.className = `block w-full border-0 ${view === "study" ? "h-full" : "h-24"}`;
    }
  }, [frameRef, view]);
  const openingInbox = view === "notifications" && !!target && target !== readyAddress;
  useWorkbenchReveal(view !== "notifications" || openingInbox, slot);
  return <>
    {openingInbox && <WorkbenchPending label="正在读取教材更新…" />}
    <div ref={slot} inert={openingInbox} className={view === "study" ? "h-full" : openingInbox ? "invisible" : undefined} />
  </>;
}

function ConnectedFrame({ actor, scope, view, connectionId, operation }: { actor: string; scope: string } & FrameTarget) {
  const frame = useRef<StudyFrame>(null);
  const openCourse = useOpenCourseLocation();
  const key = `leornian.dt.pane:${actor}:${view}`;
  const address = useCallback(() => view === "provider-models"
    ? `#/c/new?${new URLSearchParams({ connection: connectionId, operation })}` : paneAddress(key), [view, connectionId, operation, key]);
  const [source] = useState(() => `${panePath}?view=${view}${address()}`);
  const restore = useCallback(() => {
    if (isCourseView(view) && location.pathname !== `/programming/${view}`) return;
    if (frame.current) showPane(frame.current, view, address());
  }, [address, view]);
  useLayoutEffect(() => {
    function moved(e: MessageEvent) {
      const child = frame.current?.contentWindow;
      if (e.origin !== location.origin || !child || e.source !== child ||
        (isCourseView(view) && location.pathname !== `/programming/${view}`)) return;
      if (e.data?.type !== "leornian:navigation" || e.data.view !== view || !isCourseHash(e.data.hash) ||
        child.location.hash !== e.data.hash || child.location.search !== `?view=${view}`) return;
      if (view === "provider-models") return;
      sessionStorage.setItem(key, e.data.hash);
      if ((view === "study" || view === "bank") && location.hash !== e.data.hash) {
        history.replaceState(null, "", scopedUrl(location.pathname + location.search + e.data.hash));
        window.dispatchEvent(new Event("hashchange"));
      }
    }
    window.addEventListener("message", moved);
    window.addEventListener("hashchange", restore);
    window.addEventListener("popstate", restore);
    restore();
    return () => {
      window.removeEventListener("message", moved);
      window.removeEventListener("hashchange", restore);
      window.removeEventListener("popstate", restore);
    };
  }, [key, view, restore]);
  const pane = <PaneSlot scope={scope} frame={frame} source={source} restore={restore} view={view} address={address} />;
  return isCourseView(view) ? <StudyWorkspace frame={frame} view={view}
    leaveBank={view === "bank" ? () => openCourse(courseHost(scope).bankReturn ?? studyHref) : undefined}>{pane}</StudyWorkspace> : pane;
}

export function StudyToolkit() {
  return <FeaturePage><PageHeader title={views.toolkit} icon={NotebookPen}
    description="练自己的题，整理笔记，选择适合你的讲解方式。" /><Frame view="toolkit" /></FeaturePage>;
}

export function LocationSettings({ scope }: { scope: string }) {
  const { i18n } = useTranslation();
  const zh = i18n?.language?.startsWith("zh");
  const [directory, setDirectory] = useState(() => knownCourseHost(scope)?.directory ?? ""),
    [saved, setSaved] = useState<string | null>(() => knownCourseHost(scope)?.directory ?? null);
  const edited = useRef(false);
  const [message, setMessage] = useState(""),
    [failed, setFailed] = useState(false),
    [busy, setBusy] = useState(false);
  const [read, setRead] = useState(0);
  useEffect(() => {
    let live = true;
    void (async () => {
      const value = await readDirectory(courseHost(scope));
      if (live) {
        setSaved(value);
        if (!edited.current) setDirectory(value);
        setMessage("");
        setFailed(false);
      }
    })().catch((e) => {
      if (live) { setMessage(e.message); setFailed(true); }
    });
    return () => {
      live = false;
    };
  }, [scope, read]);
  return (
    <>
      <SettingRow title={zh ? "课程环境目录" : "Course environment folder"}
        description={zh ? "用于新准备的环境包，留空使用默认存储。" : "For new environments. Leave blank for managed storage."}
        control={
      <form
        className="flex max-w-full flex-wrap items-center gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          if (busy || saved === null) return;
          setBusy(true);
          setMessage("");
          setFailed(false);
          const host = courseHost(scope);
          try {
            const r = await fetch("/leornian/environment-location", {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ directory }),
            });
            const v = await r.json();
            if (!r.ok) throw new Error(v.message);
            host.directory = v.directory;
            edited.current = false;
            setDirectory(v.directory);
            setSaved(v.directory);
            setMessage(zh ? "安装路径已保存。" : "Installation path saved.");
          } catch (e) {
            setMessage((e as Error).message);
            setFailed(true);
          } finally {
            setBusy(false);
          }
        }}
      >
          <input className={`${inputClass} min-w-0 flex-1 sm:w-52`} aria-label={zh ? "课程环境安装路径" : "Course installation path"}
            value={directory}
            disabled={busy || saved === null}
            onChange={(e) => { edited.current = true; setDirectory(e.target.value); }}
            placeholder={zh ? "默认（应用管理）" : "Application default"}
          />
        {saved !== directory && <Button type="submit" size="sm" variant="secondary" loading={busy} disabled={saved === null}>
          {zh ? "保存路径" : "Save path"}
        </Button>
        }
      </form>} />
      {message && <InlineAlert tone={failed ? "danger" : "success"} className="mb-4"
        action={saved === null && <Button size="sm" variant="secondary" onClick={() => setRead(v => v + 1)}>{zh ? "重新读取" : "Retry"}</Button>}>
        {message}
      </InlineAlert>}
    </>
  );
}

export function MaterialNoticeBridge() {
  return <><div id="leornian-course-parking" hidden /><Suspense><CourseScope /></Suspense></>;
}

function CourseScope() {
  const scope = useActiveWorkspaceId();
  useLayoutEffect(() => resetCourseScope(scope), [scope]);
  useEffect(() => {
    const controller = new AbortController();
    const seen = new Set<string>();
    let reading = false;
    let connected = Boolean(knownCourseHost(scope)?.actor);
    async function check() {
      if (reading || document.visibilityState !== "visible") return;
      reading = true;
      try {
        if (!connected) {
          const host = knownCourseHost(scope);
          if (host?.connecting) {
            await host.connecting;
          } else {
            // An inbox check may reuse an existing device identity, never create one.
            const session = await fetch("/leornian/session?existing=1", {
              method: "POST",
              signal: controller.signal,
            });
            if (!session.ok) return;
          }
          connected = true;
        }
        const inbox = await fetch("/leornian/v1/notifications?limit=20", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (inbox.status === 401) connected = false;
        if (!inbox.ok) return;
        const rows: Alert[] = await inbox.json();
        const fresh = rows.filter((n) => n.state === "unread" && !seen.has(n.id));
        for (const n of fresh) seen.add(n.id);
        if (fresh.length)
          notify(`有 ${fresh.length} 条教材更新可查看。`, {
            durationMs: 9000,
            action: { label: "查看更新", href: "/programming/notifications" },
          });
      } catch {
        /* The persistent inbox can also be opened while refresh is unavailable. */
      } finally {
        reading = false;
      }
    }
    void check();
    const timer = setInterval(check, 30_000);
    document.addEventListener("visibilitychange", check);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener("visibilitychange", check);
    };
  }, [scope]);
  return null;
}
