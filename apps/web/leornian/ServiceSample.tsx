import type { ServiceName } from "@/lib/model-catalog-types";
import { useTranslation } from "react-i18next";

export type Sample =
  | { kind: "audio" | "image"; url: string }
  | { kind: "search"; results: number; citations: number; answer?: string }
  | { kind: "video"; mime: string; bytes: number };

export function serviceSample(service: ServiceName, entry: Record<string, unknown>): Sample | undefined {
  const mime = String(entry.content_type ?? "").split(";")[0].trim().toLowerCase();
  if (service === "tts" && typeof entry.audio_base64 === "string" && /^audio\/[\w.+-]+$/.test(mime)) {
    return { kind: "audio", url: `data:${mime};base64,${entry.audio_base64}` };
  }
  if (service === "imagegen" && typeof entry.image_base64 === "string" && /^image\/(png|jpeg|webp|gif)$/.test(mime)) {
    return { kind: "image", url: `data:${mime};base64,${entry.image_base64}` };
  }
  if (service === "search" && typeof entry.search_result_count === "number") {
    return {
      kind: "search", results: entry.search_result_count,
      citations: Number(entry.citation_count ?? 0), answer: String(entry.answer_preview ?? ""),
    };
  }
  if (service === "videogen" && typeof entry.bytes === "number") return { kind: "video", mime, bytes: entry.bytes };
}

export function ServiceSample({ sample }: { sample: Sample }) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  switch (sample.kind) {
    case "audio":
      return <audio controls preload="none" className="max-w-full" src={sample.url} aria-label={zh ? "语音试听" : "Speech preview"} />;
    case "image":
      return <img alt={zh ? "生成的测试图片" : "Generated test image"} src={sample.url} className="max-h-64 max-w-full rounded-lg" />;
    case "search":
      return <div className="break-words text-xs text-muted-foreground">
        <p>{zh ? `返回 ${sample.results} 条结果，${sample.citations} 条引用` : `${sample.results} results, ${sample.citations} citations`}</p>
        {sample.answer && <p>{sample.answer}</p>}
      </div>;
    case "video":
      return <p className="text-xs text-muted-foreground">{sample.mime} · {sample.bytes.toLocaleString()} {zh ? "字节" : "bytes"}</p>;
  }
}
