"use client";

import { useLayoutEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { useReducedMotion } from "framer-motion";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import SettingsPageContent from "@/components/settings/SettingsPageContent";
import { SettingsLoadStatusBanner } from "@/components/settings/SettingsLoadStatusBanner";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { CourseSettingsExtras } from "./CourseSettingsExtras";
import { ModelManagementLinks } from "./SettingsPreferences";
import { SettingSection } from "@/components/settings/shared";
import { PendingSetting, SettingsLinkRow } from "./SettingsRows";
import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { RouteHandbook } from "./RouteHandbook";
import { useCopy } from "./CourseSettings";
import { availableSettings, settingsItems, settingTargets } from "./settings-groups";
import { SettingsSectionKey, useSettingsLocation } from "./settings-location";
import { slideEase } from "./slide";
import { LoadProgress } from "./LoadProgress";

const Profile = dynamic(() => import("./SettingsProfile"));
const Workspace = dynamic(() => import("./SettingsWorkspace"));
const Materials = dynamic(() => import("./SettingsMaterials"));
const System = dynamic(() => import("./SettingsSystem"));
const Help = dynamic(() => import("./SettingsSystem").then(module => module.SettingsHelp));
const Diagnostics = dynamic(() => import("./SettingsSystem").then(module => module.Diagnostics));

export function SettingsDocument({ onSection }: { onSection: (key: string) => void }) {
  const { t, i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const access = useSettingsAccess();
  const { settingsLoading, settingsError } = useSettings();
  const scope = useActiveWorkspaceId();
  const c = useCopy();
  const navigation = useSettingsLocation()!;
  const { key, revision, detail } = navigation.target;
  const { groups, agents } = availableSettings(access);
  const owner = (id: string) => groups.find(group =>
    group.key === id || group.inline.includes(id) || group.details.includes(id));
  const requestedGroup = owner(key);
  const available = Boolean(requestedGroup);
  const selected = requestedGroup ?? groups[0];
  const current = selected.details.includes(key) ? key : selected.key;
  const ready = access.resolved && !settingsLoading;
  const reduced = useReducedMotion();
  const stack = useRef<HTMLDivElement>(null);
  const [visited, setVisited] = useState<string[]>([]);
  if (ready && !visited.includes(current)) setVisited([...visited, current]);
  const [workspaceActions, setWorkspaceActions] = useState<HTMLDivElement | null>(null);
  const index = groups.indexOf(selected);
  const previous = useRef({ id: current, index });
  const active = useRef<Animation[]>([]);
  const pages = visited.filter(id => owner(id));
  const title = (id: string) => settingsItems[id]?.[zh ? 0 : 1] ?? t(agents.find(agent => agent.key === id)?.label ?? id);

  useLayoutEffect(() => {
    if (!ready) return;
    onSection(available ? key : current);
  }, [ready, key, current, onSection, available]);

  useLayoutEffect(() => {
    const root = stack.current;
    if (!root || !ready) return;
    const next = root.querySelector<HTMLElement>(`[data-settings-view="${current}"]`)!;
    let old = root.querySelector<HTMLElement>(`[data-settings-view="${previous.current.id}"]`);
    const previousIndex = previous.current.index;
    previous.current = { id: current, index };
    const vertical = index !== previousIndex;
    const sign = vertical ? Math.sign(index - previousIndex) : current === selected.key ? -1 : 1;
    const distance = vertical ? root.clientHeight : root.clientWidth;
    const offset = (node: HTMLElement) => {
      const rect = node.getBoundingClientRect(), parent = root.getBoundingClientRect();
      return vertical ? rect.top - parent.top : rect.left - parent.left;
    };
    const returning = !next.hidden && next.hasAttribute("data-visited");
    if (!returning && active.current.length) {
      const visible = Array.from(root.querySelectorAll<HTMLElement>("[data-settings-view]:not([hidden])"));
      old = visible.find(node => node !== next && offset(node) * sign < 0 && Math.abs(offset(node)) < distance / 2) ?? old;
    }
    const from = old && !old.hidden ? offset(old) : 0;
    const start = returning ? offset(next) : sign * distance + Math.min(0, from * sign) * sign;
    next.setAttribute("data-visited", "");
    active.current.forEach(animation => animation.cancel());
    active.current = [];
    for (const view of root.querySelectorAll<HTMLElement>("[data-settings-view]")) view.hidden = view !== next;
    if (!old || old === next || reduced || !distance || !next.animate) return;
    old.hidden = false;
    const move = (node: HTMLElement, origin: number, target: number) =>
      node.animate([origin, target].map(value => ({ transform: `translate${vertical ? "Y" : "X"}(${value}px)` })),
        { duration: 300, easing: slideEase, fill: "both" });
    const incoming = move(next, start, 0);
    const outgoing = move(old, start - sign * distance, -sign * distance);
    active.current = [incoming, outgoing];
    void incoming.finished.then(() => {
      if (active.current[0] !== incoming) return;
      old.hidden = true;
      active.current = [];
      incoming.cancel();
      outgoing.cancel();
    }, () => {});
  }, [current, ready, reduced, index, selected.key]);

  useLayoutEffect(() => () => {
    active.current.forEach(animation => animation.cancel());
    active.current = [];
  }, []);

  const focus = detail ? new URLSearchParams(navigation.sections[key]?.search).get("focus") : null;
  useLayoutEffect(() => {
    const view = stack.current?.querySelector<HTMLElement>(`[data-settings-view="${current}"]`);
    if (!view || !ready || !available || (!focus && (key === current || key === "task-models"))) return;
    let row: HTMLElement | undefined;
    const locate = () => {
      if (focus) for (const fold of view.querySelectorAll<HTMLDetailsElement>("details[data-settings-expand]")) {
        if (fold.dataset.settingsExpand?.split("|").includes(focus)) fold.open = true;
      }
      const local = settingTargets.find(target => target[2] === focus)?.[1];
      row = focus ? Array.from(view.querySelectorAll<HTMLElement>("[data-setting-title], h2, h3"))
        .find(item => [focus, local, t(focus)].includes(item.dataset.settingTitle ?? item.textContent?.trim() ?? ""))
        : view.querySelector<HTMLElement>(`[data-settings-section="${key}"]`) ?? undefined;
      if (!row) return false;
      for (let details = row.closest("details"); details; details = details.parentElement?.closest("details") ?? null) {
        details.open = true;
      }
      view.scrollTop += row.getBoundingClientRect().top - view.getBoundingClientRect().top - 24;
      if (focus) row.setAttribute("data-settings-highlight", "");
      return true;
    };
    const observer = new MutationObserver(() => { if (locate()) observer.disconnect(); });
    if (!locate()) observer.observe(view, { childList: true, subtree: true });
    return () => { observer.disconnect(); row?.removeAttribute("data-settings-highlight"); };
  }, [current, focus, key, ready, revision, t, available]);

  return <>
    {ready || settingsError ? <SettingsLoadStatusBanner /> : <LoadProgress label={t("Loading...")} />}
    <div ref={stack} className="relative min-h-0 flex-1 overflow-clip">
      {ready && pages.map(id => {
        const group = owner(id)!;
        const home = id === group.key;
        const label = zh ? group.zh : t(group.en);
        const sectionContent = (name: string) => {
          switch (name) {
            case "memory": return <Profile key={scope} />;
            case "handbook": return <RouteHandbook key={scope} copy={c} />;
            case "capabilities": return <CourseSettingsExtras section={name} />;
            case "workspace": return <Workspace key={scope} actions={workspaceActions} />;
            case "network": return <System key={scope} pages={group.details} />;
            case "status": return <>
              <Diagnostics key={scope} />
              <details className="dt-preferences-advanced">
                <summary>{c("工作区运行详情与服务检查", "Workspace details and service checks")}</summary>
                <SettingsPageContent section="status" />
              </details>
            </>;
            case "help": return <Help />;
            case "knowledge": return <Materials key={scope} parser={<SettingsPageContent section="knowledge" />}
              attachments={group.inline.includes("attachments") && section("attachments")} />;
            default: return <>
              {name === "data-migration" && <SettingSection title={c("备份与迁移", "Backup & migration")}>
                <PendingSetting title={c("完整备份与恢复", "Full backup and restore")}
                  description={c("下方支持按工作区迁移、导出和导入课程对话。", "Use workspace transfers and course transcript exports and imports below.")} />
              </SettingSection>}
              <SettingsPageContent section={name} />
              {(name === "data-migration" || name === "archive") && <CourseSettingsExtras section={name} />}
            </>;
          }
        };
        const section = (name: string): React.ReactNode => (
          <section key={name} data-settings-section={name} id={`settings-section-${name}`} aria-label={title(name)}>
            <SettingsSectionKey.Provider value={name} key={navigation.sections[name]?.instance ?? 0}>
              {sectionContent(name)}
            </SettingsSectionKey.Provider>
          </section>
        );
        const customHome = ["learning", "materials", "system", "data"].includes(id);
        return <div key={id} data-settings-scroll data-settings-view={id}
          inert={id !== current} aria-hidden={id !== current} className="absolute inset-0 overflow-y-auto overflow-x-hidden overscroll-contain bg-background">
          <div className={`dt-preferences-content${home ? " dt-preferences-index" : ""}${customHome ? " dt-settings-group" : ""}`}>
            {home ? <div className="mb-5 flex flex-wrap items-center justify-between gap-3 px-3">
              <h2 className="text-xl font-semibold" data-tour="tour-page-heading">{label}</h2>
              {id === "services" && <ModelManagementLinks pages={group.details} />}
              {id === "data" && group.inline.includes("workspace") && <div ref={setWorkspaceActions} />}
            </div> :
              id !== "connections" && <button type="button" className="dt-preferences-back" onClick={() => navigation.navigate(`/settings/${group.key}`)}>
                <ArrowLeft size={16} />{label}
              </button>}
            {current === id && !available && <p role="status">{t("This settings page is unavailable.")}</p>}
            {id === "learning" && group.details.includes("memory") &&
              <SettingSection title={c("个性化学习", "Personalized learning")}>
                <SettingsLinkRow page="memory" description={c("查看学习偏好、已记住的信息和能力证据。", "Review preferences, memories and evidence of learning.")} />
                <PendingSetting title={c("自动完善学习画像", "Automatically update my profile")} />
                <PendingSetting title={c("使用学习画像辅助教学", "Use my profile for teaching")} />
                {group.details.includes("handbook") && <SettingsLinkRow page="handbook" />}
              </SettingSection>}
            {home ? group.inline.filter(name => name !== "attachments" || !group.inline.includes("knowledge")).map(section) : section(id)}
            {id === "learning" && group.details.includes("progress") &&
              <SettingSection title={c("学习记录", "Learning records")}><SettingsLinkRow page="progress" /></SettingSection>}
            {id === "data" && <SettingSection title={c("数据管理", "Data management")}>
              {group.details.map(page => <SettingsLinkRow key={page} page={page} />)}
            </SettingSection>}
            {home && !customHome && id !== "services" && group.details.map(name => (
              <div key={name}>
                {name === agents[0]?.key && <h3 className="mb-2 mt-7 px-3 text-sm font-semibold">{zh ? "子智能体" : "Agents"}</h3>}
                <div className="dt-preferences-row">
                <button type="button" data-tour={`tour-nav-${name}`} onClick={() => navigation.navigate(`/settings/${name}`)}>
                  {title(name)}<ChevronRight size={16} aria-hidden />
                </button>
                </div>
              </div>
            ))}
          </div>
        </div>;
      })}
    </div>
  </>;
}
