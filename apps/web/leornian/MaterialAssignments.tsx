"use client";

import { useActiveWorkspaceId } from "@/hooks/useActiveWorkspaceId";
import { ReadState, useCopy, useCourseRead } from "./CourseSettings";
import { CourseAssignment, EmbeddingAssignment } from "./MaterialQuickSetup";
import type { MaterialConfig } from "./material-setup";

export default function MaterialAssignments() {
  const c = useCopy();
  const scope = useActiveWorkspaceId();
  const read = useCourseRead<MaterialConfig>("/v1/model-configuration");
  return <section key={scope} aria-label={c("资料模型", "Material models")} className="min-w-0 border-t border-border/60 pt-4">
    <h3 className="mb-3 px-3 text-[15px] font-semibold">{c("资料处理与检索", "Material processing and retrieval")}</h3>
    {!read.data ? <ReadState {...read} /> : !read.data.capabilities?.includes("explicit-role-assignment.v1")
      ? <p role="alert">{c("请更新服务后再配置模型。", "Update the service to configure models.")}</p> : <>
        <CourseAssignment config={read.data} service="ocr" />
        <EmbeddingAssignment config={read.data} />
        <CourseAssignment config={read.data} service="rerank" />
      </>}
  </section>;
}
