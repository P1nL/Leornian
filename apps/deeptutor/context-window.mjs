export const contextWindowPatches = {
  "components/chat/home/ChatComposer.tsx": [
    ["// The model backing the effort selector: the conversation's selection,",
      "// Both reasoning and context use the conversation's selection,"],
    [/\beffortModelOption\b/g, "selectedModelOption", 5],
    ["<ContextBudgetChip budget={contextBudget} />",
      "<ContextBudgetChip budget={contextBudget} option={selectedModelOption} />"],
  ],
  "components/chat/home/ModelSelector.tsx": [
    [/function formatContextWindow\(value\?: number\) \{[\s\S]*?\n\}/,
      'import { formatContextTokens } from "@/leornian/context-window";'],
    ["const contextWindow = formatContextWindow(option.context_window);",
      'const contextWindow = option.context_window ? `${formatContextTokens(option.context_window)} ctx` : "";'],
  ],
  "components/chat/home/ContextBudgetChip.tsx": [
    ['import { useTranslation } from "react-i18next";', `$&
import type { LLMOption } from "@/lib/llm-options";
import { composerContext, formatContextTokens as formatTokens } from "@/leornian/context-window";`],
    [/\/\*\*\n \* Mirrors formatCompactTokens[\s\S]*?function formatTokens[\s\S]*?\n\}\n\n/, ""],
    [/\/\*\*\n \* Context-window breakdown for the just-finished turn[\s\S]*?  const \{ t \} = useTranslation\(\);/,
      `export default function ContextBudgetChip({
  budget: measured,
  option,
}: {
  budget: ContextBudget;
  option?: LLMOption | null;
}) {
  const { t } = useTranslation();
  const { budget, previousOnly, recalculated } = composerContext(measured, option);`],
    ["const hasNotes = estimatedWindow || heuristicCounter || deferredCount > 0;",
      "const hasNotes = previousOnly || recalculated || estimatedWindow || heuristicCounter || deferredCount > 0;"],
    ['              {estimatedWindow && (', `              {recalculated && <p>{t("contextBudget.note.recalculated")}</p>}
              {previousOnly && <p>{t("contextBudget.note.previousOnly")}</p>}
              {estimatedWindow && (`],
  ],
  "locales/zh/app.json": [
    ['  "contextBudget.title":', `  "contextBudget.note.recalculated": "用量明细来自上次请求。占比和剩余空间按当前模型的上下文窗口计算。",
  "contextBudget.note.previousOnly": "当前模型的窗口大小未知，以上为上次请求的记录。",
  "contextBudget.title":`],
  ],
  "locales/en/app.json": [
    ['  "contextBudget.title":', `  "contextBudget.note.recalculated": "Usage is from the last request. Percentages and free space use the current model’s context window.",
  "contextBudget.note.previousOnly": "The current model’s window is unknown. These figures are from the last request.",
  "contextBudget.title":`],
  ],
  "hooks/useLLMOptions.ts": [
    ["useReducer, useRef, useState", "useReducer, useRef"],
    ["useLLMOptions(loader = listLLMOptions)", "useLLMOptions(loader = listLLMOptions, enabled = true)"],
    ["const [loadOptions] = useState(() => createSingleFlight(loader));",
      "const loadOptions = useRef(createSingleFlight(loader));"],
    ["await loadOptions({ force: options?.force })", "await loadOptions.current({ force: options?.force })"],
    ["    [loadOptions],", "    [],"],
    ["    void refresh();\n  }, [refresh]);", `    if (!enabled) return;
    void refresh();
    if (loader !== listLLMOptions) return;
    const onCatalogSaved = () => {
      // A request started before the save can only describe the previous catalog.
      loadOptions.current = createSingleFlight(loader);
      void refresh({ background: true });
    };
    window.addEventListener("leornian:catalog-saved", onCatalogSaved);
    return () => window.removeEventListener("leornian:catalog-saved", onCatalogSaved);
  }, [enabled, loader, refresh]);`],
  ],
  "components/chat/home/StandaloneComposer.tsx": [
    ['import { listLLMOptions, type LLMOption } from "@/lib/llm-options";',
      'import { useLLMOptions } from "@/hooks/useLLMOptions";'],
    [/  const \[llmOptions, setLLMOptions\][\s\S]*?  const \[ownLLMSelection,/, `  const {
    options: llmOptions,
    activeDefault: activeLLMDefault,
    loading: llmOptionsLoading,
    error: llmOptionsError,
    refresh: refreshLLMOptions,
  } = useLLMOptions(undefined, !hosted);
  const [ownLLMSelection,`],
    [/  const \[llmOptionsLoading, setLLMOptionsLoading\][^\n]*\n  const \[llmOptionsError, setLLMOptionsError\][^\n]*\n/, ""],
    [/  useEffect\(\(\) => \{\n    if \(hosted\) return;\n    let cancelled = false;\n    const run = async \(\) => \{\n      setLLMOptionsLoading\(true\);[\s\S]*?  \}, \[hosted\]\);\n\n/, ""],
    ["        llmOptionsError={llmOptionsError}", "$&\n        onRefreshLLMOptions={() => void refreshLLMOptions({ force: true })}"],
  ],
};
