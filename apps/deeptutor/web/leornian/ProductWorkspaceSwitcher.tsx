"use client";

import { LeornianLogo } from "./LeornianLogo";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { WorkspaceChoiceList } from "@/components/sidebar/WorkspaceMenu";
import { normalizeVersionTag } from "@/lib/version";
import Tooltip from "@/shared/ui/Tooltip";
import { useMenuPopover } from "@/shared/ui/useMenuPopover";
import { Popup } from "./Expand";

export function ProductWorkspaceSwitcher({ rail, onChoose }: { rail: boolean; onChoose: () => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const rootRef = useMenuPopover<HTMLDivElement>(open, setOpen);
  const version = normalizeVersionTag(process.env.NEXT_PUBLIC_APP_VERSION);
  const label = t("Workspace");

  return <div ref={rootRef} className={`dt-workspace-menu${rail ? " is-rail" : ""}`}
    onBlur={event => {
      if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}>
    <Tooltip label={label} description={t("navigation.scopeAction")} side={rail ? "right" : "top"} suppressed={open}>
      <button type="button" aria-label={label} aria-haspopup="menu" aria-controls={menuId} aria-expanded={open}
        onClick={() => setOpen(value => !value)} className="dt-workspace-trigger">
        <LeornianLogo width={28} height={28} alt="" />
      </button>
    </Tooltip>
    <Popup open={open} id={menuId} role="menu" aria-label={label} className="dt-popover dt-workspace-panel">
      <WorkspaceChoiceList showManagement={false} onChoose={() => {
        setOpen(false);
        onChoose();
      }} />
      {version && <>
        <div className="dt-menu-divider" />
        <div className="dt-menu-footer">{version}</div>
      </>}
    </Popup>
  </div>;
}
