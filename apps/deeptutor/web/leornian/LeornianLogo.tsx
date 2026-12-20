import type { ReactNode } from "react";
import "./leornian-logo.css";

export function LeornianLogo({
  width, height, alt, className = "", draggable = false, motion, children,
}: {
  width: number; height: number; alt: string; className?: string; draggable?: boolean; motion?: "welcome" | "loading"; children?: ReactNode;
}) {
  return <span className={`leornian-logo ${className}`} data-owl-animated={motion} style={{ width, height }}
    role={alt ? "img" : undefined} aria-label={alt || undefined} aria-hidden={!alt || undefined}>
    {motion !== "welcome" && <img src="/brand/leornian-owl-icon.png" width={width} height={height} alt="" draggable={draggable} />}
    {children}
  </span>;
}
