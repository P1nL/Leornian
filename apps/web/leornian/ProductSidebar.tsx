"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties, type MouseEvent } from "react";
import { m, useReducedMotion } from "framer-motion";
import { Archive, Briefcase, ChevronsLeft, ChevronsRight, Layers, MessageCircle, Pencil, Plus, Settings } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useAppShell } from "@/context/AppShellContext";
import { useSidebarDrawer } from "@/components/layout/AppShell";
import { SessionMenuItem } from "@/components/sessions/SessionActionsMenu";
import { NavigationRow, Section, Status } from "@/components/sidebar/NavigationPrimitives";
import { PersonalizationNavigation } from "@/components/sidebar/ResourcesNavigation";
import { HomeShelfIcon, PersonalizationShelfIcon } from "@/components/sidebar/ShelfIcons";
import { navVisibleUnderPolicy } from "@/components/sidebar/nav-entries";
import type { SidebarShellProps } from "@/features/ui-layout/types";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { useAuthStatus } from "@/hooks/useAuthStatus";
import { useChatWorkspaces } from "@/hooks/useChatWorkspaces";
import { useDevice } from "@/hooks/useDevice";
import { useSidebarResize } from "@/hooks/useSidebarResize";
import { readingWorkspaceIdOf } from "@/lib/mastery-session";
import { categoryForPath } from "@/lib/navigation";
import { notify } from "@/lib/notifications";
import { sessionWorkspaceId, type SessionSummary } from "@/lib/session-api";
import { navigateTask, scopedUrl } from "@/lib/workspace-scope";
import Tooltip from "@/shared/ui/Tooltip";
import { homeConversationGroup } from "./conversation-history";
import { HomeHistory } from "./HomeHistory";
import { LoadProgress } from "./LoadProgress";
import type { HistoryKind } from "./HistoryGroups";
import { connectLearner, courseHost, courseSidebarState, knownCourseHost, loadCourseSidebar, retryCourseSidebar, subscribeCourseSidebar } from "./course-host";
import { useCourseHash, useOpenCourseLocation } from "./course-navigation";
import { bankHref, newStudyHref, programmingLabels, studyConversationHref, studyHref, workbenchPages } from "./programming-pages";
import { workbenchRoutes } from "./workbench-routes";
import { isCourseHash } from "./pane-route";
import { bankSidebarEvent, type CourseBankSlot, type CourseSnapshot, type StudyFrame } from "./study-contract";
import { ProductWorkspaceSwitcher } from "./ProductWorkspaceSwitcher";
import { useStartupSidebar } from "./PageStage";
import { shelfEase, ShelfModule, SlidingPane } from "./SlidingPane";
import styles from "./ProductSidebar.module.css";

const OrganizedSessionList = dynamic(() => import("@/components/sessions/OrganizedSessionList"), {
  ssr: false, loading: () => <LoadProgress label="Loading history" />,
});
const coursePrefix = "course:";
const isCourseRow = (row: SessionSummary) => row.session_id.startsWith(coursePrefix);

function courseRecords(snapshot: CourseSnapshot | null, fallbackTitle: string) {
  const rows: SessionSummary[] = [];
  const kinds = new Map<string, HistoryKind>();
  const running = new Set<string>();
  if (!snapshot) return { rows, kinds, running };
  const titles = new Map(snapshot.goals.map(goal => [goal.id, goal.title]));
  const turns = new Map(snapshot.turns.map(row => [row.conversation_id, row.turns]));
  const plans = new Map(snapshot.plans.map(plan => [plan.goal_id, plan]));
  const completed = new Set(snapshot.node_progress.map(node => `${node.plan_id}:${node.plan_revision}:${node.node_key}`));
  for (const run of snapshot.runs) {
    if (run.status === "running" || run.status === "queued") running.add(coursePrefix + run.conversation_id);
  }
  for (const conversation of snapshot.conversations) {
    if (conversation.hidden_from_recents || !titles.has(conversation.goal_id)) continue;
    const id = `${coursePrefix}${conversation.id}`;
    const created = Date.parse(conversation.created_at) / 1000;
    const history = turns.get(conversation.id) ?? [];
    const updated = history.reduce((time, turn) => Math.max(time, Date.parse(turn.completed_at ?? turn.created_at) / 1000), created);
    const plan = plans.get(conversation.goal_id);
    const revision = plan?.active;
    const done = plan && revision && revision.revision === plan.latest.revision && revision.document.nodes.length &&
      revision.document.nodes.every(node => completed.has(`${plan.id}:${revision.revision}:${node.key}`));
    kinds.set(id, done ? "completed" : plan ? "planned" : "planning");
    rows.push({ id, session_id: id, title: titles.get(conversation.goal_id) || fallbackTitle,
      created_at: created, updated_at: updated, message_count: history.length, last_message: "",
      preferences: { workspace_mode: "mastery_path" } });
  }
  return { rows, kinds, running };
}

function primaryClick(event: MouseEvent<HTMLAnchorElement>) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

function BankSidebar({ frame, hash, onOpen, label }: {
  frame?: StudyFrame; hash: string; onOpen: (hash: string) => void; label: string;
}) {
  const root = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (!frame || !root.current) return;
    const slot: CourseBankSlot = { element: root.current, hash, open: onOpen };
    frame.bankSidebar = slot;
    frame.dispatchEvent(new Event(bankSidebarEvent));
    return () => {
      if (frame.bankSidebar !== slot) return;
      delete frame.bankSidebar;
      frame.dispatchEvent(new Event(bankSidebarEvent));
    };
  }, [frame, hash, onOpen]);
  return <section aria-label={label} className={styles.bankTree} data-sidebar-load="" ref={root} />;
}

export function ProductSidebar({
  sessions = [], readingCollections, activeSessionId = null, liveSessionIds, loadingSessions = false, showSessions,
  onNewChat, onSelectSession, onRenameSession, onDeleteSession, onOrganizeSession,
}: SidebarShellProps) {
  const { t, i18n } = useTranslation();
  const id = useId();
  const reducedMotion = useReducedMotion();
  const focusAfterToggle = useRef<string>(null);
  const router = useRouter();
  const pathname = usePathname();
  const hash = useCourseHash();
  const openCourse = useOpenCourseLocation();
  const { sidebarCollapsed, setSidebarCollapsed } = useAppShell();
  const { isMobile } = useDevice();
  const collapsed = sidebarCollapsed && !isMobile;
  useLayoutEffect(() => {
    if (!focusAfterToggle.current) return;
    document.getElementById(focusAfterToggle.current)?.focus({ preventScroll: true });
    focusAfterToggle.current = null;
  }, [collapsed]);
  const resize = useSidebarResize(collapsed || isMobile, 280);
  const drawer = useSidebarDrawer();
  const scope = useActiveWorkspaceId();
  const { learningPolicy } = useAuthStatus();
  const { workspaces } = useChatWorkspaces();
  const allowed = learningPolicy?.allowedSurfaces ?? null;
  const chatAllowed = navVisibleUnderPolicy("/chat", allowed);
  const learningAllowed = navVisibleUnderPolicy("/learning", allowed);
  const labels = programmingLabels(i18n.language ?? "en");
  const tools = workbenchPages(t, i18n.language ?? "en", allowed);
  const personalizationAllowed = navVisibleUnderPolicy("/personalization", allowed);
  const tabs = [
    { id: "home", label: t("navigation.home"), icon: HomeShelfIcon, allowed: chatAllowed || learningAllowed },
    { id: "workbench", label: t("navigation.workspace"), icon: Briefcase, allowed: !!tools.length },
    { id: "bank", label: labels.bank, icon: Layers, allowed: chatAllowed },
    { id: "personalization", label: t("navigation.personalization"), icon: PersonalizationShelfIcon, allowed: personalizationAllowed },
  ].filter(tab => tab.allowed);
  const [selection, select] = useState<{ pathname: string; tab: string }>();
  const routeCategory = categoryForPath(pathname);
  const inWorkbench = pathname !== studyHref && (routeCategory === "resources" || routeCategory === "learning" ||
    tools.some(tool => pathname === tool.href || pathname.startsWith(`${tool.href}/`)));
  const routeTab = pathname === bankHref ? "bank" : routeCategory === "personalization" ? "personalization" : inWorkbench ? "workbench" : "home";
  const desired = selection?.pathname === pathname ? selection.tab : routeTab;
  const active = tabs.find(tab => tab.id === desired)?.id ?? tabs[0]?.id;
  const studyId = pathname === studyHref && isCourseHash(hash) ? hash.slice(4).split("?")[0] : "";
  const sidebar = useSyncExternalStore(subscribeCourseSidebar, () => courseSidebarState(scope), () => courseSidebarState(scope));
  const needsCourse = !collapsed && chatAllowed && (active === "home" || active === "bank");
  const startupSidebar = useStartupSidebar(
    (!collapsed && active === "home" && !!showSessions && loadingSessions) ||
    (needsCourse && !sidebar.snapshot && !sidebar.error), isMobile,
  );
  useEffect(() => {
    if (needsCourse) loadCourseSidebar(scope);
  }, [needsCourse, scope]);

  const courseRows = useMemo(() => courseRecords(chatAllowed ? sidebar.snapshot : null, t("navigation.createLearning")),
    [chatAllowed, sidebar.snapshot, t]);
  const readingIds = useMemo(() => new Set(readingCollections?.map(collection => collection.workspace_id)), [readingCollections]);
  const { studyRows, chatRows, kinds, live } = useMemo(() => {
    const studyRows: SessionSummary[] = [];
    const chatRows: SessionSummary[] = [];
    const kinds = new Map(courseRows.kinds);
    const live = new Set([...(liveSessionIds ?? []), ...courseRows.running]);
    for (const row of courseRows.rows) {
      if (learningAllowed || kinds.get(row.session_id) === "planning") studyRows.push(row);
    }
    for (const session of sessions) {
      const group = homeConversationGroup(session, readingIds);
      if (!group || !(group === "planned" ? learningAllowed : chatAllowed)) continue;
      if (!liveSessionIds && session.status === "running") live.add(session.session_id);
      kinds.set(session.session_id, group);
      if (group === "chat") chatRows.push(session);
      else studyRows.push(session);
    }
    return { studyRows, chatRows, kinds, live };
  }, [courseRows, readingIds, sessions, learningAllowed, chatAllowed, liveSessionIds]);

  const tabId = (tab: string, rail = false) => `${id}-${rail ? "rail" : "tab"}-${tab}`;
  const panelId = (tab: string) => `${id}-tabs-${tab}`;
  const toggleId = (rail: boolean) => `${id}-${rail ? "expand" : "collapse"}`;

  function choose(tab: string, rail: boolean, keyboard: boolean) {
    select({ pathname, tab });
    if (rail) {
      if (keyboard) focusAfterToggle.current = tabId(tab);
      setSidebarCollapsed(false);
    }
  }

  const openBank = useCallback((hash: string) => {
    if (!isCourseHash(hash)) return;
    if (location.pathname !== bankHref) {
      courseHost(scope).bankReturn = location.pathname + location.search + location.hash;
      select(undefined);
    }
    drawer?.close();
    openCourse(bankHref + hash);
  }, [drawer, openCourse, scope]);

  async function updateCourse(sessionId: string, title?: string) {
    const host = knownCourseHost(scope);
    const conversationId = sessionId.slice(coursePrefix.length);
    const conversation = courseSidebarState(scope).snapshot?.conversations.find(row => row.id === conversationId);
    if (!host || !conversation) return;
    const renaming = title !== undefined;
    try {
      await connectLearner(host);
      if (knownCourseHost(scope) !== host) return;
      const response = await fetch(renaming ? `/leornian/v1/goals/${conversation.goal_id}`
        : `/leornian/v1/conversations/${conversation.id}/recent-entry`, {
        method: renaming ? "PATCH" : "DELETE",
        headers: renaming ? { "Content-Type": "application/json" } : undefined,
        body: renaming ? JSON.stringify({ title }) : undefined,
      });
      if (!response.ok) throw new Error();
      if (knownCourseHost(scope) === host) retryCourseSidebar(scope);
    } catch {
      notify(renaming ? labels.renameStudyError : labels.archiveStudyError, { tone: "error" });
    }
  }

  function historySection() {
    return <HomeHistory key={scope} study={studyRows} chats={chatRows} enabled={!collapsed}
      status={chatAllowed && sidebar.error && <Status loading={false} error retry={() => retryCourseSidebar(scope)} />}>
      {(rows, view, filter) => {
        const waiting = loadingSessions || (filter !== "chat" && chatAllowed && !sidebar.snapshot && !sidebar.error);
        return waiting && !rows.length ? <Status loading error={false} retry={() => retryCourseSidebar(scope)} /> : (
          <OrganizedSessionList sessions={rows} workspaces={workspaces} timeline={view}
            activeSessionId={studyId ? `${coursePrefix}${studyId}` : activeSessionId} liveSessionIds={live}
            historyDisplay={{ kinds, all: filter === "all" }}
            emptyLabel={filter === "study" ? t("navigation.noLearning") : undefined}
            rowMenu={(row, { rename, close }) => isCourseRow(row) ? <>
              <SessionMenuItem icon={Pencil} label={t("Rename chat")} onClick={() => { close(); rename(); }} />
              <SessionMenuItem icon={Archive} label={t("Archive")} onClick={() => { close(); void updateCourse(row.session_id); }} />
            </> : undefined}
            onSelect={id => {
              drawer?.close();
              if (id.startsWith(coursePrefix)) return openCourse(studyConversationHref(id.slice(coursePrefix.length)));
              const row = chatRows.find(session => session.session_id === id);
              if (row && readingWorkspaceIdOf(row)) {
                return navigateTask(scopedUrl(`/chat/${encodeURIComponent(id)}`, sessionWorkspaceId(row)), router.push);
              }
              return onSelectSession?.(id);
            }}
            onRename={(id, title) => id.startsWith(coursePrefix) ? updateCourse(id, title) : onRenameSession?.(id, title)}
            onDelete={id => onDeleteSession?.(id)}
            onOrganize={(id, patch) => onOrganizeSession?.(id, patch)} />
        );
      }}
    </HomeHistory>;
  }

  function categoryBar(rail: boolean) {
    return <div className={`dt-category-bar${rail ? " is-collapsed" : ""}`}>
      <div role="tablist" aria-label={t("navigation.categories")} aria-orientation={rail ? "vertical" : "horizontal"}>
        {tabs.map((tab, index) => {
          const account = tab.id === "personalization";
          const selected = active === tab.id;
          const animateLabel = selected && !rail && !reducedMotion;
          return <Fragment key={tab.id}>
            {account && index > 0 && <span aria-hidden className="dt-category-divider" />}
            <Tooltip as={account ? "div" : "span"} className={account ? "dt-account-tabs" : undefined}
              label={tab.label} description={account ? t("navigation.accountShelf") : undefined}
              side={rail ? "right" : "bottom"} suppressed={rail !== collapsed || (!rail && selected && !account)}>
              <button type="button" role="tab" id={tabId(tab.id, rail)} aria-label={tab.label}
                aria-selected={selected} aria-controls={!rail && selected ? panelId(tab.id) : undefined}
                tabIndex={selected ? 0 : -1} className={selected ? "is-active" : undefined}
                onClick={event => choose(tab.id, rail, event.detail === 0)} onKeyDown={event => {
                  const forward = event.key === "ArrowRight" || event.key === "ArrowDown";
                  const backward = event.key === "ArrowLeft" || event.key === "ArrowUp";
                  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
                    : forward ? (index + 1) % tabs.length : backward ? (index + tabs.length - 1) % tabs.length : index;
                  if (next === index) return;
                  event.preventDefault();
                  choose(tabs[next].id, rail, true);
                  if (!rail) document.getElementById(tabId(tabs[next].id))?.focus();
                }}>
                {selected && <m.span className="dt-category-pill" aria-hidden layoutId={`${id}-${rail ? "rail" : "shelf"}-pill`}
                  transition={{ duration: reducedMotion ? 0 : 0.22, ease: shelfEase }} />}
                <m.span className={styles.categoryIcon} aria-hidden layout={!rail && !reducedMotion ? "position" : false}
                  transition={{ layout: { duration: 0.22, ease: shelfEase } }}>
                  <tab.icon size={20} strokeWidth={1.6} />
                </m.span>
                <m.span className={styles.categoryLabel} initial={false}
                  animate={{ opacity: selected ? 1 : 0, x: selected || reducedMotion ? 0 : -3 }}
                  transition={{ duration: animateLabel ? 0.17 : 0, delay: animateLabel ? 0.05 : 0, ease: shelfEase }}>
                  {tab.label}
                </m.span>
              </button>
            </Tooltip>
          </Fragment>;
        })}
      </div>
    </div>;
  }

  function footer(rail: boolean) {
    const settings = t("Settings");
    const toggleLabel = t(rail ? "Expand sidebar" : "Collapse sidebar");
    const ToggleIcon = rail ? ChevronsRight : ChevronsLeft;
    const side = rail ? "right" : "top";
    return <footer className={`${styles.footer} ${rail ? "dt-rail-foot" : "dt-sidebar-footer"}`}>
      <ProductWorkspaceSwitcher rail={rail} onChoose={() => drawer?.close()} />
      <Tooltip label={settings} side={side} suppressed={rail !== collapsed}>
        <Link href="/settings/general" className="dt-nav-icon" aria-label={settings} onClick={event => {
          if (primaryClick(event)) drawer?.close();
        }}><Settings size={16} strokeWidth={1.7} aria-hidden /></Link>
      </Tooltip>
      <Tooltip label={toggleLabel} side={side} suppressed={rail !== collapsed}>
        <button id={toggleId(rail)} type="button" className="dt-nav-icon" aria-label={toggleLabel}
          aria-controls={isMobile ? undefined : `${id}-sidebar`} aria-expanded={isMobile ? undefined : !rail}
          onClick={event => {
            if (isMobile) return drawer?.close();
            if (event.detail === 0) focusAfterToggle.current = toggleId(!rail);
            setSidebarCollapsed(!rail);
          }}>
          <ToggleIcon size={17} strokeWidth={1.6} aria-hidden />
        </button>
      </Tooltip>
    </footer>;
  }

  return <aside {...startupSidebar} className={`${styles.sidebar} dt-product-sidebar relative h-dvh shrink-0 bg-[var(--secondary)]`}
    data-open={!collapsed} data-resizing={resize.resizing} style={{ "--sidebar-width": `${resize.width}px` } as CSSProperties}>
    <div className={`${styles.rail} dt-rail absolute inset-y-0 left-0 flex flex-col items-center py-3`} inert={!collapsed}>
      {categoryBar(true)}
      {footer(true)}
    </div>
    <div id={`${id}-sidebar`} className={`${styles.panel} relative z-10 flex h-full flex-col bg-[var(--secondary)] pt-2`} inert={collapsed}>
      {categoryBar(false)}
      <div className="relative min-h-0 w-full flex-1 overflow-hidden">
      {active && <SlidingPane paneKey={active} id={panelId(active)} labelledBy={tabId(active)}
        order={tabs.findIndex(tab => tab.id === active)} enabled={!collapsed}>
      <div className={`dt-category-content h-full overscroll-contain ${active === "home" ? styles.home : "overflow-x-hidden overflow-y-auto"}`}>
        {active === "home" && <><ShelfModule>
          {chatAllowed && <div className={`dt-overview-row${studyId === "new" ? " is-active" : ""}`}>
            <a href={newStudyHref} aria-current={studyId === "new" ? "page" : undefined} onClick={event => {
              if (!primaryClick(event)) return;
              event.preventDefault();
              drawer?.close();
              openCourse(newStudyHref);
            }}><Plus size={16} strokeWidth={1.6} aria-hidden /><span>{t("navigation.createLearning")}</span></a>
          </div>}
          {chatAllowed && <div className={`dt-overview-row${pathname === "/chat" ? " is-active" : ""}`}>
            <Link href="/chat" aria-current={pathname === "/chat" ? "page" : undefined} onClick={event => {
              if (!primaryClick(event)) return;
              event.preventDefault();
              drawer?.close();
              onNewChat?.();
              navigateTask("/chat", router.push);
            }}><MessageCircle size={16} strokeWidth={1.6} aria-hidden /><span>{i18n.language.startsWith("zh") ? "新建聊天" : t("New chat")}</span></Link>
          </div>}
          </ShelfModule>
          {showSessions && historySection()}
        </>}
        {active === "workbench" && <>
          {[
            { title: i18n.language.startsWith("zh") ? "计划与记录" : "Planning & notes",
              paths: [workbenchRoutes.calendar, workbenchRoutes.board, workbenchRoutes.notes] },
            { title: i18n.language.startsWith("zh") ? "学习资料" : "Learning materials",
              paths: [workbenchRoutes.reading, workbenchRoutes.favorites, workbenchRoutes.knowledge, workbenchRoutes.updates] },
          ].map(group => {
            const entries = tools.filter(tool => group.paths.some(path => path === tool.href));
            return entries.length > 0 && <Section key={group.title} title={group.title}>
              <div className="dt-entry-stack">{entries.map(tool =>
                <ShelfModule key={tool.href}><NavigationRow {...tool} /></ShelfModule>)}</div>
            </Section>;
          })}
        </>}
        {active === "bank" && <ShelfModule><div data-sidebar-load="">{sidebar.frame
          ? <BankSidebar frame={sidebar.frame} hash={pathname === bankHref ? hash : ""} onOpen={openBank} label={labels.bank} />
          : <Status loading={!sidebar.error} error={!!sidebar.error} retry={() => retryCourseSidebar(scope)} />}</div></ShelfModule>}
        {active === "personalization" && <ShelfModule><PersonalizationNavigation allowedSurfaces={allowed} /></ShelfModule>}
      </div>
      </SlidingPane>}
      </div>
      {footer(false)}
      {!isMobile && <div role="separator" aria-label={t("Resize sidebar")} aria-orientation="vertical"
        aria-valuemin={resize.min} aria-valuemax={resize.max} aria-valuenow={resize.width} tabIndex={0} {...resize.handleProps}
        className="group/resize absolute inset-y-0 -right-1 z-30 w-2 touch-none cursor-col-resize outline-none max-md:hidden">
        <div className={`mx-auto h-full w-0.5 transition-colors group-hover/resize:bg-[var(--ring)] group-focus-visible/resize:bg-[var(--ring)] ${resize.resizing ? "bg-[var(--ring)]" : "bg-transparent"}`} />
      </div>}
    </div>
  </aside>;
}
