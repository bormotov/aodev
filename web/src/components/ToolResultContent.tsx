import { JSON_SCHEMA, load } from "js-yaml";
import { MarkdownSections } from "./MarkdownSections";
import { StructuredTree } from "./StructuredTree";

/** Structured content larger than this is rendered as literal text. */
const MAX_STRUCTURED_BYTES = 256 * 1024;

export type ToolResultFormat = "json" | "yaml" | "markdown" | "text";

export type DetectedToolResult =
  | { format: "json" | "yaml"; value: unknown }
  | { format: "markdown" | "text" };

function byteLength(text: string): number {
  return new TextEncoder().encode(text).length;
}

function isStructured(value: unknown): boolean {
  return typeof value === "object" && value !== null;
}

function looksLikeYamlMapping(text: string): boolean {
  return /^---\s*$/m.test(text) || /^[ \t]*[^\s#][^:\n]*:(?:\s|$)/m.test(text);
}

function looksLikeMarkdown(text: string): boolean {
  return [
    /^#{1,6}[ \t]+\S/m,
    /^(?:```|~~~)/m,
    /^\s*([-*+]|\d+\.)[ \t]+\S/m,
    /^\s*>[ \t]+\S/m,
    /^[^\n]*\|[^\n]*\n\s*\|?[ \t]*:?-{3,}/m,
    /\[[^\]\n]+\]\([^)\n]+\)/,
    /\*\*[^*\n]+\*\*/,
    /`[^`\n]+`/,
  ].some((marker) => marker.test(text));
}

function parseYaml(text: string): unknown {
  try {
    return load(text, { schema: JSON_SCHEMA });
  } catch {
    return undefined;
  }
}

/**
 * Classify a tool result by content. JSON and YAML are only detected within a
 * bounded size, and YAML must parse to an object or array so ordinary prose is
 * never turned into a scalar tree.
 */
export function detectToolResultContent(text: string): DetectedToolResult {
  const trimmed = text.trim();
  if (!trimmed) return { format: "text" };
  const bounded = byteLength(trimmed) <= MAX_STRUCTURED_BYTES;
  if (bounded) {
    if (/^[[{]/.test(trimmed)) {
      try {
        return { format: "json", value: JSON.parse(trimmed) };
      } catch {
        // Fall through to the other detections.
      }
    }
    if (looksLikeYamlMapping(trimmed)) {
      const value = parseYaml(trimmed);
      if (isStructured(value)) return { format: "yaml", value };
    }
  }
  if (looksLikeMarkdown(trimmed)) return { format: "markdown" };
  if (bounded) {
    const value = parseYaml(trimmed);
    if (isStructured(value)) return { format: "yaml", value };
  }
  return { format: "text" };
}

/** Render a tool result as a tree, Markdown or literal text. */
export function ToolResultContent({ text }: { text: string }) {
  const detected = detectToolResultContent(text);
  if (detected.format === "json" || detected.format === "yaml") {
    return (
      <div className="tool-result-structured" data-format={detected.format}>
        <StructuredTree value={detected.value} />
      </div>
    );
  }
  if (detected.format === "markdown") {
    return (
      <div className="tool-result-markdown" data-format="markdown">
        <MarkdownSections value={text} />
      </div>
    );
  }
  return (
    <pre className="tool-result-text" data-format="text">
      {text}
    </pre>
  );
}
