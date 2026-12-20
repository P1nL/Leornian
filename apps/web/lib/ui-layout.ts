export type UiLayout = "classic" | "modern";

export const UI_LAYOUTS: readonly UiLayout[] = ["modern"];
export const DEFAULT_UI_LAYOUT: UiLayout = "modern";
export const UI_LAYOUT_STORAGE_KEY = "deeptutor.ui-layout";
export const UI_LAYOUT_EVENT = "deeptutor:ui-layout";
export const UI_LAYOUT_ATTRIBUTE = "data-ui-layout";

export function isUiLayout(value: unknown): value is UiLayout {
  return value === DEFAULT_UI_LAYOUT;
}
export function readStoredUiLayout(): UiLayout {
  return DEFAULT_UI_LAYOUT;
}
export function applyUiLayoutToDocument(_layout: UiLayout): void {
  if (typeof document !== "undefined") document.documentElement.setAttribute(UI_LAYOUT_ATTRIBUTE, DEFAULT_UI_LAYOUT);
}
export function writeStoredUiLayout(_layout: UiLayout): void {
  applyUiLayoutToDocument(DEFAULT_UI_LAYOUT);
}
