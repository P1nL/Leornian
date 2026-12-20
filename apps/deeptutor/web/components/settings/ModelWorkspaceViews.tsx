"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { Check, FlaskConical, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import ProviderIcon from "@/components/common/ProviderIcon";
import { EditableRegistryName, registryButton, registryPrimary } from "./RegistryControls";
import { workspaceCardClass } from "./WorkspaceShell";
import { subPanelClass } from "./shared";

type ModelIdentity = { provider?: string; providerName: string; modelId?: string };

export function ModelCard({ provider, providerName, label, modelId, defaultLabel, badge, selected, disabled, onSelect }: ModelIdentity & {
  label: string; defaultLabel?: string; badge?: string; selected: boolean; disabled?: boolean; onSelect: () => void;
}) {
  return <button type="button" disabled={disabled} aria-pressed={selected} onClick={onSelect}
    aria-label={`${providerName} ${label}${modelId ? ` ${modelId}` : ""}`} className={workspaceCardClass(selected)}>
    <span className="flex items-center gap-2">
      <ProviderIcon provider={provider || "custom"} size={15} />
      <span className="min-w-0 flex-1 truncate text-[14px] font-medium">{label}</span>
      {defaultLabel && <span className="inline-flex shrink-0 items-center gap-0.5 text-[11px] text-[var(--primary)]">
        <Check size={13} />{defaultLabel}
      </span>}
    </span>
    <span className="mt-1 flex items-center gap-1.5 pl-[23px] text-[12px] text-[var(--muted-foreground)]">
      <span className="max-w-[45%] truncate">{providerName}</span>
      {modelId && <><span aria-hidden>·</span><span className="truncate">{modelId}</span></>}
    </span>
    {badge && <span className="mt-1.5 ml-[23px] inline-flex rounded-md bg-[color-mix(in_srgb,var(--muted)_70%,transparent)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">{badge}</span>}
  </button>;
}

export function AddModelSurface({ title, children, disabled, action, onCreate, onCancel, busy }: {
  title: string; children: ReactNode; disabled: boolean; action: string; onCreate: () => void; onCancel: () => void; busy?: boolean;
}) {
  const { t } = useTranslation();
  return <section aria-label={title} className={`min-w-0 p-5 ${subPanelClass}`}>
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h3 className="text-base font-semibold">{title}</h3>
      <Link href="/settings/connections" className="shrink-0 text-[13px] text-[var(--muted-foreground)] underline underline-offset-4 transition-colors hover:text-[var(--foreground)]">
        {t("Manage providers")}
      </Link>
    </div>
    {children}
    <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-[color-mix(in_srgb,var(--border)_70%,transparent)] pt-4">
      <button type="button" disabled={disabled} onClick={onCreate} className={registryPrimary}>{action}</button>
      <button type="button" disabled={busy} onClick={onCancel} className={registryButton}>{t("Cancel")}</button>
    </div>
  </section>;
}

export function ModelEditorSurface({ title, name, renameLabel, onRename, provider, providerName, modelId, saved, children }: ModelIdentity & {
  title: string; name: string; renameLabel: string; onRename: (value: string) => void; saved: boolean; children: ReactNode;
}) {
  const { t } = useTranslation();
  return <section aria-label={t("Model settings")}
    className="min-w-0 overflow-clip rounded-2xl border border-[color-mix(in_srgb,var(--primary)_35%,var(--border))]">
    <header className="sticky top-14 z-10 border-b border-[var(--border)] bg-[color-mix(in_srgb,var(--primary)_4%,var(--background))] px-4 py-5 sm:px-6 lg:top-0">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-[12px]">
        <span className="font-medium text-[var(--primary)]">{t("Currently configuring")}</span>
        <span className="text-[var(--muted-foreground)]">{title}</span>
        {!saved && <span className="text-[var(--muted-foreground)]">· {t("Not saved")}</span>}
      </div>
      <EditableRegistryName name={name} label={renameLabel} onChange={onRename} />
      <div className="mt-2 flex items-center gap-2 text-[13px] text-[var(--muted-foreground)]">
        <ProviderIcon provider={provider || "custom"} size={16} />
        <span className="break-all">{providerName}</span>
      </div>
      {modelId && <p className="mt-2 break-all font-mono text-[12px] text-[var(--muted-foreground)]">{modelId}</p>}
    </header>
    <div className="space-y-6 p-4 sm:p-6">{children}</div>
  </section>;
}

export function ModelFields({ children }: { children: ReactNode }) {
  return <div className="grid gap-x-5 gap-y-4 lg:grid-cols-2">{children}</div>;
}

export function ModelTestSurface({ title, modelId, running, disabled, action, onTest, children }: {
  title: string; modelId: string; running: boolean; disabled: boolean; action: string; onTest: () => void; children: ReactNode;
}) {
  const { t } = useTranslation();
  return <section aria-label={t("Model connection test")} className={`space-y-3 p-4 ${subPanelClass}`}>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0">
        <p className="text-sm font-medium">{title}</p>
        <p className="mt-1 break-all text-xs text-[var(--muted-foreground)]">{modelId}</p>
      </div>
      <button type="button" disabled={disabled} onClick={onTest}
        className="inline-flex min-h-9 items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 text-xs font-medium hover:bg-[var(--accent)] disabled:opacity-40">
        {running ? <Loader2 size={15} className="animate-spin" /> : <FlaskConical size={15} />}
        {running ? t("Testing model…") : action}
      </button>
    </div>
    {children}
  </section>;
}
