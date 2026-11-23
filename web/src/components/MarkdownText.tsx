import ReactMarkdown from "react-markdown";
import { text as ui } from "../strings";

/** Safe Markdown shared by assistant output and immutable Skill captures. */
export function MarkdownText({ value }: { value: string }) {
  return (
    <ReactMarkdown
      skipHtml
      components={{
        img: () => null,
        a: ({ href, children }) => (
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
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
