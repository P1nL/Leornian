"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Copy, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { copyText } from "@/lib/clipboard";
import Tooltip from "@/shared/ui/Tooltip";
import { UsageFooter } from "./UsageFooter";
import type { ReplyUsage } from "./CourseCallDetails";
export type { ReplyUsage } from "./CourseCallDetails";

export type CopyHandler = (content: string) => Promise<void>;

export function CopyActionButton({ content, onCopy }: { content: string; onCopy?: CopyHandler }) {
  const { t } = useTranslation();
  const [outcome, setOutcome] = useState<"idle" | "copied" | "failed">("idle");
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timerRef.current) clearTimeout(timerRef.current);
  }, []);

  const label = outcome === "copied" ? t("Copied")
    : outcome === "failed" ? t("Could not copy") : t("Copy");
  return (
    <Tooltip label={label} side="top">
      <button
        type="button"
        onClick={(event) => {
          const ownerDocument = event.currentTarget.ownerDocument;
          const settle = (next: "copied" | "failed") => {
            setOutcome(next);
            if (timerRef.current) clearTimeout(timerRef.current);
            timerRef.current = setTimeout(() => setOutcome("idle"), 1600);
          };
          void Promise.resolve()
            .then(() => onCopy ? onCopy(content) : copyText(content, ownerDocument))
            .then(() => settle("copied"), () => settle("failed"));
        }}
        aria-live="polite"
        aria-label={label}
        className={`inline-flex items-center justify-center rounded-md p-1 transition-colors ${
          outcome === "copied" ? "text-[var(--primary)]"
            : outcome === "failed" ? "text-[var(--destructive)]"
              : "text-[var(--muted-foreground)] hover:bg-[var(--muted)]/50 hover:text-[var(--foreground)]"
        }`}
      >
        {outcome === "copied" ? <Check size={15} strokeWidth={2} />
          : outcome === "failed" ? <X size={15} strokeWidth={2} /> : <Copy size={15} strokeWidth={1.5} />}
      </button>
    </Tooltip>
  );
}

export function ReplyFooter({ content, onCopy, children, usage }: {
  content?: string;
  onCopy?: CopyHandler;
  children?: ReactNode;
  usage?: ReplyUsage;
}) {
  if (!content && !children && !usage) return null;
  return (
    <div data-reply-footer className="mt-3 flex items-center">
      {(content || children) && (
        <div className="flex shrink-0 items-center gap-1">
          {content && <CopyActionButton content={content} onCopy={onCopy} />}
          {children}
        </div>
      )}
      {usage && (
        <div className="flex min-w-0 flex-1 justify-end pl-2 [container-type:inline-size]">
          <UsageFooter turn={usage.turn} session={usage.session} />
        </div>
      )}
    </div>
  );
}
