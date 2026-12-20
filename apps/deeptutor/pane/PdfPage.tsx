import { useEffect, useRef, useState } from "react";
import { InlineAlert } from "./dt-ui";
import {
  cropLayout,
  inkBoxFromPixels,
} from "../../../.local/upstream/DeepTutor-product/web/lib/pdf-page-geometry";
export default function PdfPage({
  url,
  label,
}: {
  url: string;
  label: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    [error, setError] = useState(""),
    [trim, setTrim] = useState(true);
  useEffect(() => {
    const c = new AbortController();
    setError("");
    void (async () => {
      const r = await fetch(url, { signal: c.signal, cache: "no-store" });
      if (!r.ok) throw Error("原页不可用，请重新检查教材授权。");
      const image = await createImageBitmap(await r.blob());
      try {
        const el = canvas.current;
        if (!el || c.signal.aborted) return;
        const temp = document.createElement("canvas");
        temp.width = 300;
        temp.height = Math.max(
          1,
          Math.round((300 * image.height) / image.width),
        );
        const ctx = temp.getContext("2d")!;
        ctx.drawImage(image, 0, 0, temp.width, temp.height);
        const box = trim
          ? inkBoxFromPixels(
              ctx.getImageData(0, 0, temp.width, temp.height).data,
              temp.width,
              temp.height,
            )
          : null;
        const layout = cropLayout(image.width, image.height / image.width, box);
        const scale = layout.fullWidth / image.width;
        el.width = Math.round(layout.visibleWidth / scale);
        el.height = image.height;
        el.getContext("2d")!.drawImage(
          image,
          -Math.round(layout.offsetX / scale),
          0,
        );
      } finally {
        image.close();
      }
    })().catch((e) => {
      if (!c.signal.aborted) setError(e.message);
    });
    return () => {
      c.abort();
      if (canvas.current) canvas.current.width = 0;
    };
  }, [url, trim]);
  return (
    <figure className="reader-figure">
      <figcaption>{label}</figcaption>
      <label className="tool-check">
        <input
          type="checkbox"
          checked={trim}
          onChange={(e) => setTrim(e.target.checked)}
        />
        裁去页边空白
      </label>
      {error ? (
        <InlineAlert tone="danger">{error}</InlineAlert>
      ) : (
        <canvas
          ref={canvas}
          aria-label={label}
          role="img"
        />
      )}
    </figure>
  );
}
