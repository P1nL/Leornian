export const workbenchRoutes = {
  calendar: "/calendar",
  board: "/kanban",
  notes: "/co-writer",
  reading: "/learning/reading",
  favorites: "/notebooks",
  knowledge: "/knowledge-bases",
  updates: "/programming/notifications",
} as const;

export const readingTabs = [workbenchRoutes.reading, `${workbenchRoutes.reading}/topics`];
const localPages = new Set<string>([
  ...Object.values(workbenchRoutes), ...readingTabs, "/programming/study", "/programming/bank",
  "/programming/toolkit", "/learning", "/learning/new", "/learning/practice", "/learning/mastery",
  "/learning/books", "/space/questions", "/agents", "/profile", "/admin/users",
]);

export function isWorkbenchPage(path?: string | null) {
  return !!path && localPages.has(path);
}

export function isNoteDocument(path?: string | null) {
  return !!path && /^\/co-writer\/[^/]+$/.test(path);
}

export function workbenchDetailParent(path?: string | null) {
  if (isNoteDocument(path)) return workbenchRoutes.notes;
  if (path && /^\/notebooks\/[^/]+$/.test(path)) return workbenchRoutes.favorites;
  if (path && /^\/knowledge-bases\/[^/]+$/.test(path)) return workbenchRoutes.knowledge;
  if (path && /^\/chat\/[^/]+$/.test(path)) return "/chat";
  if (path && /^\/memory\/(?:l[123](?:\/[^/]+)?|graph)$/.test(path)) return "/memory";
  if (path && /^\/learning\/reading\/folders\/[^/]+$/.test(path)) return readingTabs[1];
  if (path && !readingTabs.includes(path) && /^\/learning\/reading\/(?!materials$)[^/]+(?:\/sessions(?:\/[^/]+)?)?$/.test(path)) {
    return workbenchRoutes.reading;
  }
  if (path && /^\/learning\/mastery\/[^/]+(?:\/sessions(?:\/[^/]+)?)?$/.test(path)) return "/learning/mastery";
  if (path && /^\/learning\/books\/[^/]+(?:\/pages\/[^/]+)?$/.test(path)) return "/learning/books";
  return null;
}
