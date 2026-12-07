import type { Components } from "react-markdown";
import { SafeMarkdown } from "./MarkdownText";

type MarkdownSection = {
  id: number;
  level: number;
  heading: string;
  body: string[];
  children: MarkdownSection[];
};

const HEADING = /^(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
const FENCE = /^[ \t]{0,3}(`{3,}|~{3,})/;

/**
 * Split Markdown into heading sections without treating headings inside fenced
 * code blocks as structure. Content before the first heading stays a preamble.
 */
function buildSections(markdown: string): {
  preamble: string;
  sections: MarkdownSection[];
} {
  const root: MarkdownSection = {
    id: 0,
    level: 0,
    heading: "",
    body: [],
    children: [],
  };
  const stack = [root];
  let fence: string | null = null;
  let nextId = 1;

  for (const line of markdown.split("\n")) {
    const fenceMatch = line.match(FENCE);
    if (fenceMatch) {
      if (!fence) fence = fenceMatch[1][0];
      else if (line.trimStart().startsWith(fence.repeat(3))) fence = null;
      stack.at(-1)?.body.push(line);
      continue;
    }
    if (!fence) {
      const heading = line.match(HEADING);
      if (heading) {
        const section: MarkdownSection = {
          id: nextId++,
          level: heading[1].length,
          heading: heading[2].trim(),
          body: [],
          children: [],
        };
        while ((stack.at(-1)?.level ?? 0) >= section.level) stack.pop();
        stack.at(-1)?.children.push(section);
        stack.push(section);
        continue;
      }
    }
    stack.at(-1)?.body.push(line);
  }

  return {
    preamble: root.body.join("\n"),
    sections: root.children,
  };
}

function headingComponents(level: number): Components {
  return {
    p: ({ children }) => (
      // Biome suggests h1-h6, but <summary> only accepts phrasing content.
      // biome-ignore lint/a11y/useSemanticElements: heading inside a summary must stay phrasing content.
      <span
        className="markdown-section-heading"
        role="heading"
        aria-level={level}
      >
        {children}
      </span>
    ),
  };
}

function SectionView({ section }: { section: MarkdownSection }) {
  const body = section.body.join("\n");
  return (
    <details className="markdown-section" open>
      <summary>
        <SafeMarkdown
          value={section.heading}
          components={headingComponents(section.level)}
        />
      </summary>
      {body.trim() && <SafeMarkdown value={body} />}
      {section.children.map((child) => (
        <SectionView key={child.id} section={child} />
      ))}
    </details>
  );
}

/** Render Markdown with heading sections that collapse with their subtree. */
export function MarkdownSections({ value }: { value: string }) {
  const { preamble, sections } = buildSections(value);
  return (
    <div className="markdown-sections">
      {preamble.trim() && <SafeMarkdown value={preamble} />}
      {sections.map((section) => (
        <SectionView key={section.id} section={section} />
      ))}
    </div>
  );
}
