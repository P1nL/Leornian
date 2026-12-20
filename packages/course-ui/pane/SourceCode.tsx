import hljs from "highlight.js/lib/common";
export default function SourceCode({
  source,
  language,
}: {
  source: string;
  language: string;
}) {
  return hljs.getLanguage(language) ? (
    <code
      className={`hljs language-${language}`}
      dangerouslySetInnerHTML={{
        __html: hljs.highlight(source, { language, ignoreIllegals: true })
          .value,
      }}
    />
  ) : (
    <code>{source}</code>
  );
}
