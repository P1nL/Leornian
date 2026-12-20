import { describe, expect, it } from "vitest";
import { fileSelection, mergeWorkText, replaceSelection, tablePreview } from "@/leornian/work-text";

describe("work editing", () => {
  it("preserves non-overlapping user changes when applying or undoing a patch", () => {
    const before = "count = 4\nprint(count)\n";
    const after = "count = 8\nprint(count)\n";
    const mine = before + "# keep\n";
    const merged = mergeWorkText(before, after, mine);
    expect(merged).toBe(after + "# keep\n");
    expect(mergeWorkText(after, before, merged!)).toBe(mine);
    expect(mergeWorkText(after, before, after.replace("8", "19"))).toBeUndefined();
  });

  it("uses the original newline convention and Unicode code point offsets for model selections", () => {
    const area = document.createElement("textarea");
    const source = "🦉\r\nx\r\ny";
    area.value = source;
    area.setSelectionRange(3, 6);
    const range = fileSelection(area, source);
    expect(range).toEqual({ before_text: "x\r\ny", start_offset: 3 });
    expect(replaceSelection(source, range!.start_offset, range!.before_text, "z")).toBe("🦉\r\nz");
    expect(replaceSelection("changed", 3, range!.before_text, "z")).toBeUndefined();
  });

  it("keeps embedded row breaks, delimiters, and escaped quotes inside cells", () => {
    expect(tablePreview('x,y\r\n"1,2","a""b\n多行"\r\n', ",")).toEqual([
      ["x", "y"], ["1,2", 'a"b\n多行'],
    ]);
  });
});
