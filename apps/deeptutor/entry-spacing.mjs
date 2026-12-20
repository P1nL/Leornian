const choices = (classes, next = classes) => [
  `className="${classes}"`, `className="dt-choice-list ${next}"`,
];
const divided = [/divide-y divide-\[var\(--border\)\]/g, "dt-divided-options"];

export const entrySpacingPatches = {
  "components/chat/home/ChatComposer.tsx": [
    [/(className=")((?:dt-popup-up absolute bottom-full left-0 z-50 mb-1\.5 w-\[260px\] overflow-visible|w-\[240px\] overflow-hidden) rounded-xl border border-\[var\(--border\)\] bg-\[var\(--popover\)\]) py-1 shadow-lg backdrop-blur-md"/g,
      '$1dt-choice-list $2 p-1 shadow-lg backdrop-blur-md"', 2],
  ],
  "features/co-writer/components/CoWriterWorkspace.tsx": [
    [/className="dt-popup-up absolute left-0 top-full z-20 mt-1 w-full/g,
      'className="dt-choice-list dt-popup-up absolute left-0 top-full z-20 mt-1 w-full', 2],
  ],
  "components/chat/home/KnowledgeSelector.tsx": [
    choices("max-h-[280px] overflow-y-auto py-1", "max-h-[280px] overflow-y-auto p-1"),
  ],
  "components/chat/home/AskUserOptions.tsx": [
    choices("mt-1.5 flex flex-col", "mt-1.5"),
  ],
  "components/chat/home/MasteryQuestionCard.tsx": [
    choices("mt-2.5 flex flex-col gap-0.5", "mt-2.5"),
  ],
  "components/chat/HistorySessionPicker.tsx": [
    choices("flex flex-col gap-0.5", "min-w-0"),
  ],
  "components/chat/MemoryPicker.tsx": [divided],
  "components/chat/PersonaPicker.tsx": [divided],
  "components/chat/QuestionBankPicker.tsx": [divided],
  "components/chat/BookReferencePicker.tsx": [[...divided, 2]],
  "components/chat/ReadingReferencePicker.tsx": [[...divided, 2]],
  "components/chat/MyAgentsPicker.tsx": [
    ["dt-expand-in divide-y divide-[var(--border)]", "dt-expand-in dt-divided-options"],
  ],
  "features/chat/messages/MessageThreadMarker.tsx": [
    choices("flex flex-col", "min-w-0"),
  ],
  "components/partners/group/GroupSessionPicker.tsx": [
    choices("max-h-[300px] overflow-y-auto"),
  ],
  "components/partners/PartnerChannels.tsx": [choices("space-y-0.5", "min-w-0")],
  "components/memory/MemoryL1Workbench.tsx": [choices("space-y-0.5", "min-w-0")],
  "components/memory/MemoryWorkbench.tsx": [choices("space-y-0.5", "min-w-0")],
  "components/workspaces/WorkspacePill.tsx": [
    choices("max-h-[280px] overflow-y-auto [&>span]:w-full", "max-h-[280px] overflow-y-auto [&>span]:w-full mb-1"),
  ],
  "components/space/question-bank/CategoryMenu.tsx": [choices("max-h-56 overflow-y-auto p-1.5")],
  "components/settings/BulkModelImport.tsx": [
    choices("max-h-60 overflow-y-auto rounded-lg border border-[var(--border)] p-2"),
  ],
  "components/settings/ProviderModelDiscovery.tsx": [
    choices("max-h-52 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--background)] p-1"),
  ],
  "components/reading/library/MaterialLibrary.tsx": [choices("min-h-0 flex-1 overflow-y-auto p-2")],
  "components/reading/library/AddMaterialsDialog.tsx": [
    choices("max-h-44 overflow-y-auto", "max-h-44 overflow-y-auto p-1"),
  ],
  "features/notes/components/NoteSourcePicker.tsx": [choices("max-h-96 overflow-y-auto")],
  "components/knowledge/KbDocumentList.tsx": [
    ['className="absolute right-1 top-8 z-20 max-h-60 w-44 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--card)] py-1 shadow-lg"',
      'className="dt-choice-list absolute right-1 top-8 z-20 max-h-60 w-44 overflow-y-auto rounded-lg border border-[var(--border)] bg-[var(--card)] p-1 shadow-lg"'],
    [/<ul className="space-y-px">/g, '<ul className="dt-choice-tree">', 2],
  ],
  "components/reading/workspace/SourceNavigator.tsx": [
    ['<div className="mb-2 pb-1">\n                <p', '<div className="dt-choice-list mb-2 pb-1">\n                <p'],
    ['<ul className={depth ? "ml-2 border-l border-[rgb(var(--dt-ink,55_53_47)/0.08)] pl-1" : ""}>',
      '<ul className={depth ? "dt-choice-tree ml-2 border-l border-[rgb(var(--dt-ink,55_53_47)/0.08)] pl-1" : "dt-choice-tree"}>'],
    ['<li key={key} className="mb-0.5 min-w-0">', '<li key={key} className="min-w-0">'],
    ['<Expand open={expanded} className="ml-2 mt-0.5 border-l', '<Expand open={expanded} className="ml-2 mt-1 border-l'],
  ],
  "app/(workspace)/learning/books/components/PageOutlineNav.tsx": [
    choices("flex-1 overflow-y-auto px-1.5 py-1.5"),
  ],
  "features/knowledge/components/engines/EngineDetail.tsx": [
    ['<div className="overflow-hidden rounded-2xl border border-[var(--border)]">\n              {engineKbs.map((kb, i) =>',
      '<div className="dt-divided-options overflow-hidden rounded-2xl border border-[var(--border)]">\n              {engineKbs.map((kb) =>'],
    ['hover:bg-[var(--muted)]/40 ${\n                      i > 0 ? "border-t border-[var(--border)]" : ""\n                    }`}',
      'hover:bg-[var(--muted)]/40`}'],
  ],
};
