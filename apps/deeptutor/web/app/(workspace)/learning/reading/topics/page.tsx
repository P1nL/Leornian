import { Suspense } from "react";
import { ReadingLibraryPage } from "@/components/reading/library/ReadingLibrary";
import { PagePending } from "@/leornian/PageStage";

export default function ReadingTopicsRoute() {
  return <Suspense fallback={<PagePending />}><ReadingLibraryPage /></Suspense>;
}
