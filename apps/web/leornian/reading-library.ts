import { learningLibrary, libraryItemKey } from "@/lib/learning-library";
import type { ReadingLibraryMaterial, ReadingWorkspace } from "@/lib/reading-workspace-api";

export function isDocumentReader(workspaceId: string) {
  return workspaceId.startsWith("rd_");
}

export function visibleTopics<T extends { workspace_id: string }>(rows: T[]) {
  return rows.filter(row => !isDocumentReader(row.workspace_id));
}

export async function readingLibrary() {
  const [library, topics] = await Promise.all([
    learningLibrary<ReadingLibraryMaterial>("materials"),
    learningLibrary<ReadingWorkspace>("reading"),
  ]);
  return {
    materials: library.items.map(row => ({ ...row, collections: visibleTopics(row.collections ?? []) })),
    topics: visibleTopics(topics.items),
  };
}

export function materialKey(material: ReadingLibraryMaterial) {
  return libraryItemKey(material, material.material_id);
}

export function missingMaterials(topic: ReadingWorkspace, selected: ReadingLibraryMaterial[]) {
  const held = new Set(topic.tabs.map(tab => tab.material.material_id));
  return selected.filter(item =>
    (item.content_workspace_id ?? "") === (topic.content_workspace_id ?? "") && !held.has(item.material_id));
}
