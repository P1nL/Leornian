const workspace = "components/reading/workspace/";
const reading = "components/reading/";

const importFrom = (names, path = "ReadingMotion") => [
  /^(['"]use client['"];?\n)/m,
  `$1\nimport { ${names} } from "@/leornian/${path}";\n`,
];

const presenceImport = [/^(['"]use client['"];?\n)/m, '$1\nimport { AnimatePresence } from "framer-motion";\n'];
const modalStart = (layer, firstChild) => [
  `${layer}\n${firstChild}`, `${layer.replace("<div", "<ReadingOverlay")}\n${firstChild.replace("className", "data-reading-card className")}`,
];

export const readingInteractionPatches = {
  "app/(workspace)/learning/reading/layout.tsx": [
    ['import { GeogebraTabProvider }', 'import "@/leornian/reading-motion.css";\nimport { GeogebraTabProvider }'],
  ],
  [`${workspace}useReadingPanelLayout.ts`]: [
    [/    \? \[\n        \.\.\.\(enabled && navigatorOpen[\s\S]*?      \]\.join\(' '\)/,
      `    ? [
        \`\${bounds.navigatorWidth}px\`,
        enabled && navigatorOpen ? \`\${HANDLE}px\` : '0px',
        'minmax(0,1fr)',
        dockedCompanionOpen ? \`\${HANDLE}px\` : '0px',
        \`\${bounds.companionWidth}px\`,
      ].join(' ')`],
  ],
  [`${workspace}ReadingWorkspace.tsx`]: [
    presenceImport,
    importFrom("Popup", "Expand"),
    importFrom("useReadingMotion"),
    ['  const companionDocked = isDesktopWide && companionOpen;',
      `  const canvasMotion = useReadingMotion<HTMLElement>(
    activeTab && \`\${activeTab.material.material_id}:\${activeTab.material.status}\`,
    "document",
  );`],
    [/  const scrimClass =\n    companionOpen \? "xl:hidden" : navigatorOpen \? "lg:hidden" : "";/,
      '  const scrimOpen = (companionOpen && !isDesktopWide) || (navigatorOpen && !isDocked);'],
    [/        className=\{`relative grid min-h-0 flex-1 grid-rows-\[auto_minmax\(0,1fr\)\] overflow-hidden \$\{[\s\S]*?\n        \}`\}/,
      `        data-reading-grid=""
        data-reading-navigator-open={navigatorOpen}
        data-reading-companion-open={companionOpen}
        className="relative grid min-h-0 flex-1 grid-rows-[auto_minmax(0,1fr)] overflow-hidden"`],
    ['className={`min-w-0 ${companionDocked ? "[grid-column:1/-3]" : "col-span-full"}`}', 'className="col-start-1 col-end-4 min-w-0"'],
    ['        {scrimClass && (\n          <button',
      '          <button\n            data-reading-scrim={scrimOpen}\n            inert={!scrimOpen}\n            aria-hidden={!scrimOpen || undefined}'],
    ['className={`absolute inset-0 z-20 bg-[var(--overlay)] ${scrimClass}`}', 'className="absolute inset-0 z-20 bg-[var(--overlay)]"'],
    ['            aria-label={t("Close panels")}\n          />\n        )}',
      '            aria-label={t("Close panels")}\n          />'],
    ['            className="row-start-2"', '            className="col-start-2 row-start-2"'],
    ['<section className="dt-reading-canvas relative row-start-2', '<section ref={canvasMotion} className="dt-reading-canvas relative col-start-3 row-start-2'],
    ['        {companionOpen && (\n          <ReadingCompanion',
      `        <Popup open={companionOpen} data-reading-panel="companion"
          className="absolute inset-y-0 right-0 z-30 w-[min(420px,100%)] min-h-0 min-w-0 xl:static xl:col-start-5 xl:row-span-2 xl:row-start-1 xl:w-auto">
          <ReadingCompanion`],
    ['          />\n        )}\n      </div>\n\n      {removeTarget', '          />\n        </Popup>\n      </div>\n\n      {removeTarget'],
    ['      {removeTarget && (\n        <WorkspaceConfirmDialog', '      <AnimatePresence>\n      {removeTarget && (\n        <WorkspaceConfirmDialog key="remove"'],
    ['      {showRename && (\n        <WorkspaceValueDialog', '      {showRename && (\n        <WorkspaceValueDialog key="rename"'],
    [/(\{showMastery && \(\n        <\w+)(?=\s)/, '$1 key="mastery"'],
    [/(\{showAddSource && \(\n        <\w+)(?=\s)/, '$1 key="materials"'],
    [/(\{showLinker && activeConversation && \(\n        <\w+)(?=\s)/, '$1 key="linker"'],
    [/(\{showNotebook && \(\n        <\w+)(?=\s)/, '$1 key="notebook"'],
    ['      {organizedNotes && (\n        <OrganizedNotesDialog', '      {organizedNotes && (\n        <OrganizedNotesDialog key="notes"'],
    ['    </main>', '      </AnimatePresence>\n    </main>'],
  ],
  [`${workspace}ReadingPanelSeparator.tsx`]: [
    ['      role="separator"', '      role="separator"\n      data-reading-resizing={resizing}'],
  ],
  [`${workspace}SourceNavigator.tsx`]: [
    importFrom("SlidingPane", "SlidingPane"),
    [/      className=\{`dt-reading-navigator min-h-0 min-w-0 flex-col bg-\[var\(--background\)\] \$\{[\s\S]*?\n      \}`\}/,
      `      data-reading-panel="navigator"
      data-reading-panel-open={open}
      inert={!open}
      aria-hidden={!open || undefined}
      className="dt-reading-navigator absolute inset-y-0 left-0 z-30 flex w-[min(300px,88vw)] min-h-0 min-w-0 flex-col bg-[var(--background)] shadow-[18px_0_42px_rgba(0,0,0,.12)] lg:static lg:col-start-1 lg:row-start-2 lg:w-auto lg:shadow-none"`],
    ['      {showNotes && material ? (',
      `      <div className="relative min-h-0 flex-1 overflow-hidden">
      <SlidingPane paneKey={showNotes ? "annotations" : "contents"} order={showNotes ? 1 : 0} enabled={open}>
      <div className="flex h-full min-h-0 flex-col">
      {showNotes && material ? (`],
    ['    </aside>', '      </div>\n      </SlidingPane>\n      </div>\n    </aside>'],
    ['                      {expanded && (\n                        <div className="dt-expand-in ml-2',
      '                      {active && <Expand open={expanded} className="ml-2'],
    [/(<Expand open=\{expanded\} className="ml-2[\s\S]*?)\n                        <\/div>\n                      \)}/, '$1\n                      </Expand>}'],
    [`                            {expanded ? (
                              <ChevronDown size={11} />
                            ) : (
                              <ChevronRight size={11} />
                            )}`,
      '                            <ChevronRight size={11} className={`dt-nav-disclosure-caret ${expanded ? "rotate-90" : ""}`} />'],
    ['  ChevronDown,\n', ""],
    [/\bmb-0\.5 (flex w-full gap-2 rounded-lg|block w-full truncate rounded-lg)/g, 'mb-1 $1', 2],
    ['{collapsed ? <ChevronRight size={11} /> : <ChevronDown size={11} />}',
      '<ChevronRight size={11} className={`dt-nav-disclosure-caret ${collapsed ? "" : "rotate-90"}`} />'],
  ],
  [`${workspace}ReadingCompanion.tsx`]: [
    importFrom("Popup", "Expand"),
    [/    <aside className="dt-reading-companion absolute[^"]*">/,
      '    <aside className="dt-reading-companion relative flex h-full min-h-0 min-w-0 flex-col bg-[var(--card)] shadow-[-18px_0_42px_rgba(0,0,0,.12)] dark:bg-[var(--background)] xl:shadow-none">'],
    [`      {turnsOpen && (
        <div className="relative z-50 h-0">
          <div className="fixed inset-0" onClick={closeTurns} />
          <div data-popup-motion className="absolute right-2 top-2 w-60`,
      `      <div className="relative z-50 h-0">
          {turnsOpen && <div className="fixed inset-0" onClick={closeTurns} />}
          <Popup open={turnsOpen} className="dt-reading-choices absolute right-2 top-2 w-60`],
    ['          </div>\n        </div>\n      )}\n\n      <div\n        ref={messagesContainerRef}',
      '          </Popup>\n      </div>\n\n      <div\n        ref={messagesContainerRef}'],
    ['<div className="max-h-64 overflow-y-auto">', '<div className="dt-reading-choices max-h-64 overflow-y-auto">'],
  ],
  [`${workspace}WorkspaceMenu.tsx`]: [
    importFrom("Popup", "Expand"),
    [`      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div
            role="menu"`,
      `          {open && <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />}
          <Popup open={open}
            role="menu"`],
    ['                <div key={key}>', '                <div key={key} className="dt-reading-choices">'],
    ['          </div>\n        </>\n      )}\n    </div>', '          </Popup>\n    </div>'],
  ],
  [`${reading}library/LibraryShell.tsx`]: [
    ['      {children}\n    </LearningShell>', '      <div data-reading-enter="view">{children}</div>\n    </LearningShell>'],
  ],
  [`${reading}library/ReadingLibrary.tsx`]: [
    presenceImport,
    importFrom("Popup", "Expand"),
    importFrom("ReadingOverlay, useReadingMotion"),
    ['  const menuKey = (collection: ReadingWorkspace)', '  const gridMotion = useReadingMotion<HTMLUListElement>(`${sort}:${Boolean(search)}`, "results");\n\n  const menuKey = (collection: ReadingWorkspace)'],
    ['className="flex overflow-hidden rounded-md border border-[var(--border)]"', 'className="flex gap-1 rounded-md border border-[var(--border)] p-0.5 [&>button]:rounded-sm"'],
    ['<ul className="mt-6 grid grid-cols-', '<ul ref={gridMotion} className="mt-6 grid grid-cols-'],
    ['      {folderDialog && (\n        <FolderDialog', '      <AnimatePresence>\n      {folderDialog && (\n        <FolderDialog key="folder"'],
    ['      {deleteTarget && (\n        <DeleteCollectionDialog', '      {deleteTarget && (\n        <DeleteCollectionDialog key="delete"'],
    ['    </LibraryShell>', '      </AnimatePresence>\n    </LibraryShell>'],
    [`      {menuOpen && (
        <>
          <div className="fixed inset-0 z-10" onClick={onCloseMenu} />
          <div
            role="menu"`,
      `          {menuOpen && <div className="fixed inset-0 z-10" onClick={onCloseMenu} />}
          <Popup open={menuOpen}
            role="menu"`],
    ['          </div>\n        </>\n      )}\n    </li>', '          </Popup>\n    </li>'],
    [/(    <div className="fixed inset-0 z-\[110\][^"]*">\n      <div) className=/,
      (match, opening) => `${opening.replace("<div", "<ReadingOverlay")} data-reading-card className=`],
    [/(\n      <\/div>)\n    <\/div>\n  \);\n}\s*$/, '$1\n    </ReadingOverlay>\n  );\n}\n'],
  ],
  [`${reading}library/MaterialLibrary.tsx`]: [
    presenceImport,
    importFrom("Popup", "Expand"),
    importFrom("ReadingOverlay, useReadingMotion"),
    ['  return (\n    <LibraryShell', '  const resultsMotion = useReadingMotion<HTMLUListElement>(`${filter}:${Boolean(search)}`, "results");\n\n  return (\n    <LibraryShell'],
    ['        <ul>\n          {visibleMaterials', '        <ul ref={resultsMotion} className="dt-entry-stack">\n          {visibleMaterials'],
    ['      {showUpload && (\n        <AddMaterialsDialog', '      <AnimatePresence>\n      {showUpload && (\n        <AddMaterialsDialog key="upload"'],
    ['      {assignFor && (\n        <AssignDialog', '      {assignFor && (\n        <AssignDialog key="assign"'],
    ['      {deleteFor && (\n        <DeleteMaterialDialog', '      {deleteFor && (\n        <DeleteMaterialDialog key="delete"'],
    ['    </LibraryShell>', '      </AnimatePresence>\n    </LibraryShell>'],
    ['      {menuOpen && (\n        <div data-popup-motion className=', '        <Popup open={menuOpen} role="menu" className='],
    [/(<Popup open=\{menuOpen\}[\s\S]+?<\/Popup>|<Popup open=\{menuOpen\}[\s\S]+?)(?=\n    <\/li>)/,
      (menu) => menu.replaceAll('<button\n            type="button"', '<button\n            role="menuitem"\n            type="button"')],
    ['        </div>\n      )}\n    </li>', '        </Popup>\n    </li>'],
    [/(    <div className="fixed inset-0 z-\[110\][^"]*">\n      <div) className=/g,
      (match, opening) => `${opening.replace("<div", "<ReadingOverlay")} data-reading-card className=`, 2],
    [/(\n      <\/div>)\n    <\/div>\n  \);\n}(?=\s*(?:function DeleteMaterialDialog|$))/g, '$1\n    </ReadingOverlay>\n  );\n}', 2],
  ],
  [`${reading}library/ReadingFolder.tsx`]: [
    presenceImport,
    importFrom("Popup", "Expand"),
    ['return <FeaturePage>{children}</FeaturePage>;', 'return <FeaturePage className="reading-v2">{children}</FeaturePage>;'],
    [`          {menuOpen && (
            <>
              <div
                className="fixed inset-0 z-10"
                onClick={() => setMenuOpen(false)}
              />
              <div
                role="menu"`,
      `              {menuOpen && <div className="fixed inset-0 z-10" onClick={() => setMenuOpen(false)} />}
              <Popup open={menuOpen}
                role="menu"`],
    ['              </div>\n            </>\n          )}', '              </Popup>'],
    [/<section className="mt-9">/g, '<section data-reading-enter="view" className="mt-9">', 2],
    ['      {dialog === "add" && (\n        <AddMaterialsDialog', '      <AnimatePresence>\n      {dialog === "add" && (\n        <AddMaterialsDialog key="add"'],
    ['      {dialog === "edit" && (\n        <FolderDialog', '      {dialog === "edit" && (\n        <FolderDialog key="edit"'],
    ['      {dialog === "delete" && (\n        <DeleteCollectionDialog', '      {dialog === "delete" && (\n        <DeleteCollectionDialog key="delete"'],
    ['    </FolderFrame>\n  );\n}', '      </AnimatePresence>\n    </FolderFrame>\n  );\n}'],
  ],
  [`${reading}library/FolderDialog.tsx`]: [
    importFrom("ReadingOverlay"),
    ['    <div\n      className="fixed inset-0 z-[110]', '    <ReadingOverlay\n      className="fixed inset-0 z-[110]'],
    ['      <form\n        role="dialog"', '      <form data-reading-card\n        role="dialog"'],
    ['      </form>\n    </div>', '      </form>\n    </ReadingOverlay>'],
  ],
  [`${reading}library/AddMaterialsDialog.tsx`]: [
    importFrom("ReadingOverlay"),
    modalStart('    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-[var(--overlay)] p-4">',
      '      <div className="flex max-h-[90vh]'),
    [/(\n      \{showInvidious && \([\s\S]*?\n      \)\})\n    <\/div>/, '$1\n    </ReadingOverlay>'],
  ],
  [`${workspace}dialogs.tsx`]: [
    importFrom("ReadingOverlay"),
    ['    <div className="fixed inset-0 z-[110] flex items-center justify-center', '    <ReadingOverlay className="fixed inset-0 z-[110] flex items-center justify-center'],
    ['      <div\n        className={`w-full ${wide', '      <div data-reading-card\n        className={`w-full ${wide'],
    ['        {children}\n      </div>\n    </div>', '        {children}\n      </div>\n    </ReadingOverlay>'],
  ],
  [`${reading}ReaderPane.tsx`]: [
    presenceImport,
    importFrom("Popup", "Expand"),
    ['      {showMoreTools && material && !menuHosted && (\n        <div\n          ref={moreToolsMenuRef}',
      '      {material && !menuHosted && <Popup open={showMoreTools}\n          ref={moreToolsMenuRef}'],
    ['        </div>\n      )}\n\n      {showHistory && locationHistory.entries.length > 0 && (\n        <div data-popup-motion\n          ref={historyPanelRef}',
      '        </Popup>}\n\n        <Popup open={showHistory && locationHistory.entries.length > 0}\n          ref={historyPanelRef}'],
    ['"top-11"} right-2 z-30 max-h-72', '"top-11"} dt-reading-choices right-2 z-30 max-h-72'],
    ['            })}\n        </div>\n      )}\n\n      {notice && (', '            })}\n        </Popup>\n\n      {notice && ('],
    ['      {popoverOpen && selection && material && (\n        <AnnotationPopover',
      '      <AnimatePresence>\n      {popoverOpen && selection && material && (\n        <AnnotationPopover key="selection"'],
    ['          onDismiss={() => setPopoverOpen(false)}\n        />\n      )}', '          onDismiss={() => setPopoverOpen(false)}\n        />\n      )}\n      </AnimatePresence>'],
  ],
  [`${reading}AnnotationPopover.tsx`]: [
    importFrom("ReadingOverlay"),
    importFrom("Expand", "Expand"),
    ['      {overflowOpen && overflowAi.length > 0 && (\n        <div className="dt-expand-in mt-1 grid gap-0.5',
      '      {overflowAi.length > 0 && <Expand open={overflowOpen} className="mt-1 grid gap-1'],
    ['          ))}\n        </div>\n      )}\n\n      {noteOpen && (\n        <div className="dt-expand-in mt-1.5',
      '          ))}\n      </Expand>}\n\n      <Expand open={noteOpen} className="mt-1.5'],
    ['        </div>\n      )}\n    </>', '      </Expand>\n    </>'],
    ['      <div\n        ref={ref}\n        role="dialog"', '      <ReadingOverlay kind="sheet"\n        ref={ref}\n        role="dialog"'],
    ['      </div>\n    )\n  }\n\n  return (\n    <div\n      ref={ref}', '      </ReadingOverlay>\n    )\n  }\n\n  return (\n    <ReadingOverlay kind="popover"\n      ref={ref}'],
    ['      {body}\n    </div>', '      {body}\n    </ReadingOverlay>'],
  ],
  [`${reading}AnnotationList.tsx`]: [
    importFrom("useReadingMotion"),
    ['  return (\n    <div className="flex h-full', '  const resultsMotion = useReadingMotion<HTMLDivElement>(view, "results");\n\n  return (\n    <div className="flex h-full'],
    ['<div className="flex min-h-0 flex-1 flex-col items-center justify-center', '<div ref={resultsMotion} className="flex min-h-0 flex-1 flex-col items-center justify-center'],
    ['<div className="dt-reader-scroll min-h-0 flex-1', '<div ref={resultsMotion} className="dt-reader-scroll min-h-0 flex-1'],
  ],
  [`${workspace}MediaReadingStage.tsx`]: [
    importFrom("Expand", "Expand"),
    ['            {noteEditorOpen && (\n              <div className="dt-expand-in bg-[var(--muted)]/40 p-3">',
      '            <Expand open={noteEditorOpen} className="bg-[var(--muted)]/40 p-3">'],
    ['              </div>\n            )}\n            {activeNotes.length ? (', '            </Expand>\n            {activeNotes.length ? ('],
    ['            data-fullscreen={isFullscreen || undefined}', '            data-fullscreen={isFullscreen || undefined}\n            data-reading-player=""'],
  ],
  [`${reading}ReadingExtensionBar.tsx`]: [
    presenceImport,
    importFrom("ReadingOverlay"),
    ['      {speaking ? (\n        <div', '      <AnimatePresence>\n      {speaking ? (\n        <ReadingOverlay kind="inline" key="reading-aloud">\n        <div'],
    ['        </div>\n      ) : null}\n      {result && result.type !== "browser_speech" ? (\n        <ExtensionResult',
      '        </div>\n        </ReadingOverlay>\n      ) : null}\n      {result && result.type !== "browser_speech" ? (\n        <ReadingOverlay kind="inline" key="answer">\n        <ExtensionResult'],
    ['          onError={onError}\n        />\n      ) : null}\n    </>', '          onError={onError}\n        />\n        </ReadingOverlay>\n      ) : null}\n      </AnimatePresence>\n    </>'],
    ['            {selected !== undefined ? (\n              <p', '            {selected !== undefined ? (\n              <p key={selected} data-reading-feedback=""'],
    ['      {reward ? (\n        <p', '      {reward ? (\n        <p key={reward.stars} data-reading-feedback=""'],
  ],
  [`${workspace}ReadingActionCards.tsx`]: [
    presenceImport,
    importFrom("ReadingOverlay, useReadingMotion"),
    ['  if (!shared || shared.cards.length === 0) return null;', '  if (!shared) return null;'],
    ['    <div className="mt-4 space-y-3 first:mt-0">\n      {shared.cards.map((card) => (\n        <ActionCard\n          key={card.id}',
      '    <div className="mt-4 space-y-3 first:mt-0 empty:hidden">\n      <AnimatePresence>\n      {shared.cards.map((card) => (\n        <ReadingOverlay kind="inline" key={card.id}>\n        <ActionCard'],
    ['          onFollowUp={() => onFollowUp(card)}\n        />\n      ))}', '          onFollowUp={() => onFollowUp(card)}\n        />\n        </ReadingOverlay>\n      ))}\n      </AnimatePresence>'],
    ['  const title = card.result?.title || card.label;', '  const resultMotion = useReadingMotion<HTMLDivElement>(card.status, "results");\n  const title = card.result?.title || card.label;'],
    ['      <div className="px-3 pb-3 pt-2.5">', '      <div ref={resultMotion} className="px-3 pb-3 pt-2.5">'],
  ],
  [`${reading}ReaderDisplayControls.tsx`]: [
    ['className="flex shrink-0 items-center gap-0.5"', 'className="flex shrink-0 items-center gap-1"'],
  ],
  [`${reading}TextUnitView.tsx`]: [
    presenceImport,
    importFrom("markReadingLocation, useReadingMotion"),
    ['  const isWebMarkdown =', '  const pageMotion = useReadingMotion<HTMLDivElement>(`${locator}:${loading}:${serif}`, "page");\n  const isWebMarkdown ='],
    ['      className="flex h-full flex-col"', '      data-reading-paper=""\n      className="flex h-full flex-col"'],
    ['          <>\n          <article', '          <div ref={pageMotion}>\n          <article data-reading-text-page=""'],
    ['          </>\n        )}\n      </div>\n      {lightbox', '          </div>\n        )}\n      </div>\n      <AnimatePresence>\n      {lightbox'],
    ['        <ReaderImageLightbox\n', '        <ReaderImageLightbox key="lightbox"\n'],
    ['          onClose={() => setLightbox(null)}\n        />\n      )}', '          onClose={() => setLightbox(null)}\n        />\n      )}\n      </AnimatePresence>'],
    ['    const elementRect = element.getBoundingClientRect();', '    const elementRect = element.getBoundingClientRect();\n    markReadingLocation(element);'],
    ['className="flex shrink-0 items-center gap-0.5"', 'className="flex shrink-0 items-center gap-1"'],
  ],
  [`${reading}EpubDocumentView.tsx`]: [
    presenceImport,
    importFrom("animateReadingPage"),
    ['    void (physical === "next" ? rendition.next() : rendition.prev());',
      '    void Promise.resolve(physical === "next" ? rendition.next() : rendition.prev()).then(() => animateReadingPage(hostRef.current, direction));'],
    ['    void renditionRef.current.display(target).then(async () => {',
      '    void renditionRef.current.display(target).then(async () => {\n      animateReadingPage(hostRef.current);'],
    ['    scheduleRelayout(anchor);', '    scheduleRelayout(anchor);\n    animateReadingPage(hostRef.current);'],
    ['      style={surface}\n    >', '      style={surface}\n      data-reading-paper=""\n    >'],
    ['      {lightbox && (\n        <ReaderImageLightbox', '      <AnimatePresence>\n      {lightbox && (\n        <ReaderImageLightbox key="lightbox"'],
    ['          onClose={() => setLightbox(null)}\n        />\n      )}', '          onClose={() => setLightbox(null)}\n        />\n      )}\n      </AnimatePresence>'],
  ],
  [`${reading}ReaderImageLightbox.tsx`]: [
    importFrom("ReadingOverlay"),
    ['  const zoomByFactor = useCallback((factor: number) => {',
      `  const imageRef = useRef<HTMLImageElement>(null);
  const zoomByFactor = useCallback((factor: number, stepped = true) => {
    imageRef.current?.toggleAttribute("data-reading-stepped-zoom", stepped);`],
    ['  const resetView = useCallback(() => setView(FIT_VIEW), []);',
      '  const resetView = useCallback(() => {\n    imageRef.current?.setAttribute("data-reading-stepped-zoom", "");\n    setView(FIT_VIEW);\n  }, []);'],
    ['zoomByFactor(Math.exp(-delta * WHEEL_STEP));', 'zoomByFactor(Math.exp(-delta * WHEEL_STEP), false);'],
    ['    <div\n      ref={backdropRef}', '    <ReadingOverlay\n      ref={backdropRef}'],
    ['        onPointerDown={(event) => {\n          pressOnStageRef', '        onPointerDown={(event) => {\n          imageRef.current?.removeAttribute("data-reading-stepped-zoom");\n          pressOnStageRef'],
    ['          key={current.src}\n          src', '          key={current.src}\n          ref={imageRef}\n          data-reading-image=""\n          src'],
    ['className="pointer-events-auto flex items-center gap-0.5', 'className="pointer-events-auto flex items-center gap-1'],
    ['    </div>,\n    document.body,', '    </ReadingOverlay>,\n    document.body,'],
  ],
  [`${reading}PdfDocumentView.tsx`]: [
    presenceImport,
    importFrom("animateReadingPage, markReadingLocation"),
    ['      if (widthFor(next) === committedWidthRef.current) {', '      const widthChanged = widthFor(next) !== committedWidthRef.current;\n      if (!widthChanged) {'],
    ['      setZoom(next);\n      zoomRef.current = next;',
      `      const changed = widthChanged || next.mode !== zoomRef.current.mode;
      setZoom(next);
      zoomRef.current = next;
      if (changed && clientY === undefined) animateReadingPage(scrollRef.current);`],
    ['    root.scrollTop = Math.max(0, top);\n    return true;', '    root.scrollTop = Math.max(0, top);\n    markReadingLocation(target);\n    return true;'],
    ['<div className="flex flex-col" style={{ gap: PAGE_GAP }}>', '<div data-reading-enter="view" className="flex flex-col" style={{ gap: PAGE_GAP }}>'],
    ['      {zoomTarget && doc && (\n        <PdfImageZoomOverlay', '      <AnimatePresence>\n      {zoomTarget && doc && (\n        <PdfImageZoomOverlay'],
    ['          onClose={() => setZoomTarget(null)}\n        />\n      )}', '          onClose={() => setZoomTarget(null)}\n        />\n      )}\n      </AnimatePresence>'],
  ],
  [`${reading}PdfImageZoomOverlay.tsx`]: [
    importFrom("ReadingOverlay"),
    ['    const onWheel = (event: WheelEvent) => {\n      event.preventDefault()',
      '    const onWheel = (event: WheelEvent) => {\n      canvasRef.current?.removeAttribute("data-reading-stepped-zoom")\n      event.preventDefault()'],
    ['    <div\n      ref={dialogRef}', '    <ReadingOverlay\n      ref={dialogRef}'],
    [/onClick=\{\(\) => setZoom\(current => (Math\.\w+\([^\n]+\))\)\}/g,
      'onClick={() => {\n              canvasRef.current?.setAttribute("data-reading-stepped-zoom", "")\n              setZoom(current => $1)\n            }}', 2],
    ['              setZoom(1)', '              canvasRef.current?.setAttribute("data-reading-stepped-zoom", "")\n              setZoom(1)'],
    ['          if (event.button !== 0) return', '          if (event.button !== 0) return\n          canvasRef.current?.removeAttribute("data-reading-stepped-zoom")'],
    ['          ref={canvasRef}', '          ref={canvasRef}\n          data-reading-image=""'],
    ['      </div>\n    </div>\n  )\n}', '      </div>\n    </ReadingOverlay>\n  )\n}'],
  ],
  [`${reading}PdfZoomControls.tsx`]: [
    importFrom("Popup", "Expand"),
    ['        {open && (\n          <div\n            role="menu"',
      '          <Popup open={open} enterFrom="up"\n            role="menu"'],
    ['          </div>\n        )}\n      </div>', '          </Popup>\n      </div>'],
    ['className="pointer-events-auto relative flex items-center gap-0.5', 'className="pointer-events-auto relative flex items-center gap-1'],
  ],
  "tests/reading-workspace-navigator-resize.spec.tsx": [
    [/(gridColumns\(\)\)\.toBe\("\d+px 5px minmax\(0,1fr\))"\)/g, '$1 0px 0px")', 4],
    ['  it("keeps the remembered width when the route is reopened",',
      `  it("collapses the navigator into zero-width tracks and removes its controls immediately", async () => {
    useViewport(1400);
    render(<ReadingWorkspacePage />);
    await openOutline();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Close contents" }));
    expect(screen.queryByRole("button", { name: "Close contents" })).not.toBeInTheDocument();
    expect(screen.queryByRole("separator", { name: "Resize contents navigator" })).not.toBeInTheDocument();
    expect(gridColumns()).toBe("0px 0px minmax(0,1fr) 5px 380px");
  });

  it("keeps the remembered width when the route is reopened",`],
  ],
  "tests/reading-panel-layout.spec.tsx": [
    ['/^210px 5px minmax\\(0,1fr\\)$/', '/^210px 5px minmax\\(0,1fr\\) 0px 0px$/'],
  ],
};

export const readingPanelRefinements = {
  [`${reading}AnnotationPopover.tsx`]: [
    ['  const [dragOffset, setDragOffset] = useState(0)', '  const [dragOffset, setDragOffset] = useState(0)\n  const [dragging, setDragging] = useState(false)'],
    ['    dragRef.current = { id: event.pointerId, startY: event.clientY }',
      '    dragRef.current = { id: event.pointerId, startY: event.clientY }\n    setDragging(true)'],
    ['    setDragOffset(0)\n    if (travelled >= DRAG_CLOSE_THRESHOLD) onDismiss()', `    setDragging(false)
    if (event.type !== 'pointercancel' && travelled >= DRAG_CLOSE_THRESHOLD) {
      onDismiss()
    } else {
      setDragOffset(0)
    }`],
    [/    const box = element\.getBoundingClientRect\(\)\n[\s\S]+?(?=\n  }, \[anchor\.x)/, (position) => {
      const update = position
        .replace(`    setPosition({
      left,
      top: Math.min(top, window.innerHeight - box.height - margin),
    })`, `    const fittedTop = Math.min(top, window.innerHeight - box.height - margin)
    setPosition(current => current.left === left && current.top === fittedTop ? current : { left, top: fittedTop })`)
        .replace(/^/gm, '  ');
      return `    const positionPopover = () => {
${update}
    }
    positionPopover()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(positionPopover)
    observer.observe(element)
    return () => observer.disconnect()`;
    }],
    ['className="flex items-center gap-0.5 pr-1"', 'className="dt-entry-options flex items-center pr-1"'],
    ['      <ReadingOverlay kind="sheet"\n        ref={ref}', '      <ReadingOverlay kind="sheet"\n        data-reading-dragging={dragging}\n        ref={ref}'],
  ],
  [`${workspace}MediaReadingStage.tsx`]: [
    ['                <div className="space-y-0.5">', '                <div className="dt-entry-stack">'],
  ],
};
