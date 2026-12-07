import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { text as ui } from "../strings";

/** Safe Markdown shared by assistant output and Skill instructions. */
export function MarkdownText({ value }: { value: string }) {
  return (
    <ReactMarkdown
      skipHtml
      remarkPlugins={[remarkGfm]}
      components={{
        img: () => null,
        a: ({ href, children }) => (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
        ),
        input: ({ checked }) => (
          <input type="checkbox" checked={Boolean(checked)} disabled readOnly />
        ),
        table: ({ children }) => (
          <div className="markdown-table">
            <table>{children}</table>
          </div>
        ),
        pre: ({ children }) => (
          <div className="code-block">
            <button
              type="button"
              onClick={(event) => {
                void navigator.clipboard.writeText(
                  event.currentTarget.nextElementSibling?.textContent || "",
                );
              }}
            >
              {ui.copyCode}
            </button>
            <pre>{children}</pre>
          </div>
        ),
      }}
    >
      {value}
    </ReactMarkdown>
  );
}
