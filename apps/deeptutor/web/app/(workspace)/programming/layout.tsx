"use client";

import type { ReactNode } from "react";
import { useSelectedLayoutSegment } from "next/navigation";
import { Frame } from "@/leornian/Programming";
import { isCourseView } from "@/leornian/pane-route";

export default function ProgrammingLayout({ children }: { children: ReactNode }) {
  const section = useSelectedLayoutSegment();
  return isCourseView(section) ? <Frame view={section} /> : children;
}
