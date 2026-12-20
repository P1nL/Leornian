"use client";

import type { LucideIcon } from "lucide-react";
import { createContext, useContext, useEffect } from "react";

/**
 * One entry in the workspace's single ⋯ menu.
 *
 * The document and collection actions share the reader's menu.
 */
export interface WorkspaceMenuItem {
  key: string;
  icon: LucideIcon;
  label: string;
  hint?: string;
  /** A setting that is on (shown with a check), not an action. */
  active?: boolean;
  disabled?: boolean;
  spinning?: boolean;
  /**
   * Shown below the `md` breakpoint only — a control the converged mobile
   * header moved into this menu (#916). Desktop keeps it where it was, so
   * the menu does not offer it twice.
   */
  mobileOnly?: boolean;
  onSelect: () => void;
}

export type WorkspaceMenuSection = "material";

export interface WorkspaceMenuHost {
  register: (
    section: WorkspaceMenuSection,
    items: WorkspaceMenuItem[] | null,
  ) => void;
}

export const WorkspaceMenuContext = createContext<WorkspaceMenuHost | null>(
  null,
);

/**
 * Publish a panel's menu items to the workspace's ⋯ menu.
 *
 * Returns whether a workspace is listening: a panel rendered on its own keeps
 * its own ⋯, since nothing else would show these actions. `items` must be
 * memoised, or every render re-registers and re-renders the workspace.
 */
export function useWorkspaceMenuSection(
  section: WorkspaceMenuSection,
  items: WorkspaceMenuItem[] | null,
): boolean {
  const host = useContext(WorkspaceMenuContext);
  useEffect(() => {
    if (!host) return;
    host.register(section, items);
  }, [host, items, section]);
  useEffect(() => {
    if (!host) return;
    return () => host.register(section, null);
  }, [host, section]);
  return host !== null;
}
