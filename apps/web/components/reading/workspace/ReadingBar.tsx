"use client";

import "./reading-bar.css";

import {
  Expand,
  FileText,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  TextQuote,
} from "lucide-react";
import { useCallback, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { isDocumentReader, visibleTopics } from "@/leornian/reading-library";
import { scopedUrl } from "@/lib/workspace-scope";
import Link from "next/link";
import Tooltip from "@/shared/ui/Tooltip";
import { FeatureCrumb, InstanceCrumb, type CrumbItem } from "@/components/layout/LocationCrumbs";
import { useShelfFeature } from "@/components/sidebar/PageBar";
import { fetchReadingCollectionIndex, type ReadingWorkspaceTab } from "@/lib/reading-workspace-api";
import { READING_HOME, readingCollectionRoute } from "@/lib/learning-routes";
import type { WorkspaceMenuItem } from "@/components/reading/workspace-menu-context";
import { PageToolButtons } from "./ReadAloudButton";
import { WorkspaceMenu } from "./WorkspaceMenu";

const ICON_BUTTON =
  "flex size-7 shrink-0 items-center justify-center rounded-md transition hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent";

export function BarButton({
  label,
  onClick,
  active = false,
  disabled = false,
  pressed,
  expanded,
  children,
}: {
  label: string;
  onClick: () => void;
  active?: boolean;
  disabled?: boolean;
  pressed?: boolean;
  expanded?: boolean;
  children: ReactNode;
}) {
  return (
    <Tooltip label={label}>
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-label={label}
        aria-pressed={pressed}
        aria-expanded={expanded}
        className={`${ICON_BUTTON} ${
          active
            ? "text-[var(--primary)]"
            : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
        }`}
      >
        {children}
      </button>
    </Tooltip>
  );
}

export function ReadingBar({
  backHref,
  collectionId,
  title,
  onRename,
  onAdd,
  documents,
  activeDocumentId,
  onSwitchDocument,
  navigatorOpen,
  onToggleNavigator,
  docSlot,
  notice,
  materialReady,
  busy,
  onReferencePage,
  learning,
  onToggleLearning,
  menuSections,
  collection,
  companionOpen,
  onToggleCompanion,
}: {
  backHref: string;
  collectionId: string;
  title: string;
  onRename: () => void;
  onAdd: () => void;
  documents: ReadingWorkspaceTab[];
  activeDocumentId: string | null;
  onSwitchDocument: (tab: ReadingWorkspaceTab) => void;
  navigatorOpen: boolean;
  onToggleNavigator: () => void;
  docSlot: (node: HTMLDivElement | null) => void;
  notice?: string | null;
  materialReady: boolean;
  busy: boolean;
  onReferencePage: () => void;
  learning: boolean;
  onToggleLearning: () => void;
  menuSections: Parameters<typeof WorkspaceMenu>[0]["sections"];
  collection: WorkspaceMenuItem[];
  companionOpen: boolean;
  onToggleCompanion: () => void;
}) {
  const { t } = useTranslation();
  const feature = useShelfFeature(READING_HOME);
  const loadCollections = useCallback(
    async (): Promise<CrumbItem[]> =>
      visibleTopics(await fetchReadingCollectionIndex()).map((collection) => ({
        id: collection.workspace_id,
        label: collection.title || t("Untitled collection"),
        href: readingCollectionRoute(collection.workspace_id),
      })),
    [t],
  );
  const documentItems = useCallback(
    async (): Promise<CrumbItem[]> =>
      documents.map((tab) => ({
        id: tab.material.material_id,
        label: tab.material.title || tab.material.filename,
        icon: FileText,
      })),
    [documents],
  );
  const activeDocument = documents.find((tab) => tab.material.material_id === activeDocumentId);
  return (
    <header className="dt-reading-bar flex h-12 min-w-0 shrink-0 items-center gap-1 bg-[var(--background)] px-3">
      {/* The outline opens on the left, so its switch lives on the left. */}
      <BarButton
        label={navigatorOpen ? t("Collapse contents") : t("Expand contents")}
        onClick={onToggleNavigator}
        active={navigatorOpen}
        expanded={navigatorOpen}
      >
        {navigatorOpen ? <PanelLeftClose size={14} /> : <PanelLeftOpen size={14} />}
      </BarButton>
      <nav aria-label={t("navigation.location")} className="dt-reading-crumbs ml-0.5 flex min-w-0 shrink items-center">
        {feature && <span className="dt-reading-feature hidden md:contents"><FeatureCrumb section={feature.section} page={feature.page} /></span>}
        {isDocumentReader(collectionId) ? <>
          <Link href={scopedUrl(READING_HOME)} className="shrink-0 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted">
            {t("Material library")}
          </Link>
          <span className="min-w-0 truncate px-1 text-xs font-medium">{activeDocument?.material.title || title}</span>
        </> : <>
        <span className="dt-reading-collection hidden min-w-0 max-w-[220px] shrink-[2] items-center md:inline-flex">
          <InstanceCrumb
            label={title || t("Untitled collection")}
            menuLabel={t("Collections")}
            currentId={collectionId}
            load={loadCollections}
            onRename={onRename}
            all={{ label: t("Open folder"), href: backHref }}
          />
        </span>
        <span className="flex min-w-0 shrink items-center">
          <InstanceCrumb
            label={activeDocument?.material.title || activeDocument?.material.filename || t("Immersive reading")}
            icon={FileText}
            menuLabel={t("Materials in this collection")}
            currentId={activeDocumentId}
            load={documentItems}
            onSelect={(item) => {
              const tab = documents.find((candidate) => candidate.material.material_id === item.id);
              if (tab) onSwitchDocument(tab);
            }}
            create={{ label: t("Add material"), onSelect: onAdd }}
          />
        </span>
        </>}
      </nav>
      {/* The open document's place, history and bookmark render here. */}
      <div ref={docSlot} className="dt-reader-head-slot ml-1 flex shrink-0 items-center gap-1" />

      <div className="ml-auto flex shrink-0 items-center gap-0.5">
        {notice && (
          <span className="hidden max-w-[220px] truncate px-2 text-[10px] text-[var(--muted-foreground)] 2xl:inline">
            {notice}
          </span>
        )}
        <BarButton
          label={t("Reference this page")}
          onClick={onReferencePage}
          disabled={!materialReady}
        >
          <TextQuote size={15} strokeWidth={1.8} aria-hidden="true" />
        </BarButton>
        <PageToolButtons disabled={!materialReady || busy} />
        <BarButton
          label={t(learning ? "Exit learning mode" : "Fullscreen learning")}
          onClick={onToggleLearning}
          active={learning}
          pressed={learning}
        >
          {learning ? <Minimize2 size={14} /> : <Expand size={14} />}
        </BarButton>
        <WorkspaceMenu sections={menuSections} collection={collection} single={isDocumentReader(collectionId)} />
        <BarButton
          label={t(companionOpen ? "Put the companion away" : "Open the companion")}
          onClick={onToggleCompanion}
          expanded={companionOpen}
          active={companionOpen}
        >
          {companionOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
        </BarButton>
      </div>
    </header>
  );
}
