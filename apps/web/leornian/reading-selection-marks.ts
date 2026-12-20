import type { SelectionPayload } from "@/components/reading/PdfDocumentView";
import type { AnnotationItem } from "@/lib/reading-api";

type TextMark = "highlight" | "underline";

function sameRange(mark: AnnotationItem, selection: SelectionPayload): boolean {
  const selectedPosition = selection.selectors?.find((selector) => selector.type === "TextPositionSelector");
  const markedPosition = mark.selectors?.find((selector) => selector.type === "TextPositionSelector");
  if (selectedPosition || markedPosition) {
    return !!selectedPosition && !!markedPosition &&
      markedPosition.start === selectedPosition.start && markedPosition.end === selectedPosition.end;
  }
  if (selection.sourceAnchor || mark.source_anchor) return selection.sourceAnchor === mark.source_anchor;
  if (!selection.rects.length || selection.rects.length !== mark.rects.length) return false;
  return selection.rects.every((rect, index) =>
    rect.every((value, axis) => Math.abs(value - mark.rects[index][axis]) < 0.001),
  );
}

export function findSelectionMark(
  marks: AnnotationItem[],
  selection: SelectionPayload,
  revision: number,
  kind: TextMark,
  justCreatedId?: string,
): AnnotationItem | undefined {
  return marks.find((mark) =>
    (mark.material_revision ?? 1) === revision &&
    mark.locator === selection.locator &&
    mark.kind === kind &&
    mark.author === "user" &&
    !mark.note &&
    mark.resolution !== "ambiguous" &&
    mark.resolution !== "unresolved" &&
    (mark.annotation_id === justCreatedId || sameRange(mark, selection)),
  );
}
