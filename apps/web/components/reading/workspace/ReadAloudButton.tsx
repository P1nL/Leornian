"use client";

import { Loader2, Sparkles } from "lucide-react";

import { useReadingActions } from "@/components/reading/reading-actions-context";
import Tooltip from "@/shared/ui/Tooltip";

const READ_ALOUD_KEY = "read_aloud:read";

export function PageToolButtons({ disabled }: { disabled?: boolean }) {
  const shared = useReadingActions();
  if (!shared || shared.ageMode !== "default") return null;
  const buttonClass =
    "flex size-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-40";
  return (
    <>
      {shared.actions
        .filter(
          (entry) => !entry.needsSelection && entry.key !== READ_ALOUD_KEY,
        )
        .map((entry) => {
          const busy = shared.busyKey === entry.key;
          return (
            <Tooltip key={entry.key} label={entry.label}>
              <button
                type="button"
                disabled={disabled || busy}
                onClick={() => void shared.run(entry)}
                aria-label={entry.label}
                className={buttonClass}
              >
                {busy ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Sparkles size={14} />
                )}
              </button>
            </Tooltip>
          );
        })}
    </>
  );
}
