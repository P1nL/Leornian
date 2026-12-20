import { Bell, BookOpen, Bookmark, CalendarDays, Columns3, PenLine } from "lucide-react";
import { workbenchRoutes } from "./workbench-routes";
import { navVisibleUnderPolicy } from "@/components/sidebar/nav-entries";
import zh from "../locales/zh/programming.json";
import en from "../locales/en/programming.json";

export const studyHref = "/programming/study";
export const studyConversationHref = (id: string) => `${studyHref}#/c/${encodeURIComponent(id)}`;
export const newStudyHref = studyConversationHref("new");
export const studyFavoriteSource = "programming_study";
export const bankHref = "/programming/bank";

export function programmingLabels(language: string) {
  return language.startsWith("zh") ? zh : en;
}

export function workbenchPages(t: (key: string) => string, language: string, allowed: readonly string[] | null) {
  const labels = programmingLabels(language);
  const tools = [
    { href: workbenchRoutes.calendar, label: t("Calendar"), icon: CalendarDays, account: true },
    { href: workbenchRoutes.board, label: t("Board"), icon: Columns3 },
    { href: workbenchRoutes.notes, label: t("Co-Writer"), icon: PenLine },
  ].filter(page => navVisibleUnderPolicy(page.href, allowed));
  return [
    ...tools,
    ...(!allowed || allowed.includes("reading")
      ? [{ href: workbenchRoutes.reading, label: t("Reading"), icon: BookOpen }] : []),
    ...(navVisibleUnderPolicy("/space", allowed) ? [
      { href: workbenchRoutes.favorites, label: labels.favorites, icon: Bookmark },
      { href: workbenchRoutes.knowledge, label: t("Knowledge Center"), icon: BookOpen },
    ] : []),
    ...(navVisibleUnderPolicy("/chat", allowed)
      ? [{ href: workbenchRoutes.updates, label: labels.notifications, icon: Bell }] : []),
  ];
}
