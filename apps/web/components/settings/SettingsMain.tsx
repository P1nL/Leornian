"use client";

import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Menu, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import Modal from "@/components/common/Modal";
import Tooltip from "@/shared/ui/Tooltip";
import SettingsNav from "@/leornian/SettingsNavigation";
import { SETTINGS_RETURN_KEY } from "./SettingsReturnTracker";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { browserStorage } from "@/shared/storage";
import { SettingsDocument } from "@/leornian/SettingsDocument";
import { ProviderActionHost, SettingsSaveStatus } from "@/leornian/SettingsSaveStatus";
import { settingsLink, useSettingsLocation } from "@/leornian/settings-location";
import "@/leornian/settings-drawer.css";

const focusable = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), iframe, [tabindex="0"]';
const control = "inline-flex h-10 w-10 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-40";

export default function SettingsMain({ children, onDismiss }: { children?: ReactNode; onDismiss?: () => void }) {
  const { t } = useTranslation();
  const router = useRouter();
  const location = useSettingsLocation();
  const [actionHost, setActionHost] = useState<HTMLDivElement | null>(null);
  const providerEditor = location?.target.key === "connections" &&
    !!new URLSearchParams(location.sections.connections?.search).get("provider");
  const { hasUnsavedChanges, autoSavePending, saveDraft, saving, applying, toast, setActiveSection, tourStepIndex } = useSettings();
  const [active, setActive] = useState(location?.target.key ?? "general");
  const [exit, setExit] = useState<"open" | "waiting" | "confirm" | "closing">("open");
  const closing = exit === "closing";
  const [mobileOpen, setMobileOpen] = useState(false);
  const [leaveFailed, setLeaveFailed] = useState(false);
  const closeButton = useRef<HTMLButtonElement>(null);
  const shell = useRef<HTMLDivElement>(null);
  const titleId = useId();

  const dismiss = useCallback(() => {
    if (onDismiss) return onDismiss();
    const stored = browserStorage.readRaw("session", SETTINGS_RETURN_KEY);
    router.push(stored?.startsWith("/") && !stored.startsWith("//") && !stored.startsWith("/settings") ? stored : "/");
  }, [onDismiss, router]);
  if (exit === "waiting" && !saving && !applying && !autoSavePending) {
    setExit(hasUnsavedChanges ? "confirm" : "closing");
  }

  useEffect(() => { closeButton.current?.focus({ preventScroll: true }); }, []);
  useLayoutEffect(() => {
    if (!closing) return;
    if (!onDismiss || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
      dismiss();
      return;
    }
    const slide = shell.current?.getAnimations?.().find(animation =>
      "transitionProperty" in animation && animation.transitionProperty === "transform");
    if (!slide) {
      dismiss();
      return;
    }
    let current = true;
    const finish = () => { if (current) dismiss(); };
    void slide.finished.then(finish, finish);
    return () => { current = false; };
  }, [closing, dismiss, onDismiss]);
  const requestClose = () => {
    closeButton.current?.focus({ preventScroll: true });
    setLeaveFailed(false);
    setExit("waiting");
  };
  const followSection = useCallback((key: string) => {
    setActive(key);
    setActiveSection(key);
  }, [setActiveSection]);

  return <div data-settings-drawer data-closing={closing}
    onClickCapture={event => {
      const anchor = settingsLink(event);
      if (!anchor || !location) return;
      event.preventDefault();
      location.navigate(anchor.href);
    }}
    onMouseDown={event => { if (event.target === event.currentTarget && !saving && !closing) requestClose(); }}>
    <div ref={shell} data-settings-shell role="dialog" aria-modal="true" aria-labelledby={titleId} inert={closing}
      onKeyDown={event => {
        if (event.defaultPrevented || !(event.target instanceof Element) ||
            event.target.closest('[role="dialog"]') !== event.currentTarget) return;
        if (event.key === "Escape" && !(tourStepIndex >= 0)) {
          event.stopPropagation();
          if (event.target instanceof HTMLOptionElement ||
              (event.target instanceof HTMLSelectElement && CSS.supports("selector(select:open)") && event.target.matches(":open"))) return;
          if (!saving && !closing) requestClose();
        }
        if (event.key !== "Tab") return;
        const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(focusable))
          .filter(element => element.getClientRects().length && !element.closest("[inert]"));
        const edge = event.shiftKey ? controls[0] : controls.at(-1);
        if (edge && document.activeElement === edge) {
          event.preventDefault();
          (event.shiftKey ? controls.at(-1) : controls[0])?.focus();
        }
      }}>
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-border/60 px-4 py-1.5 md:px-5">
        <div className="flex min-w-0 items-center gap-2">
          <button type="button" aria-label={t("Settings sections")} aria-expanded={mobileOpen}
            className={`${control} md:hidden`} onClick={() => setMobileOpen(true)}><Menu size={19} /></button>
          <h1 id={titleId} className="text-base font-semibold">{t("Settings")}</h1>
        </div>
        <div className="flex min-w-0 items-center gap-2">
        {!providerEditor && <SettingsSaveStatus />}
        <Tooltip label={t("Back to app")}>
        <button ref={closeButton} type="button" aria-label={t("Back to app")}
          disabled={saving || exit === "waiting" || closing} className={control} onClick={requestClose}><X size={19} /></button>
        </Tooltip>
        </div>
      </header>
      <div className="flex min-h-0 flex-1">
        <aside className="hidden w-[min(248px,28vw)] shrink-0 flex-col border-r border-border/60 bg-[color-mix(in_srgb,var(--muted)_25%,var(--background))] pt-4 md:flex">
          <SettingsNav activeSection={active} />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col overflow-clip">
          <ProviderActionHost.Provider value={providerEditor ? actionHost : null}>
            {location ? <SettingsDocument onSection={followSection} /> : children}
          </ProviderActionHost.Provider>
          <div ref={setActionHost} className="max-h-[35dvh] shrink-0 overflow-y-auto" />
        </div>
      </div>
      <Modal isOpen={mobileOpen} onClose={() => setMobileOpen(false)} title={t("Settings sections")} width="sm">
        <div className="flex h-[70dvh] flex-col pt-3"><SettingsNav activeSection={active} onNavigate={() => setMobileOpen(false)} /></div>
      </Modal>
      <Modal isOpen={exit === "confirm"} onClose={() => { if (!saving) setExit("open"); }}
        title={t("Keep your changes?")} width="sm">
        <div className="space-y-5 p-5">
          {leaveFailed && <p role="alert" className="text-sm text-red-600 dark:text-red-400">{toast}</p>}
          <p className="text-sm leading-relaxed text-muted-foreground">
            {t("Save a draft before leaving. You can return and apply it later; your current settings will keep working.")}
          </p>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" disabled={saving} onClick={() => setExit("open")}
              className="rounded-lg border border-border px-3 py-2 text-sm">{t("Keep editing")}</button>
            <button type="button" disabled={saving} onClick={async () => {
              const saved = await saveDraft();
              if (saved === null) return;
              if (saved) setExit("closing");
              else setLeaveFailed(true);
            }} className="rounded-lg bg-foreground px-3 py-2 text-sm text-background disabled:opacity-40">
              {t("Save draft and return")}
            </button>
          </div>
          <button type="button" disabled={saving} onClick={() => setExit("closing")}
            className="text-xs text-muted-foreground underline underline-offset-4">{t("Leave without saving")}</button>
        </div>
      </Modal>
    </div>
    {location && children}
  </div>;
}
