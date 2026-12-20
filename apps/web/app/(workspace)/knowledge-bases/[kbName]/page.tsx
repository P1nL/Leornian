"use client";

import { PagePending } from "@/leornian/PageStage";
import { Suspense } from "react";
import KnowledgePage from "@/components/knowledge/KnowledgePage";

export default function Page() {
  return (
    <Suspense fallback={<PagePending />}>
      <KnowledgePage />
    </Suspense>
  );
}
