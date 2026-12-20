export const priceUnits = {
  requests: ["千次请求", "1,000 requests"],
  tokens: ["百万 Token", "1M tokens"],
  characters: ["千字符", "1,000 characters"],
  audio_seconds: ["分钟音频", "minute of audio"],
  video_seconds: ["秒视频", "second of video"],
  images: ["张图片", "image"],
  pages: ["页文档", "page"],
} as const;

export const serviceUnits = {
  embedding: ["tokens", "characters", "requests"],
  rerank: ["requests", "tokens"],
  ocr: ["pages", "tokens", "requests"],
  search: ["requests"],
  stt: ["audio_seconds", "requests"],
  tts: ["characters", "audio_seconds", "requests"],
  imagegen: ["images", "requests"],
  videogen: ["video_seconds", "requests"],
} as const;

export type PricedService = keyof typeof serviceUnits;
export type ServiceRate = { currency: string; unit: keyof typeof priceUnits; price?: number };
export type ServiceRates = Partial<Record<PricedService, Record<string, ServiceRate>>>;

export const serviceNames = {
  llm: ["语言模型", "Language model"],
  embedding: ["嵌入模型", "Embedding"],
  rerank: ["检索重排", "Reranking"],
  ocr: ["文字识别", "OCR"],
  search: ["联网搜索", "Web search"],
  stt: ["语音识别", "Speech to text"],
  tts: ["语音合成", "Text to speech"],
  imagegen: ["图片生成", "Image generation"],
  videogen: ["视频生成", "Video generation"],
} as const;

const quantityLabels = {
  tokens: ["Token", "tokens"],
  characters: ["字符", "characters"],
  audio_seconds: ["秒音频", "seconds of audio"],
  video_seconds: ["秒视频", "seconds of video"],
  images: ["张图片", "images"],
  pages: ["页文档", "pages"],
} as const;

export function serviceQuantities(quantities: Record<string, number> | undefined, zh: boolean) {
  return Object.entries(quantityLabels).flatMap(([unit, names]) => {
    const count = quantities?.[unit];
    return count == null ? [] : [`${count.toLocaleString(zh ? "zh" : "en")} ${names[zh ? 0 : 1]}`];
  }).join(" · ");
}
