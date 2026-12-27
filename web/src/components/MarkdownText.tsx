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
        title={ui.copyCode}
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
function remarkMentions(names: string[]) {
  const known = new Set(
    [...names, "all", "user"].map((name) => name.toLowerCase()),
  );
  return () => (tree: { children?: AstNode[] }) => {
    const visit = (parent: { children?: AstNode[] }) => {
      if (!parent.children) return;
      parent.children = parent.children.flatMap((node) => {
        if (node.type === "text" && typeof node.value === "string") {
          const output: AstNode[] = [];
          const pattern =
            /(^|[^\p{L}\p{Nd}\p{M}_@-])@([\p{L}\p{Nd}][\p{L}\p{Nd}\p{M}_-]{0,63})/gu;
          let last = 0;
          for (const match of node.value.matchAll(pattern)) {
            const start = match.index ?? 0;
            if (!known.has(match[2].toLowerCase())) continue;
            const tokenStart = start + match[1].length;
            if (tokenStart > last)
              output.push({
                type: "text",
                value: node.value.slice(last, tokenStart),
              });
            output.push({
              type: "mention",
              value: `@${match[2]}`,
              data: {
                hName: "span",
                hProperties: { className: ["chat-mention"] },
              },
            });
            last = tokenStart + match[2].length + 1;
          }
          if (!output.length) return [node];
          if (last < node.value.length)
            output.push({ type: "text", value: node.value.slice(last) });
          return output;
        }
        visit(node);
        return [node];
      });
    };
    visit(tree);
  };
}

type AstNode = {
  type: string;
  value?: string;
  children?: AstNode[];
  data?: { hName?: string; hProperties?: Record<string, unknown> };
};

export function MarkdownText({
  value,
  mentionNames = [],
}: {
  value: string;
  mentionNames?: string[];
}) {
  return mentionNames.length ? (
    <ReactMarkdown
      skipHtml
      remarkPlugins={[...markdownRemarkPlugins, remarkMentions(mentionNames)]}
      components={safeMarkdownComponents}
    >
      {value}
    </ReactMarkdown>
  ) : (
    <SafeMarkdown value={value} />
  );
}
