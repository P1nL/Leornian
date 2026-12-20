"use client";

import { useCallback, useLayoutEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { navigateTask, scopedUrl } from "@/lib/workspace-scope";

export function useCourseHash() {
  const pathname = usePathname();
  const search = useSearchParams();
  const [hash, setHash] = useState("");
  useLayoutEffect(() => {
    const update = () => setHash(window.location.hash);
    update();
    window.addEventListener("hashchange", update);
    window.addEventListener("popstate", update);
    return () => {
      window.removeEventListener("hashchange", update);
      window.removeEventListener("popstate", update);
    };
  }, [pathname, search]);
  return hash;
}

export function useOpenCourseLocation() {
  const router = useRouter();
  return useCallback((href: string) => {
    const target = new URL(scopedUrl(href), location.origin);
    if (target.pathname === location.pathname && target.search === location.search) {
      if (target.hash !== location.hash) {
        history.pushState(null, "", target.pathname + target.search + target.hash);
        window.dispatchEvent(new Event("hashchange"));
      }
    } else navigateTask(href, router.push);
  }, [router]);
}
