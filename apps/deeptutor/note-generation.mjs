export const noteGenerationCopy = [
  ["Checking generation settings…", "正在检查生成配置…"],
  ["Could not check generation settings. Reopen the note to try again.", "无法检查生成配置，请重新打开笔记再试。"],
  ["Choose a language model to generate content.", "请先在「设置 → 语言模型」配置或选择模型。"],
  ["Enable image generation in Tools settings.", "请先在「设置 → 工具」启用图片生成。"],
  ["Select an image model in Media Generation settings.", "请先在「设置 → 多模态生成」选用生图模型。"],
];

export const previousNoteGenerationPatches = {
  "features/notes/model/learning-kinds.ts": [
    ["export const LEARNING_KINDS: LearningKind[] = [", "const ALL_LEARNING_KINDS: LearningKind[] = ["],
    ["\n/** Kinds a block can only", `
const removedGenerationKinds = new Set(['quiz', 'animation', 'audio', 'research'])
export const LEARNING_KINDS = ALL_LEARNING_KINDS.filter(({ kind }) => !removedGenerationKinds.has(kind))
export const GENERATABLE_LEARNING_KINDS = LEARNING_KINDS.filter(({ kind }) => kind !== 'task')
export const canGenerateLearningKind = (kind: string) =>
  GENERATABLE_LEARNING_KINDS.some(option => option.kind === kind)

/** Kinds a block can only`],
    ["    LEARNING_KINDS.find(k =>", "    ALL_LEARNING_KINDS.find(k =>"],
  ],
  "features/notes/components/NoteWorkspace.tsx": [
    ["import { learningKind }", `import { NoteGenerationStatus, useNoteGenerationStatus } from '@/leornian/note-generation'
import { learningKind }`],
    ["  const draftKey = owner", `  const generationStatus = useNoteGenerationStatus(null, Boolean(owner && page))
  const draftKey = owner`],
    [/(\n    <div\n      ref=\{root\}[\s\S]+?\n    <\/div>)\n  \)\n\}/, (_, workspace) =>
      `\n    <NoteGenerationStatus.Provider value={generationStatus}>${workspace.replace(/\n(?= )/g, "\n  ")}
    </NoteGenerationStatus.Provider>
  )
}`],
  ],
  "features/notes/components/NoteEditor.tsx": [
    ["import { LEARNING_KINDS, learningGenerationConfig }", "import { canGenerateLearningKind, LEARNING_KINDS, learningGenerationConfig }"],
    ["block.type === 'learning' && block.props.kind !== 'task' && (", "block.type === 'learning' && canGenerateLearningKind(String(block.props.kind)) && ("],
  ],
  "features/notes/components/NoteLearningContent.tsx": [
    ["import { useEffect, useRef, useState, useSyncExternalStore }", "import { useContext, useEffect, useRef, useState, useSyncExternalStore }"],
    ["import NoteAudioOptions from './NoteAudioOptions'", "import { NoteGenerationStatus, noteGenerationIssue } from '@/leornian/note-generation'"],
    ["  hasLearningContent,\n", "  canGenerateLearningKind,\n  hasLearningContent,\n"],
    ["  const formOpen = !readOnly && !pending && !filled\n  const generate = () =>", `  const formOpen = !readOnly && !pending && !filled && (kind === 'task' || canGenerateLearningKind(kind))
  const status = useContext(NoteGenerationStatus)
  const issue = noteGenerationIssue(kind, status)
  const generate = () => {
    if (issue || !canGenerateLearningKind(kind)) return`],
    ["  const openThread = () =>", "  }\n  const openThread = () =>"],
    ["{t('⌘↵ to generate')}</span>", "{t(issue || '⌘↵ to generate')}</span>"],
    ['<button className="dt-note-action is-primary" onClick={generate}>', `<button
                className="dt-note-action is-primary disabled:opacity-50 disabled:cursor-not-allowed"
                disabled={Boolean(issue)}
                onClick={generate}
              >`],
    [`      {formOpen && kind === 'audio' && (
        <NoteAudioOptions
          value={generation}
          disabled={pending}
          onChange={generation => onChange({ data: JSON.stringify({ ...payload, generation }) })}
        />
      )}
`, ""],
  ],
  "features/notes/components/NoteCompanion.tsx": [
    ["import { useCallback, useEffect,", "import { useCallback, useContext, useEffect,"],
    ["  ListChecks,\n", ""],
    [/  \{\n    label: 'Quiz me on this',\n    prompt: '[^']+',\n    Icon: ListChecks,\n  \},\n/g, "", 2],
    ["import { LEARNING_KINDS, learningKind }", "import { GENERATABLE_LEARNING_KINDS as MAKE_KINDS, learningKind }"],
    ["import { relativeTime,", `import { NoteGenerationStatus, noteGenerationIssue, useNoteGenerationStatus, type GenerationStatus } from '@/leornian/note-generation'
import { relativeTime,`],
    [/\/\*\* What can be made at a line from the composer; a task is not generated\. \*\/\nconst MAKE_KINDS = [^\n]+\n/, ""],
    ["  const confirmResearchOutline = useResearchOutlineContinuation()", `  const defaultGenerationStatus = useContext(NoteGenerationStatus)
  const selectedGenerationStatus = useNoteGenerationStatus(state.llmSelection, bound && Boolean(state.llmSelection))
  const generationStatus = state.llmSelection ? selectedGenerationStatus : defaultGenerationStatus
  const generationNotice = noteGenerationIssue('image', generationStatus)
  const confirmResearchOutline = useResearchOutlineContinuation()`],
    ["              {MAKE_KINDS.slice(0, 6).map(kind => (", "              {MAKE_KINDS.map(kind => ("],
    ["                  aria-pressed={make === kind.kind}", `                  aria-pressed={make === kind.kind}
                  disabled={!bound || Boolean(noteGenerationIssue(kind.kind, generationStatus))}
                  className="disabled:cursor-not-allowed disabled:opacity-50"`],
    ["              ))}\n            </div>\n          </div>\n        )}", `              ))}
            </div>
            {generationNotice && (
              <p className="mt-2 text-xs text-[var(--muted-foreground)]" role="status">{t(generationNotice)}</p>
            )}
          </div>
        )}`],
    ["          make={make}\n          again=", "          make={make}\n          generationStatus={generationStatus}\n          again="],
    ["  make,\n  again,", "  make,\n  generationStatus,\n  again,"],
    ["  make: string | null\n", "  make: string | null\n  generationStatus: GenerationStatus\n"],
    ["  const target = make ? learningKind(make) : null", `  const target = make ? learningKind(make) : null
  const issue = make ? noteGenerationIssue(make, generationStatus) : null
  const notice = noteGenerationIssue('image', generationStatus)`],
    ["    !disabled && (text.trim()", "    !disabled && !issue && (text.trim()"],
    ['                  className="dt-menu-item"\n                  onClick={() => {\n                    setMenuOpen(false)', `                  className="dt-menu-item disabled:cursor-not-allowed disabled:opacity-50"
                  disabled={Boolean(noteGenerationIssue(kind.kind, generationStatus))}
                  onClick={() => {
                    setMenuOpen(false)`],
    ['              ))}\n            </div>\n          )}\n        </div>\n        <span className="flex-1" />', `              ))}
              {notice && <p className="dt-note-kind-menu-title" role="status">{t(notice)}</p>}
            </div>
          )}
        </div>
        <span className="flex-1" />`],
    ["      <textarea\n        ref={input}", `      {issue && <p className="px-2 text-xs text-[var(--muted-foreground)]" role="status">{t(issue)}</p>}
      <textarea
        ref={input}`],
  ],
};

const noteGenerationMenuPatches = {
  "features/notes/components/NoteCompanion.tsx": [
    ["  const generationNotice = noteGenerationIssue('image', generationStatus)\n", ""],
    [/            <p className="dt-note-make-title"[\s\S]*?\n          <\/div>\n        \)\}/, "          </div>\n        )}"],
    ["  const notice = noteGenerationIssue('image', generationStatus)\n", ""],
    ['      {issue && <p className="px-2 text-xs text-[var(--muted-foreground)]" role="status">{t(issue)}</p>}\n', ""],
    [`              {MAKE_KINDS.map(kind => (
                <button
                  key={kind.kind}
                  role="menuitemradio"
                  aria-checked={make === kind.kind}
                  className="dt-menu-item disabled:cursor-not-allowed disabled:opacity-50"
                  disabled={Boolean(noteGenerationIssue(kind.kind, generationStatus))}
                  onClick={() => {
                    setMenuOpen(false)
                    onMake(kind.kind)
                  }}
                >
                  <kind.Icon size={14} strokeWidth={1.8} />
                  <span className="flex-1">{t(kind.label)}</span>
                  {make === kind.kind && <Check size={13} />}
                </button>
              ))}
              {notice && <p className="dt-note-kind-menu-title" role="status">{t(notice)}</p>}`,
    `              {MAKE_KINDS.map(kind => {
                const optionIssue = noteGenerationIssue(kind.kind, generationStatus)
                const option = (
                  <button
                    key={kind.kind}
                    role="menuitemradio"
                    aria-checked={make === kind.kind}
                    aria-disabled={optionIssue ? true : undefined}
                    className="dt-menu-item aria-disabled:cursor-not-allowed aria-disabled:opacity-50"
                    onClick={() => {
                      if (optionIssue) return
                      setMenuOpen(false)
                      onMake(kind.kind)
                    }}
                  >
                    <kind.Icon size={14} strokeWidth={1.8} />
                    <span className="flex-1">{t(kind.label)}</span>
                    {make === kind.kind && <Check size={13} />}
                  </button>
                )
                return optionIssue ? (
                  <Tooltip key={kind.kind} as="div" label={t(optionIssue)} side="top">
                    {option}
                  </Tooltip>
                ) : option
              })}`],
    ["  return (\n    <div className=\"dt-note-composer\"", `  const sendButton = (
    <button
      className={issue ? 'dt-note-composer-send pointer-events-none' : 'dt-note-composer-send'}
      aria-label={t(make ? 'Make' : 'Send')}
      disabled={!canSend}
      onClick={submit}
    >
      {make ? <Sparkles size={14} /> : <ArrowUp size={15} strokeWidth={2} />}
    </button>
  )
  return (
    <div className="dt-note-composer"`],
    [`        ) : (
          <button
            className="dt-note-composer-send"
            aria-label={t(make ? 'Make' : 'Send')}
            disabled={!canSend}
            onClick={submit}
          >
            {make ? <Sparkles size={14} /> : <ArrowUp size={15} strokeWidth={2} />}
          </button>
        )}`, `        ) : issue ? (
          <Tooltip label={t(issue)} side="top">{sendButton}</Tooltip>
        ) : sendButton}`],
  ],
  "features/notes/components/NoteEditor.tsx": [
    ["...LEARNING_KINDS.map(({ kind, label, alias, Icon }) =>\n        item(", `...LEARNING_KINDS.map(({ kind, label, alias, Icon }) => ({
        ...item(`],
    ["        )\n      ),\n    ]\n    const needle", `        ),
        generationKind: canGenerateLearningKind(kind) ? kind : undefined,
      })),
    ]
    const needle`],
  ],
  "features/notes/components/NoteInsertMenu.tsx": [
    ["import { useEffect, useRef, useState }", "import { useContext, useEffect, useRef, useState }"],
    ["import NoteBlockPreview", `import Tooltip from '@/shared/ui/Tooltip'
import { NoteGenerationStatus, noteGenerationIssue } from '@/leornian/note-generation'
import NoteBlockPreview`],
    ["  previewTitle?: string\n", "  previewTitle?: string\n  generationKind?: string\n"],
    ["  const signature =", `  const generationStatus = useContext(NoteGenerationStatus)
  const issueFor = (item: NoteMenuItem) =>
    item.generationKind ? noteGenerationIssue(item.generationKind, generationStatus) : null
  const signature =`],
    ["  const selected = items[index]", "  const selected = items[index]\n  const selectedIssue = selected ? issueFor(selected) : null"],
    [`    const keyboard = (e: KeyboardEvent) => {
      if (e.key === 'Enter' && hoverIndex !== null && items[hoverIndex]) {
        e.preventDefault()
        e.stopPropagation()
        onItemClick?.(items[hoverIndex])
      }
      if (['ArrowUp', 'ArrowDown', 'Enter'].includes(e.key)) setHover(null)
    }`, `    const keyboard = (event: KeyboardEvent) => {
      if (event.isComposing || root.current?.contains(event.target as Node)) return
      if (event.key === 'Enter' && selected && (hoverIndex !== null || selectedIssue)) {
        event.preventDefault()
        event.stopPropagation()
        if (selectedIssue) return
        onItemClick?.(selected)
      }
      if (['ArrowUp', 'ArrowDown', 'Enter'].includes(event.key)) setHover(null)
    }`],
    ["  }, [hoverIndex, items, onItemClick])", "  }, [hoverIndex, selected, selectedIssue, onItemClick])"],
    [`        {items.map((item, i) => (
          <div key={\`\${item.title}-\${i}\`}>
            {(i === 0 || item.group !== items[i - 1].group) && (
              <div className="dt-note-menu-group">{item.group || t('Pages')}</div>
            )}
            <button
              role="option"
              id={\`bn-suggestion-menu-item-\${i}\`}
              aria-selected={i === index}
              aria-describedby={item.subtext ? \`dt-note-menu-description-\${i}\` : undefined}
              data-index={i}
              className={i === index ? 'selected' : ''}
              onMouseEnter={() => setHover({ index: i, signature })}
              onMouseDown={e => e.preventDefault()}
              onClick={() => onItemClick?.(item)}
            >
              <span className="dt-note-menu-icon">{item.icon || <FileText size={19} />}</span>
              <span>{item.title}</span>
              {item.shortcut && <kbd>{item.shortcut}</kbd>}
            </button>
            {item.subtext && (
              <span className="sr-only" id={\`dt-note-menu-description-\${i}\`}>
                {item.subtext}
              </span>
            )}
          </div>
        ))}`, `        {items.map((item, itemIndex) => {
          const issue = issueFor(item)
          const descriptionId = item.subtext ? \`dt-note-menu-description-\${itemIndex}\` : undefined
          const option = (
            <button
              role="option"
              id={\`bn-suggestion-menu-item-\${itemIndex}\`}
              aria-selected={itemIndex === index}
              aria-disabled={issue ? true : undefined}
              aria-describedby={descriptionId}
              data-index={itemIndex}
              className={\`\${itemIndex === index ? 'selected ' : ''}aria-disabled:cursor-not-allowed aria-disabled:opacity-50\`}
              onMouseEnter={() => setHover({ index: itemIndex, signature })}
              onMouseDown={event => event.preventDefault()}
              onClick={() => {
                if (!issue) onItemClick?.(item)
              }}
            >
              <span className="dt-note-menu-icon">{item.icon || <FileText size={19} />}</span>
              <span>{item.title}</span>
              {item.shortcut && <kbd>{item.shortcut}</kbd>}
            </button>
          )
          return (
            <div key={\`\${item.title}-\${itemIndex}\`}>
              {(itemIndex === 0 || item.group !== items[itemIndex - 1].group) && (
                <div className="dt-note-menu-group">{item.group || t('Pages')}</div>
              )}
              {issue ? <Tooltip as="div" label={t(issue)} side="top">{option}</Tooltip> : option}
              {descriptionId && <span className="sr-only" id={descriptionId}>{item.subtext}</span>}
            </div>
          )
        })}`],
  ],
};

export const noteGenerationPatches = {
  ...previousNoteGenerationPatches,
  ...Object.fromEntries(Object.entries(noteGenerationMenuPatches).map(([path, edits]) => [
    path, [...(previousNoteGenerationPatches[path] ?? []), ...edits],
  ])),
};
