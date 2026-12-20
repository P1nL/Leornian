"use client";

import { useMemo } from "react";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { tablePreview } from "./work-text";
import styles from "./WorkSurface.module.css";

export function WorkContent({ path, content, zh }: { path: string; content: string; zh: boolean }) {
  const rows = useMemo(() => /\.(csv|tsv)$/i.test(path)
    ? tablePreview(content, /\.tsv$/i.test(path) ? "\t" : ",") : undefined, [content, path]);
  if (rows) return <div className={styles.preview}>
    {rows.length > 200 && <p className="pb-2 text-xs text-muted-foreground">
      {zh ? "预览前 200 行" : "Previewing the first 200 rows"}
    </p>}
    <table><tbody>{rows.slice(0, 200).map((row, index) =>
      <tr key={index}>{row.map((value, column) => <td key={column}>{value}</td>)}</tr>)}</tbody></table>
  </div>;
  if (/\.json$/i.test(path)) {
    let formatted: string;
    try { formatted = JSON.stringify(JSON.parse(content), null, 2); }
    catch { return <p role="alert" className={styles.error}>{zh ? "请检查 JSON 格式" : "Check the JSON syntax"}</p>; }
    return <pre className={styles.preview}>{formatted}</pre>;
  }
  if (/\.(md|mdx|markdown|txt|tex)$/i.test(path) || !/\.[a-z0-9]+$/i.test(path)) {
    return <div className={styles.preview}>
      <MarkdownRenderer content={content} variant="prose" allowHtml={false} enableImages={false} enableMermaid={false} />
    </div>;
  }
  return <pre className={styles.preview}>{content}</pre>;
}
