import ReactMarkdown from "react-markdown";
import remarkMath from "remark-math";
import remarkGfm from "remark-gfm";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { rehypeDirAuto } from "../../../.local/upstream/DeepTutor-product/web/lib/rehype-dir-auto";
export default function MathMarkdown({ content }: { content: string }) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm, remarkMath]}
      rehypePlugins={[rehypeKatex, rehypeDirAuto]}
    >
      {content}
    </ReactMarkdown>
  );
}
