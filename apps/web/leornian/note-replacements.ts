import type { NoteSuggestion } from "@/lib/notes-api";

function replacementKey(suggestion: NoteSuggestion) {
  if (suggestion.operation !== "replace" || !suggestion.block_id || !suggestion.original ||
      suggestion.status !== "pending" || suggestion.original.type === "learning") return null;
  return JSON.stringify([suggestion.block_id, suggestion.original]);
}

export function currentNoteSuggestions(suggestions: NoteSuggestion[]) {
  const positions = new Map<string, number>();
  const visible: NoteSuggestion[] = [];
  for (const suggestion of suggestions) {
    const key = replacementKey(suggestion);
    const index = key === null ? undefined : positions.get(key);
    if (index !== undefined) visible[index] = suggestion;
    else {
      if (key !== null) positions.set(key, visible.length);
      visible.push(suggestion);
    }
  }
  return visible;
}

export function previousReplacements(suggestions: NoteSuggestion[], selected: NoteSuggestion) {
  const key = replacementKey(selected);
  const index = suggestions.findIndex(item => item.id === selected.id);
  if (key === null || index < 1) return [];
  return suggestions.slice(0, index).filter(item => replacementKey(item) === key);
}
