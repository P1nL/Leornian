import {
  MAX_READING_REFERENCE_MATERIALS,
  MAX_READING_REFERENCE_UNITS,
  countSelectedReadingUnits,
  type ReadingReferencePayload,
  type SelectedReadingReference,
} from "@/lib/reading-references";

export function addReadingPage(
  current: SelectedReadingReference[],
  material: Omit<SelectedReadingReference, "units">,
  page: SelectedReadingReference["units"][number],
): SelectedReadingReference[] {
  const match = current.find(
    (entry) => entry.materialId === material.materialId && entry.revision === material.revision,
  );
  if (
    match?.units.some((unit) => unit.locator === page.locator) ||
    countSelectedReadingUnits(current) >= MAX_READING_REFERENCE_UNITS ||
    (!current.some((entry) => entry.materialId === material.materialId) &&
      new Set(current.map((entry) => entry.materialId)).size >= MAX_READING_REFERENCE_MATERIALS)
  ) return current;

  return match
    ? current.map((entry) => entry === match ? { ...entry, units: [...entry.units, page] } : entry)
    : [...current, { ...material, units: [page] }];
}

export function discardSubmittedReadingPages(
  current: SelectedReadingReference[],
  submitted: ReadingReferencePayload[],
): SelectedReadingReference[] {
  return current.flatMap((entry) => {
    const reference = submitted.find(
      (sent) => sent.material_id === entry.materialId && sent.revision === entry.revision,
    );
    if (!reference) return [entry];
    const units = entry.units.filter((unit) => !reference.locators.includes(unit.locator));
    return units.length ? [{ ...entry, units }] : [];
  });
}
