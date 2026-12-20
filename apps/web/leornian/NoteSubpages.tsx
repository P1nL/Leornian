"use client";

import Link from "next/link";
import { FileText, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useState, type MouseEvent } from "react";
import { deleteCoWriterDocument } from "@/lib/co-writer-api";
import { notifyCoWriterChanged } from "@/lib/co-writer-events";
import type { NoteSummary } from "@/lib/notes-api";

export function NoteSubpages({ pages, parentId, embedded, navigate, onDeleted }: {
  pages: NoteSummary[];
  parentId: string;
  embedded: boolean;
  navigate: (event: MouseEvent<HTMLAnchorElement>, id: string) => void;
  onDeleted: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [deleting, setDeleting] = useState<string | null>(null);
  const [error, setError] = useState<{ id: string; message: string } | null>(null);
  async function remove(id: string) {
    if (deleting) return;
    setDeleting(id);
    setError(null);
    try {
      await deleteCoWriterDocument(id);
      notifyCoWriterChanged();
      onDeleted();
    } catch (reason) {
      setError({ id, message: reason instanceof Error ? reason.message : String(reason) });
    } finally {
      setDeleting(null);
    }
  }
  const children = pages.filter(page => page.parent_id === parentId)
    .sort((left, right) => right.updated_at - left.updated_at);
  if (!children.length) return null;
  const zh = i18n.language.startsWith("zh");
  const time = new Intl.DateTimeFormat(zh ? "zh-CN" : i18n.language, { dateStyle: "short", timeStyle: "medium" });
  return <details className="mx-[var(--note-gutter)] mb-3 text-sm">
    <summary className="w-fit cursor-pointer py-1 text-muted-foreground hover:text-foreground">
      {zh ? `子页面（${children.length}）` : `Subpages (${children.length})`}
    </summary>
    <div className="max-h-64 overflow-y-auto">
      {children.map(page => (
        <div key={page.id} className="flex flex-wrap items-center rounded-lg hover:bg-[var(--secondary)]">
        <Link href={`/co-writer/${page.id}`}
          target={embedded ? "_blank" : undefined} rel={embedded ? "noopener noreferrer" : undefined}
          onClick={embedded ? undefined : event => navigate(event, page.id)}
          className="flex min-w-0 flex-1 items-center gap-2 px-2 py-2">
          <FileText size={15} className="shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1">
            <span className="block truncate">{page.title || t("Untitled")}</span>
            <span className="block truncate text-xs text-muted-foreground">{page.preview}</span>
          </span>
          <time className="shrink-0 text-xs tabular-nums text-muted-foreground">{time.format(page.updated_at * 1000)}</time>
        </Link>
        <button type="button" className="dt-note-icon-button hover:text-[var(--destructive)]"
          title={t("Delete page")} aria-label={`${t("Delete page")}: ${page.title || t("Untitled")}`}
          aria-busy={deleting === page.id} disabled={deleting !== null}
          onClick={() => void remove(page.id)}>
          <Trash2 size={15} />
        </button>
        {error?.id === page.id && (
          <span role="alert" className="w-full px-2 pb-2 text-xs text-[var(--destructive)]">{error.message}</span>
        )}
        </div>
      ))}
    </div>
  </details>;
}
