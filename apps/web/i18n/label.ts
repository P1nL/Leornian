import i18n from "i18next";

// Settings and usage summaries can render before the language catalog is ready.
export function translate(label: string, values: Record<string, string | number> = {}) {
  if (i18n.isInitialized) return i18n.t(label, values);
  return label.replace(/\{\{(\w+)\}\}/g, (placeholder, name) => String(values[name] ?? placeholder));
}
