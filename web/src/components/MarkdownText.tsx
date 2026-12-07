import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { text as ui } from "../strings";

/** GFM support shared by every safe Markdown surface. */
export const markdownRemarkPlugins = [remarkGfm];

/** Safe element overrides shared by assistant output and tool results. */
export const safeMarkdownComponents: Components = {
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
};

/**
 * Markdown rendered under the safe policy: no raw HTML, no remote images and
 * hardened links. Callers may override individual elements while keeping the
 * shared defaults.
 */
export function SafeMarkdown({
  value,
  components,
}: {
  value: string;
  components?: Components;
}) {
  return (
    <ReactMarkdown
      skipHtml
      remarkPlugins={markdownRemarkPlugins}
      components={{ ...safeMarkdownComponents, ...components }}
    >
      {value}
    </ReactMarkdown>
  );
}

/** Safe Markdown shared by assistant output and Skill instructions. */
export function MarkdownText({ value }: { value: string }) {
  return <SafeMarkdown value={value} />;
}
