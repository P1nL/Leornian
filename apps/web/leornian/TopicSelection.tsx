"use client";

import { useTranslation } from "react-i18next";
import { FolderPlus, X } from "lucide-react";

export function TopicSelection({ selecting, count, onSelect, onAssign, onCancel }: {
  selecting: boolean;
  count: number;
  onSelect: () => void;
  onAssign: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const button = "inline-flex h-8 items-center gap-1.5 rounded-lg px-2 text-[12px] hover:bg-[var(--muted)] disabled:opacity-40";
  return <div className="flex flex-wrap items-center gap-1">
    {selecting && <span className="px-1 text-xs tabular-nums text-[var(--muted-foreground)]">
      {t("reading.selectionCount", { count })}
    </span>}
    <button type="button" className={button} disabled={selecting && !count}
      aria-label={selecting ? t("reading.addSelection") : undefined}
      onClick={selecting ? onAssign : onSelect}>
      <FolderPlus size={14} aria-hidden />
      {selecting ? t("Add to a collection") : t("reading.selectForTopic")}
    </button>
    {selecting && <button type="button" className={button} onClick={onCancel}>
      <X size={14} aria-hidden />{t("Cancel")}
    </button>}
  </div>;
}
