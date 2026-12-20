"use client";

import { PagePending, WorkbenchPending } from "@/leornian/PageStage";

import { Popup } from "@/leornian/Expand";

import { AnimatePresence } from "framer-motion";

import { isDocumentReader } from "@/leornian/reading-library";
import { scopedUrl } from "@/lib/workspace-scope";
import { READING_HOME, readingFolderRoute, readingSessionIdFromPath } from "@/lib/learning-routes";

import Link from "next/link";
import dynamic from "next/dynamic";
import {
  useParams,
  usePathname,
  useRouter,
} from "next/navigation";
import {
  CircleAlert,
  NotebookPen,
  StickyNote,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { JumpRequest } from "@/components/reading/PdfDocumentView";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import { focusReadingComposer, READER_ASK_EVENT } from "@/components/reading/reading-actions-context";
import { useChatStateAdapter } from "@/features/chat/ChatStateAdapter";
import type { ReaderHeading } from "@/lib/reading-outline";
import { setReadingViewport } from "@/lib/reading-turn-state";
import { workspaceActionNeedsConfiguration } from "@/lib/workspace-mode";
import { addReadingPage, discardSubmittedReadingPages } from "@/leornian/reading-page-references";
import type { ReadingReferencePayload, SelectedReadingReference } from "@/lib/reading-references";
import {
  getMaterial,
  getUnitText,
  rawMaterialUrl,
  uploadMaterial,
  type OutlineRow,
  type UnitReference,
} from "@/lib/reading-api";
import {
  READER_ACTION_EVENT,
  READER_TURN_END_EVENT,
  type ReaderActionPayload,
} from "@/lib/reading-reader-action";
import { mediaTimeFromHref } from "@/lib/reading-media-citations";
import {
  linkReadingConversation,
  retryReadingMaterial,
  unlinkReadingConversation,
  type ReadingLibraryMaterial,
} from "@/lib/reading-workspace-api";
import { SourceNavigator } from "./SourceNavigator";
import { ReadingPanelSeparator } from "./ReadingPanelSeparator";
import { useReadingPanelLayout } from "./useReadingPanelLayout";
import {
  EmptyWorkspace,
  MaterialFailure,
  MaterialProcessing,
} from "./WorkspaceChrome";
import { ReadingCompanion } from "./ReadingCompanion";
import { ReadingBar } from "./ReadingBar";
import {
  WorkspaceMenuContext,
  type WorkspaceMenuItem,
} from "@/components/reading/workspace-menu-context";
import { useWorkspaceMenuHost } from "./WorkspaceMenu";
import { useReadingWorkspace } from "./useReadingWorkspace";
import { useReadingLearningMode } from "./useLearningMode";

// Dialogs are only needed after an explicit workspace action.
const ConversationLinkDialog = dynamic(
  () => import("./dialogs").then((module) => module.ConversationLinkDialog),
  { ssr: false },
);
const NotebookCaptureDialog = dynamic(
  () => import("./dialogs").then((module) => module.NotebookCaptureDialog),
  { ssr: false },
);
const OrganizedNotesDialog = dynamic(
  () => import("./dialogs").then((module) => module.OrganizedNotesDialog),
  { ssr: false },
);
const WorkspaceConfirmDialog = dynamic(
  () => import("./dialogs").then((module) => module.WorkspaceConfirmDialog),
  { ssr: false },
);
const WorkspaceValueDialog = dynamic(
  () => import("./dialogs").then((module) => module.WorkspaceValueDialog),
  { ssr: false },
);

const ReaderPane = dynamic(() => import("@/components/reading/ReaderPane").then(module => module.ReaderPane));

const MediaReadingStage = dynamic(
  () => import("./MediaReadingStage").then((module) => module.MediaReadingStage),
  {
    ssr: false,
    loading: () => <WorkbenchPending overlay />,
  },
);
const AddMaterialsDialog = dynamic(
  () =>
    import("@/components/reading/library/AddMaterialsDialog").then(
      (module) => module.AddMaterialsDialog,
    ),
  {
    ssr: false,
    loading: () => <WorkbenchPending overlay />,
  },
);

interface ReaderAskDetail {
  quote?: string;
  locator?: number;
  unit?: string;
  /** Send this about the passage now, instead of waiting for a question. */
  prompt?: string;
}

export function ReadingWorkspacePage() {
  const params = useParams<{ workspaceId: string }>();
  const workspaceId = params.workspaceId;
  // From the path, not from route params: the first turn binds its session id
  // with the native history API so the workspace is not torn down mid-answer,
  // and `useParams` does not follow that — `usePathname` does.
  const sessionIdParam = readingSessionIdFromPath(usePathname());
  const router = useRouter();
  const { t } = useTranslation();
  // The shell only needs to *send* (guided one-click prompts). Rendering the
  // transcript, editing, branching and cancelling all belong to the companion,
  // which reads them off the same context.
  const { state, sendMessage } = useChatStateAdapter();

  const {
    workspace,
    setWorkspace,
    conversations,
    loading,
    error,
    notice,
    refreshConversations,
    setNotice,
    material,
    annotations,
    activeTab,
    activeConversation,
    linkedSessionIds,
    activeLocator,
    setActiveLocator,
    bookmarks,
    toggleBookmark,
    removeBookmark,
    transcript,
    organizedNotes,
    setOrganizedNotes,
    refresh,
    switchMaterial,
    removeMaterial,
    newConversation,
    openConversation,
    organizeNotes,
    renameWorkspace,
    reportViewport,
  } = useReadingWorkspace(workspaceId, sessionIdParam);

  // View-only state: what the reader is pointing at and which panels are open.
  const [transcriptSearch, setTranscriptSearch] = useState("");
  const [selection, setSelection] = useState<{
    quote: string;
    locator: number;
  } | null>(null);
  const [pageReferences, setPageReferences] = useState<SelectedReadingReference[]>([]);
  const prefillInputRef = useRef<((text: string) => void) | null>(null);
  const [isDesktopWide, setIsDesktopWide] = useState(false);
  // Where each panel stops being a sheet over the document and takes its own
  // column. Two thresholds, because the two panels dock at different widths:
  // the navigator at `lg`, the companion at `xl` — the same two screens the
  // grid's `lg:`/`xl:` classes use. The layout hook needs them as state rather
  // than as CSS, since it reserves columns in pixels and must not do that while
  // the panel it would size is still an overlay.
  const [isDocked, setIsDocked] = useState(false);
  // The bar's place for the open document's title row (see ReaderPane).
  const [docSlot, setDocSlot] = useState<HTMLDivElement | null>(null);

  useEffect(() => {
    const docked = window.matchMedia("(min-width: 1024px)");
    const wide = window.matchMedia("(min-width: 1280px)");
    const update = () => {
      setIsDocked(docked.matches);
      setIsDesktopWide(wide.matches);
    };
    update();
    docked.addEventListener("change", update);
    wide.addEventListener("change", update);
    return () => {
      docked.removeEventListener("change", update);
      wide.removeEventListener("change", update);
    };
  }, []);
  const [showLinker, setShowLinker] = useState(false);
  const [showNotebook, setShowNotebook] = useState(false);
  const [showAddSource, setShowAddSource] = useState(false);
  const { host: menuHost, sections: menuSections } = useWorkspaceMenuHost();
  const [showRename, setShowRename] = useState(false);
  const collectionMenu = useMemo<WorkspaceMenuItem[]>(
    () => [
      {
        key: "organize",
        icon: StickyNote,
        label: t("Organize notes"),
        onSelect: () => void organizeNotes(),
      },
      {
        key: "notebook",
        icon: NotebookPen,
        label: t("Send to Notebook"),
        onSelect: () => setShowNotebook(true),
      },
    ],
    [organizeNotes, t],
  );
  const [removeTarget, setRemoveTarget] =
    useState<ReadingLibraryMaterial | null>(null);
  const {
    closeLearning,
    companionOpen,
    learning,
    mainRef,
    navigatorOpen: preferredNavigatorOpen,
    openLearning,
    setCompanionOpen: setPreferredCompanionOpen,
    setNavigatorOpen,
  } = useReadingLearningMode(workspaceId);
  const { gridRef, ...panels } = useReadingPanelLayout({
    // The navigator owns a column from `lg`; the companion only from `xl`.
    enabled: isDocked,
    navigatorOpen: preferredNavigatorOpen,
    companionOpen,
    companionDocked: isDesktopWide,
  });
  const { navigatorOpen, exitFocus } = panels;
  const setCompanionOpen = useCallback(
    (open: boolean) => {
      if (!open) exitFocus();
      setPreferredCompanionOpen(open);
    },
    [exitFocus, setPreferredCompanionOpen],
  );

  const [documentJump, setDocumentJump] = useState<JumpRequest | null>(null);
  const [pageHeadings, setPageHeadings] = useState<ReaderHeading[]>([]);
  const [activeHeadingId, setActiveHeadingId] = useState<string | null>(null);
  const [headingJump, setHeadingJump] = useState<{
    id: string;
    nonce: number;
    locator?: number;
    sourceHref?: string;
  } | null>(null);

  const opensSavedConversation = useRef(Boolean(sessionIdParam));
  useEffect(() => {
    // On narrower screens the source remains the base layer. The outline and
    // companion open as intentional sheets instead of squeezing the reader
    // into an unusable three-column layout.
    const frame = window.requestAnimationFrame(() => {
      if (opensSavedConversation.current) setCompanionOpen(true);
      else if (!window.matchMedia("(min-width: 1280px)").matches) setCompanionOpen(false);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [setCompanionOpen]);

  // The two panels are independent wherever at least one of them docks:
  // opening one used to close the other at every width, so a learner could
  // never see the outline and the conversation together. Below `lg` both are
  // sheets over the document, and two sheets at once is just a mess.
  const toggleNavigator = useCallback(
    (open: boolean) => {
      exitFocus();
      if (open && !window.matchMedia("(min-width: 1024px)").matches) {
        setCompanionOpen(false);
      }
      setNavigatorOpen(open);
    },
    [exitFocus, setCompanionOpen, setNavigatorOpen],
  );
  const toggleCompanion = useCallback(
    (open: boolean) => {
      if (open && !window.matchMedia("(min-width: 1024px)").matches) {
        setNavigatorOpen(false);
      }
      setCompanionOpen(open);
    },
    [setCompanionOpen, setNavigatorOpen],
  );

  useEffect(() => {
    const onAsk = (event: Event) => {
      const detail = (event as CustomEvent<ReaderAskDetail>).detail;
      const quote = String(detail?.quote ?? "").trim();
      if (!quote) return;
      const locator = Number(detail.locator || activeLocator);
      const prompt = String(detail?.prompt ?? "").trim();
      toggleCompanion(true);
      // Explain / translate / guide: a message in this conversation, sent
      // now, with the passage attached the same way a typed question gets it.
      // A turn still streaming, or a mode that wants its settings confirmed
      // first, gets the passage and the words in the box instead of a send
      // that would be refused or would run the wrong mode.
      if (
        prompt &&
        !state.isStreaming &&
        !workspaceActionNeedsConfiguration(state.activeCapability)
      ) {
        setReadingViewport({ locator, selection: quote });
        sendMessage(prompt, undefined, undefined, undefined, linkedSessionIds);
        setSelection(null);
        window.setTimeout(() => setReadingViewport({ selection: "" }), 0);
        return;
      }
      setSelection({ quote, locator });
      setReadingViewport({ locator, selection: quote });
      if (prompt) {
        window.requestAnimationFrame(() => prefillInputRef.current?.(prompt));
        return;
      }
      // Focus, not `prefillInputRef("")`: that one *sets* the text, and
      // "Ask about this" used to wipe whatever the learner had half-typed.
      // A frame later, because a closed companion is not mounted yet.
      window.requestAnimationFrame(focusReadingComposer);
    };
    window.addEventListener(READER_ASK_EVENT, onAsk);
    return () => window.removeEventListener(READER_ASK_EVENT, onAsk);
  }, [
    activeLocator,
    linkedSessionIds,
    sendMessage,
    state.activeCapability,
    state.isStreaming,
    toggleCompanion,
  ]);

  const referenceThisPage = () => {
    if (!materialReady || !material || activeLocator < 1 || activeLocator > material.unit_count) return;
    const title = material.unit === "page" ? t("Page {{page}}", { page: activeLocator }) :
      material.unit_refs?.find((unit) => unit.locator === activeLocator)?.title?.trim() ||
      material.outline?.find((unit) => unit.locator === activeLocator)?.title?.trim() ||
      `#${activeLocator}`;
    setPageReferences((current) => addReadingPage(current, {
      materialId: material.material_id,
      revision: material.revision ?? 1,
      materialTitle: material.title || material.filename,
      unit: material.unit,
    }, { locator: activeLocator, title }));
    toggleCompanion(true);
    window.requestAnimationFrame(focusReadingComposer);
  };

  const removeReadingReference = (materialId: string, revision: number) =>
    setPageReferences((current) => current.filter(
      (entry) => entry.materialId !== materialId || entry.revision !== revision,
    ));

  const onCompanionSent = (references: ReadingReferencePayload[]) => {
    setSelection(null);
    if (references.length) setPageReferences((current) => discardSubmittedReadingPages(current, references));
  };

  if (loading) return <PagePending label={t("Opening collection…")} />;

  if (error) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-[var(--background)] px-6 text-center dark:bg-[var(--background)]">
        <CircleAlert size={25} className="text-[var(--primary)]" />
        <p className="mt-3 text-[13px] font-medium">{error}</p>
        <Link
          href={scopedUrl(READING_HOME)}
          className="mt-5 rounded-xl bg-[var(--primary)] px-4 py-2 text-[11px] font-semibold text-[var(--primary-foreground)]"
        >
          {t("Back to library")}
        </Link>
      </div>
    );
  }

  if (!workspace) return null;

  const activeExtractor = material?.extractor || "";
  const transcriptUnavailable = [
    "youtube-no-captions",
    "bilibili-no-subtitles",
    "bilibili-chapters-only",
  ].includes(activeExtractor);
  const chaptersOnly = activeExtractor === "bilibili-chapters-only";

  const isMedia =
    activeTab?.material.source_kind === "youtube" ||
    activeTab?.material.render_mode === "video" ||
    activeTab?.material.render_mode === "audio";

  // Panels below their docking width are sheets over the document, and a
  // sheet needs a scrim to close it by. The navigator docks at `lg`, the
  // companion at `xl`; the scrim used to key on either one being open with a
  // single `xl:hidden`, so at `lg` it dimmed a document the docked navigator
  // was sitting beside and swallowed every click on the page.
  const scrimOpen = (companionOpen && !isDesktopWide) || (navigatorOpen && !isDocked);
  const materialReady =
    activeTab?.material.status === "ready" && !isMedia && material?.material_id === activeTab.material.material_id;

  return (
    <ReadingActionsProvider
      materialId={materialReady ? (activeTab?.material.material_id ?? null) : null}
      locator={activeLocator}
      onStart={() => toggleCompanion(true)}
    >
    <WorkspaceMenuContext.Provider value={menuHost}>
    <main
      ref={mainRef}
      data-learning={learning ? "true" : undefined}
      data-reading-workspace=""
      className="reading-v2 dt-reading-desk flex h-full min-h-0 flex-col overflow-hidden bg-[var(--background)] text-[var(--foreground)] dark:bg-[var(--background)] dark:text-[var(--foreground)]"
    >

      {/* One desk: the bar sits over the document columns only, and a docked
          companion runs the full height beside them as a sheet of its own. */}
      <div
        ref={gridRef}
        data-reading-grid=""
        data-reading-navigator-open={navigatorOpen}
        data-reading-companion-open={companionOpen}
        className="relative grid min-h-0 flex-1 grid-rows-[auto_minmax(0,1fr)] overflow-clip"
        style={panels.gridStyle}
      >
        <div className="relative z-40 col-start-1 col-end-4 min-w-0">
          <ReadingBar
            backHref={readingFolderRoute(workspace.workspace_id)}
            collectionId={workspace.workspace_id}
            title={workspace.title}
            onRename={() => setShowRename(true)}
            onAdd={() => setShowAddSource(true)}
            documents={workspace.tabs}
            activeDocumentId={activeTab?.material.material_id ?? null}
            onSwitchDocument={(tab) => void switchMaterial(tab.material)}
            navigatorOpen={navigatorOpen}
            onToggleNavigator={() => toggleNavigator(!navigatorOpen)}
            docSlot={setDocSlot}
            notice={notice}
            materialReady={materialReady}
            busy={state.isStreaming}
            onReferencePage={referenceThisPage}
            learning={learning}
            onToggleLearning={() => (learning ? closeLearning() : openLearning())}
            menuSections={menuSections}
            collection={collectionMenu}
            companionOpen={companionOpen}
            onToggleCompanion={() => toggleCompanion(!companionOpen)}
          />
        </div>
          <button
            data-reading-scrim={scrimOpen}
            inert={!scrimOpen}
            aria-hidden={!scrimOpen || undefined}
            type="button"
            className="absolute inset-x-0 bottom-0 top-12 z-20 bg-[var(--overlay)]"
            onClick={() => {
              // Only the panels that are sheets at this width: a docked
              // navigator has nothing to do with a tap on the scrim.
              if (!window.matchMedia("(min-width: 1024px)").matches) {
                setNavigatorOpen(false);
              }
              setCompanionOpen(false);
            }}
            aria-label={t("Close panels")}
          />
        <SourceNavigator
          material={activeTab?.material ?? null}
          materials={workspace.tabs}
          activeMaterialId={workspace.active_material_id}
          onSelectMaterial={(candidate) => void switchMaterial(candidate)}
          onRemoveMaterial={isDocumentReader(workspaceId) ? undefined : setRemoveTarget}
          outline={material?.outline ?? []}
          pageHeadings={pageHeadings}
          activeHeadingId={activeHeadingId}
          onNavigateHeading={(heading) =>
            setHeadingJump((current) => ({
              id: heading.id,
              nonce: (current?.nonce ?? 0) + 1,
              locator: heading.locator,
              sourceHref: heading.sourceHref,
            }))
          }
          refs={material?.unit_refs ?? []}
          transcript={material?.unit === "segment" ? transcript : []}
          transcriptUnavailable={transcriptUnavailable}
          chaptersOnly={chaptersOnly}
          search={transcriptSearch}
          onSearch={setTranscriptSearch}
          activeLocator={activeLocator}
          bookmarks={bookmarks}
          onRemoveBookmark={(bookmarkId) => void removeBookmark(bookmarkId)}
          onOpenAnnotation={(locator, quote) =>
            setDocumentJump((current) => ({
              locator,
              quote,
              nonce: (current?.nonce ?? 0) + 1,
            }))
          }
          annotationCount={annotations.length}
          unitCount={material?.unit_count ?? 0}
          open={navigatorOpen}
          onClose={() => setNavigatorOpen(false)}
          onNavigate={(locator, quote) => {
            setActiveLocator(locator);
            reportViewport({ locator });
            setDocumentJump((current) => ({
              locator,
              quote,
              nonce: (current?.nonce ?? 0) + 1,
            }));
            if (quote) {
              setSelection({ quote, locator });
              setReadingViewport({ locator, selection: quote });
            }
          }}
        />

        {panels.showNavigatorHandle && (
          <ReadingPanelSeparator
            label={t("Resize contents navigator")}
            width={panels.navigatorWidth}
            min={panels.navigatorMin}
            max={panels.navigatorMax}
            direction={1}
            onResize={panels.resizeNavigator}
            className="col-start-2 row-start-2"
          />
        )}

        <section className="dt-reading-canvas relative col-start-3 row-start-2 min-h-0 min-w-0 overflow-hidden bg-[var(--secondary)]">
          {!activeTab ? (
            <EmptyWorkspace onAdd={() => setShowAddSource(true)} />
          ) : activeTab.material.status === "failed" ? (
            <MaterialFailure
              material={activeTab.material}
              onRetry={async () => {
                await retryReadingMaterial(activeTab.material.material_id);
                await refresh();
              }}
            />
          ) : activeTab.material.status !== "ready" ? (
            <MaterialProcessing material={activeTab.material} />
          ) : isMedia ? (
            <MediaReadingStage
              key={activeTab.material.material_id}
              material={activeTab.material}
              title={activeTab.material.title}
              refs={material?.unit_refs ?? []}
              transcript={material?.unit === "segment" ? transcript : []}
              transcriptUnavailable={transcriptUnavailable}
              chaptersOnly={chaptersOnly}
              activeLocator={activeLocator}
              onLocatorChange={(locator) => {
                setActiveLocator(locator);
                reportViewport({ locator });
              }}
            />
          ) : (
            <div className="h-full [&>div]:border-r-0">
              <ReaderPane
                sessionId={state.sessionId ?? sessionIdParam}
                externalJump={documentJump}
                onHeadingsChange={setPageHeadings}
                onActiveHeadingChange={setActiveHeadingId}
                // The outline highlights the row the reader is inside, so it
                // has to hear about pages turned in the document and not only
                // about rows clicked in the panel. ReaderPane reports its own
                // viewport, unlike the media stage above.
                onLocatorChange={setActiveLocator}
                headingJump={headingJump}
                ownAnnotationList={false}
                bookmarks={bookmarks}
                onToggleBookmark={(locator, label) =>
                  void toggleBookmark(locator, label)
                }
                onClose={() => router.push(scopedUrl(READING_HOME))}
                headSlot={docSlot}
              />
            </div>
          )}

        </section>

        {panels.showCompanionHandle && (
          <ReadingPanelSeparator
            label={t("Resize reading companion")}
            width={panels.companionWidth}
            min={panels.companionMin}
            max={panels.companionMax}
            direction={-1}
            onResize={panels.resizeCompanion}
            className="row-span-2 row-start-1 [grid-column:-3/-2]"
          />
        )}

        <Popup open={companionOpen} data-reading-panel="companion"
          data-companion-focus={panels.companionFocus}
          className="absolute bottom-0 right-0 top-12 z-30 w-[min(420px,100%)] min-h-0 min-w-0 xl:static xl:col-start-5 xl:row-span-2 xl:row-start-1 xl:w-auto">
          <ReadingCompanion
            workspaceId={workspaceId}
            material={activeTab?.material ?? null}
            activeConversation={activeConversation}
            history={{
              conversations,
              tabs: workspace.tabs,
              onRefresh: refreshConversations,
              onSelect: (conversation) => {
                if (conversation.session_id !== state.sessionId) {
                  setSelection(null);
                  setPageReferences([]);
                  setReadingViewport({ selection: "" });
                }
                openConversation(conversation);
              },
            }}
            linkedSessionIds={linkedSessionIds}
            activeLocator={activeLocator}
            selection={selection}
            onClearSelection={() => setSelection(null)}
            onOpenLinker={() => setShowLinker(true)}
            pageReferences={pageReferences}
            onRemoveReadingReference={removeReadingReference}
            onSent={onCompanionSent}
            onStartOver={() => {
              setSelection(null);
              setPageReferences([]);
              setReadingViewport({ selection: "" });
              newConversation();
            }}
            focus={{ active: panels.companionFocus, toggle: panels.toggleFocus }}
            prefillInputRef={prefillInputRef}
          />
        </Popup>
      </div>

      <AnimatePresence>
      {removeTarget && (
        <WorkspaceConfirmDialog key="remove"
          title={t("Remove from collection")}
          body={t(
            "Remove “{{title}}” from this collection? It stays in your library.",
            { title: removeTarget.title },
          )}
          actionLabel={t("Remove")}
          onClose={() => setRemoveTarget(null)}
          onConfirm={async () => {
            await removeMaterial(removeTarget);
            setRemoveTarget(null);
          }}
        />
      )}

      {showRename && (
        <WorkspaceValueDialog key="rename"
          title={t("Rename collection")}
          label={t("Collection name")}
          initialValue={workspace.title}
          actionLabel={t("Save")}
          onClose={() => setShowRename(false)}
          onSubmit={async (value) => {
            await renameWorkspace(value);
            setShowRename(false);
          }}
        />
      )}

      {showAddSource && (
        <AddMaterialsDialog key="materials"
          mode="add"
          workspaceId={workspace.workspace_id}
          onClose={() => setShowAddSource(false)}
          onDone={({ workspace: updated }) => {
            if (updated) setWorkspace(updated);
            setShowAddSource(false);
          }}
        />
      )}

      {showLinker && activeConversation && (
        <ConversationLinkDialog key="linker"
          conversations={conversations}
          current={activeConversation}
          onClose={() => setShowLinker(false)}
          onSave={async (ids) => {
            for (const id of ids) {
              if (!linkedSessionIds.includes(id)) {
                await linkReadingConversation(
                  workspaceId,
                  activeConversation.session_id,
                  id,
                );
              }
            }
            for (const id of linkedSessionIds) {
              if (!ids.includes(id)) {
                await unlinkReadingConversation(
                  workspaceId,
                  activeConversation.session_id,
                  id,
                );
              }
            }
            await refreshConversations();
            setShowLinker(false);
          }}
        />
      )}

      {showNotebook && (
        <NotebookCaptureDialog key="notebook"
          workspaceId={workspaceId}
          onClose={() => setShowNotebook(false)}
          onSaved={() => {
            setShowNotebook(false);
            setNotice(t("Reading notes sent to Notebook."));
          }}
        />
      )}

      {organizedNotes && (
        <OrganizedNotesDialog key="notes"
          notes={organizedNotes}
          onClose={() => setOrganizedNotes(null)}
        />
      )}
      </AnimatePresence>
    </main>
    </WorkspaceMenuContext.Provider>
    </ReadingActionsProvider>
  );
}
