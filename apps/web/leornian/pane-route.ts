export type CourseView = "study" | "bank" | "notifications";
export type PaneView = CourseView | "provider-models" | "roles" | "environment" | "toolkit" | "memory";
export const panePath = process.env.NEXT_PUBLIC_LEORNIAN_PANE_PATH ?? "/leornian-pane/index.html";

export function isCourseView(value: string | null): value is CourseView {
  return value === "study" || value === "bank" || value === "notifications";
}

export function isCourseHash(value: unknown): value is string {
  return typeof value === "string" && value.length < 1200 && /^#\/c\/(?:new|[0-9a-f-]{36})(?:\?[^#]*)?$/.test(value);
}
