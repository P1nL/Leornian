"use client";

import Link from "next/link";
import type { MouseEventHandler } from "react";
import { Info } from "lucide-react";
import { useTranslation } from "react-i18next";
import Tooltip from "@/shared/ui/Tooltip";

interface VersionBadgeProps {
  onNavigate?: MouseEventHandler<HTMLAnchorElement>;
}

export function VersionBadge({ onNavigate }: VersionBadgeProps) {
  const { t } = useTranslation();
  return (
    <Tooltip label={t("About")} side="right">
      <Link
        href="/settings/about"
        prefetch={false}
        onClick={onNavigate}
        aria-label={t("About")}
        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-background/50 hover:text-foreground"
      >
        <Info size={14} aria-hidden="true" />
      </Link>
    </Tooltip>
  );
}
