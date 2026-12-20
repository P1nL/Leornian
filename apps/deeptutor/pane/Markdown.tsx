import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { lazy, Suspense } from "react";
import { normalizeMathMarkup } from "../../../.local/upstream/DeepTutor-product/web/lib/latex-normalize";
import { rehypeDirAuto } from "../../../.local/upstream/DeepTutor-product/web/lib/rehype-dir-auto";
const MathMarkdown=lazy(()=>import("./MathMarkdown"));
export default function Markdown({ content }: { content: string }) {
  const normalized=normalizeMathMarkup(content);
  const plain=<ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeDirAuto]}>{content}</ReactMarkdown>;
  return (
    <div className="dt-markdown">
      {normalized.includes("$")?<Suspense fallback={plain}><MathMarkdown content={normalized}/></Suspense>:plain}
    </div>
  );
}
