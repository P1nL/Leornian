export type SpanChange = { start: number; end: number; insert: string };

// A single contiguous edit can be rebased without replacing another writer's text.
function change(base: string, next: string): SpanChange {
  let start = 0;
  const shared = Math.min(base.length, next.length);
  while (start < shared && base[start] === next[start]) start++;
  let suffix = 0;
  while (start + suffix < shared
    && base[base.length - 1 - suffix] === next[next.length - 1 - suffix]) suffix++;
  return { start, end: base.length - suffix, insert: next.slice(start, next.length - suffix) };
}

function splice(text: string, operation: SpanChange) {
  return text.slice(0, operation.start) + operation.insert + text.slice(operation.end);
}

export function mergeWorkText(base: string, mine: string, disk: string): string | undefined {
  if (base === disk || mine === disk) return mine;
  if (base === mine) return disk;
  const a = change(base, mine), b = change(base, disk);
  if (a.start === b.start) return undefined;
  if (a.end <= b.start) return splice(splice(base, b), a);
  if (b.end <= a.start) return splice(splice(base, a), b);
  return undefined;
}

export function replaceSelection(content: string, offset: number, original: string, replacement: string) {
  const start = Array.from(content).slice(0, offset).join("").length;
  if (!content.startsWith(original, start)) return undefined;
  return splice(content, { start, end: start + original.length, insert: replacement });
}

// Textarea offsets use UTF-16 and collapse CRLF. The model reads the file as Unicode text.
export function fileSelection(element: HTMLTextAreaElement, source = element.value) {
  const { value, selectionStart, selectionEnd } = element;
  if (selectionStart === selectionEnd) return;
  const start = value.slice(0, selectionStart);
  const selected = value.slice(selectionStart, selectionEnd);
  if (!selected.trim()) return;
  const crlf = source.includes("\r\n");
  const before_text = crlf ? selected.replaceAll("\n", "\r\n") : selected;
  const prefix = crlf ? start.replaceAll("\n", "\r\n") : start;
  if (Array.from(before_text).length > 32768 || !source.startsWith(prefix + before_text)) return;
  return { before_text, start_offset: Array.from(prefix).length };
}

export function tablePreview(text: string, delimiter: string) {
  const rows: string[][] = [];
  let value = "", quoted = false;
  let row: string[] = [];
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (char === '"') {
      if (quoted && text[i + 1] === '"') { value += '"'; i++; }
      else quoted = !quoted;
    } else if (!quoted && (char === delimiter || char === "\n" || char === "\r")) {
      row.push(value);
      value = "";
      if (char !== delimiter) {
        if (char === "\r" && text[i + 1] === "\n") i++;
        rows.push(row);
        row = [];
        if (rows.length >= 201) return rows;
      }
    } else value += char;
  }
  if (value || row.length) rows.push([...row, value]);
  return rows;
}
