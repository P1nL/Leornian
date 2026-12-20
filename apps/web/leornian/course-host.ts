import { panePath } from "./pane-route";
import { createSingleFlight } from "@/lib/single-flight";
import type { CourseReadCache, CourseSnapshot, StudyFrame } from "./study-contract";

type CourseSidebarState = {
  frame?: StudyFrame;
  snapshot: CourseSnapshot | null;
  error: string;
};
const emptySidebar: CourseSidebarState = { snapshot: null, error: "" };
const sidebarListeners = new Set<() => void>();
const idleSource = `${panePath}?view=idle#/c/new`;

// The local single-user bridge is shared by course pages and settings. Its
// document stays in this tab; nothing here is persisted or shared across workspaces.
type CourseHost = {
  scope: string;
  actor?: string;
  connecting?: Promise<string>;
  frame?: StudyFrame;
  readCache?: CourseReadCache;
  sidebar?: CourseSidebarState;
  bankReturn?: string;
  directory?: string;
  readingDirectory?: () => Promise<string>;
};
let current: CourseHost | undefined;
export function resetCourseScope(scope: string) {
  if (current && current.scope !== scope) {
    current.frame?.remove();
    current = undefined;
    notifyCourseSidebar();
  }
}
export function courseHost(scope: string): CourseHost {
  resetCourseScope(scope);
  return current ??= { scope };
}
export function knownCourseHost(scope: string) {
  return current?.scope === scope ? current : undefined;
}

function notifyCourseSidebar() {
  for (const listener of sidebarListeners) listener();
}

export function subscribeCourseSidebar(listener: () => void) {
  sidebarListeners.add(listener);
  return () => { sidebarListeners.delete(listener); };
}

export function courseSidebarState(scope: string) {
  return knownCourseHost(scope)?.sidebar ?? emptySidebar;
}

function updateSidebar(host: CourseHost, state: CourseSidebarState) {
  if (host !== current) return;
  const previous = host.sidebar;
  if (previous?.snapshot === state.snapshot && previous.error === state.error && previous.frame === state.frame) return;
  host.sidebar = state;
  notifyCourseSidebar();
}

export function loadCourseSidebar(scope: string) {
  const host = courseHost(scope);
  if (host.frame) return;
  void connectLearner(host).then(() => {
    const parking = document.getElementById("leornian-course-parking");
    if (host !== current || !parking || host.frame) return;
    parkCourseFrame(host, parking);
  }, (error: Error) => updateSidebar(host, { snapshot: null, error: error.message }));
}

export function retryCourseSidebar(scope: string) {
  const host = knownCourseHost(scope);
  if (host?.frame?.retrySidebar) host.frame.retrySidebar();
  else loadCourseSidebar(scope);
}
export function connectLearner(host: CourseHost): Promise<string> {
  if (host.actor) return Promise.resolve(host.actor);
  return host.connecting ??= (async () => {
    const r = await fetch("/leornian/session", { method: "POST", cache: "no-store" });
    if (!r.ok) throw new Error((await r.json()).message || "无法连接本机学习空间。");
    return host.actor = (await r.json()).actor.id as string;
  })().finally(() => { delete host.connecting; });
}
export function readDirectory(host: CourseHost) {
  host.readingDirectory ??= createSingleFlight(async () => {
    await connectLearner(host);
    const r = await fetch("/leornian/environment-location", { cache: "no-store" });
    const value = await r.json();
    if (!r.ok) throw new Error(value.message);
    return host.directory = value.directory as string;
  });
  return host.readingDirectory();
}
export function showPane(frame: HTMLIFrameElement, view: string, hash: string) {
  const child = frame.contentWindow;
  if (!child || child.location.pathname !== panePath) return;
  const search = `?view=${view}`;
  if (child.location.search === search && child.location.hash === hash) return;
  child.history.replaceState(child.history.state, "", panePath + search + hash);
  child.dispatchEvent(new Event("popstate"));
}
// TypeScript's DOM library does not yet include the state-preserving move API.
function moveFrame(parent: HTMLElement, frame: HTMLIFrameElement) {
  const target = parent as HTMLElement & { moveBefore?: (node: Node, before: Node | null) => void };
  if (!target.moveBefore || !target.isConnected || !frame.isConnected) return false;
  target.moveBefore(frame, null);
  return true;
}
export function mountCourseFrame(host: CourseHost, slot: HTMLElement, source: string) {
  const el = host.frame ??= document.createElement("iframe") as StudyFrame;
  if (host.actor) {
    if (host.readCache?.actorId !== host.actor) host.readCache = { actorId: host.actor, entries: new Map() };
    el.courseReadCache = host.readCache;
  }
  el.publishSidebar = (snapshot, error) => {
    if (host.frame === el)
      updateSidebar(host, { frame: el, snapshot: snapshot?.actor.id === host.actor ? snapshot : null, error });
  };
  if (!moveFrame(slot, el)) { el.src = source; slot.append(el); }
  updateSidebar(host, { frame: el, snapshot: host.readCache?.snapshot ?? null, error: "" });
  return el;
}

function parkCourseFrame(host: CourseHost, parking: HTMLElement) {
  const frame = mountCourseFrame(host, parking, idleSource);
  frame.title = "Learning data";
  showPane(frame, "idle", "#/c/new");
}

export function releaseCourseFrame(host: CourseHost, slot: HTMLElement, el: HTMLIFrameElement) {
  if (el.parentElement !== slot) return;
  const parking = document.getElementById("leornian-course-parking");
  if (host === current && parking) parkCourseFrame(host, parking);
  else {
    el.remove();
    if (host.frame === el) delete host.frame;
  }
}
