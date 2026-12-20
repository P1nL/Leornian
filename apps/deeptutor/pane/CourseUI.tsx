import type { ReactNode } from "react";
import { ChevronDown, Download, type LucideIcon } from "lucide-react";
import { pageActionClass } from "./dt-ui";
import { WaitForContent } from "../web/leornian/LoadProgress";
export { LoadProgress as ReadPlaceholder } from "../web/leornian/LoadProgress";

export function ToolHeading({ title, description, action }: {
  title: string; description?: string; action?: ReactNode;
}) {
  return <header className="tool-heading">
    <div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}
  </header>;
}

// Same filter pills as DT's LearningDashboard. Keep native button keyboard behavior.
export function FilterPills<T extends string>({ label, items, value, onChange, segmented = false }: {
  label: string; items: ReadonlyArray<readonly [T, string]>; value: T; onChange: (v: T) => void; segmented?: boolean;
}) {
  return <div className={segmented ? "course-switch" : "flex flex-wrap gap-1"} role="group" aria-label={label}>
    {items.map(([id, name]) => <button type="button" key={id} aria-pressed={id === value}
      className={segmented ? undefined : `rounded-full px-3 py-1.5 text-xs transition-colors ${id === value ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60"}`}
      onClick={() => onChange(id)}>{name}</button>)}
  </div>;
}

export function CourseFold({ title, icon: Icon, quiet, onOpen, children }: {
  title: string; icon?: LucideIcon; quiet?: boolean;
  onOpen?: (open: boolean) => void; children: ReactNode;
}) {
  return <details className={`course-fold${quiet ? " course-fold-quiet" : ""}`}
    onToggle={onOpen && (e => onOpen(e.currentTarget.open))}>
    <summary className={quiet ? "dt-quiet-button" : "dt-panel-row"}>
      {Icon && <Icon size={16} strokeWidth={1.65} aria-hidden />}
      <span>{title}</span><ChevronDown className="course-caret" size={14} aria-hidden />
    </summary>
    <div className="course-fold-body"><WaitForContent.Provider value={null}>{children}</WaitForContent.Provider></div>
  </details>;
}

export function DownloadLink({ href, children }: { href: string; children: ReactNode }) {
  return <a href={href} download className={pageActionClass("secondary")}>
    <Download size={14} aria-hidden />{children}
  </a>;
}
