"use client";

import { Check, MessagesSquare } from "lucide-react";
import { useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { ReadingConversation, ReadingWorkspaceTab } from "@/lib/reading-workspace-api";
import Tooltip from "@/shared/ui/Tooltip";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import { Popup } from "./Expand";

export function ReadingHistory({ conversations, tabs, currentId, onSelect, onRefresh }: {
  conversations: ReadingConversation[];
  tabs: ReadingWorkspaceTab[];
  currentId: string | null;
  onSelect: (conversation: ReadingConversation) => void;
  onRefresh: () => Promise<ReadingConversation[]>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("ready");
  const menu = useMenuPopover<HTMLDivElement>(open, setOpen);
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const label = t("navigation.chatRecords");
  const documents = new Map(tabs.map(({ material }) => [
    material.material_id, material.title.trim() || material.filename,
  ]));

  function refresh() {
    setStatus("loading");
    void onRefresh().then(() => setStatus("ready"), () => setStatus("error"));
  }

  return (
    <div ref={menu}>
      <Tooltip label={label} side="bottom" suppressed={open}>
        <button ref={trigger} type="button" className="dt-companion-icon"
          aria-label={label} aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined}
          onClick={() => {
            setOpen(!open);
            if (!open) refresh();
          }}>
          <MessagesSquare size={14} aria-hidden />
        </button>
      </Tooltip>
      <Popup open={open} id={id} role="menu" aria-label={label}
        className="dt-reading-choices absolute right-2 top-full mt-1 w-72 max-w-[calc(100%-1rem)] rounded-xl border border-[var(--border)] bg-[var(--popover)] p-1.5 text-[12px] shadow-md">
        <p className="px-2.5 pb-1 pt-1.5 text-[11px] font-medium text-[var(--muted-foreground)]">
          {t("Reading conversations")}
        </p>
        <div className="grid max-h-[min(18rem,50dvh)] gap-1 overflow-y-auto">
          {conversations.map(conversation => {
            const current = conversation.session_id === currentId;
            const document = documents.get(conversation.active_material_id ?? "");
            const title = conversation.title.trim() || t("Reading conversation");
            const descriptionId = document ? `${id}-${conversation.session_id}` : undefined;
            return <button key={conversation.session_id} type="button" role="menuitem"
              aria-label={title} aria-describedby={descriptionId} aria-current={current ? "page" : undefined}
              className="flex min-w-0 items-center gap-2 rounded-md px-2.5 py-2 text-left transition-colors hover:bg-[var(--muted)] focus-visible:bg-[var(--muted)] aria-[current=page]:bg-[var(--secondary)]"
              onClick={() => {
                setOpen(false);
                trigger.current?.focus({ preventScroll: true });
                onSelect(conversation);
              }}>
              <span className="grid min-w-0 flex-1 gap-0.5">
                <span className="truncate font-medium">{title}</span>
                {document && <span id={descriptionId} className="truncate text-[11px] text-[var(--muted-foreground)]">{document}</span>}
              </span>
              {current && <Check size={13} className="shrink-0 text-[var(--muted-foreground)]" aria-hidden />}
            </button>;
          })}
        </div>
        {status === "error" ? (
          <button type="button" role="menuitem" onClick={refresh}
            className="mt-1 w-full rounded-md px-2.5 py-2 text-left text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:bg-[var(--muted)]">
            {t("Retry")}
          </button>
        ) : !conversations.length && (
          <p role="status" className="px-2.5 py-2 text-[var(--muted-foreground)]">
            {t(status === "loading" ? "Reading conversations…" : "No conversations yet")}
          </p>
        )}
      </Popup>
    </div>
  );
}
