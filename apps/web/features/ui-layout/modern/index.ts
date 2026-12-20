import dynamic from "next/dynamic";
import { PageBar } from "@/components/sidebar/PageBar";
import { ProductSidebar } from "@/leornian/ProductSidebar";
import type { UiLayoutSlots } from "../types";

/** The dt-exp redesign. Its components live where they always have. */
export const modernSlots: UiLayoutSlots = {
  SidebarShell: ProductSidebar,
  PageBar,
  LearningHome: dynamic(() =>
    import("@/components/learning/LearningDashboard").then((module) => module.LearningDashboard),
  ),
};
