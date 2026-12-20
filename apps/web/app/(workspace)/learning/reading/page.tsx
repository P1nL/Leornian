import { PagePending } from "@/leornian/PageStage";
import { Suspense } from "react";

import { MaterialLibraryPage } from "@/components/reading/library/MaterialLibrary";

export default function ImmersiveReadingLibraryRoute() {
  return (
    <Suspense fallback={<PagePending />}>
      <MaterialLibraryPage />
    </Suspense>
  );
}
