import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";
import { CommandIcon } from "./CommandPicker";
import type { CommandInvocation } from "./useSessionCommands";

export type SystemInvocation = Extract<CommandInvocation, { kind: "system" }>;
export type TemplateProvenance = components["schemas"]["CommandProvenance"];

export function compareAdmissionTime(a: string, b: string) {
  // Date.parse truncates the microseconds used by the server. Break ties at
  // that precision before falling back to the order of the source lists.
  const submillisecond = (value: string) =>
    Number(`0.${/\.\d{3}(\d+)/.exec(value)?.[1] ?? "0"}`);
  return Date.parse(a) - Date.parse(b) || submillisecond(a) - submillisecond(b);
}

export function SystemCommandRow({ command }: { command: SystemInvocation }) {
  const result = command.status === "running" ? undefined : command.result;
  const data = result?.data;
  return (
    <article
      className="transcript-message transcript-command"
      data-command-kind="system"
    >
      <div className="transcript-command-heading">
        <CommandIcon kind="system" />
        <strong>/{command.name}</strong>
        <span className="transcript-command-source">
          {ui.commandSources[command.source]}
        </span>
        <output
          className="transcript-command-status"
          data-status={command.status}
        >
          {ui.commandStatuses[command.status]}
        </output>
      </div>
      {result && (
        <div className="transcript-command-result">
          <p>{result.detail}</p>
          {data && "compaction" in data && data.compaction && (
            <p>
              {ui.compactionCounts(
                data.compaction.removed_messages,
                data.compaction.retained_messages,
              )}{" "}
              · {ui.compactionMemory[data.memory.write]}
            </p>
          )}
          {data && "hits" in data && data.hits.length > 0 && (
            <ul>
              {data.hits.map((hit) => (
                <li key={`${hit.source}-${hit.id}`}>
                  <span className="transcript-command-source">
                    {ui.commandSearchMemory} ·{" "}
                    {ui.commandSearchScopes[hit.scope.kind]}
                    {hit.truncated && ` · ${ui.commandExcerptTruncated}`}
                  </span>
                  <p>{hit.text}</p>
                </li>
              ))}
            </ul>
          )}
          {data && "commands" in data && data.commands.length > 0 && (
            <ul>
              {data.commands.map((item) => (
                <li key={item.name}>
                  <strong>/{item.name}</strong>{" "}
                  {item.argument_hint && <span>{item.argument_hint} </span>}
                  <span className="transcript-command-source">
                    {ui.commandSources[item.source]}
                  </span>
                  {item.description && <p>{item.description}</p>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </article>
  );
}

function annotatePrompt(
  text: string,
  display: NonNullable<TemplateProvenance["display"]>,
): ReactNode {
  if (
    !Array.isArray(display.argument_ranges) ||
    !Array.isArray(display.default_positions)
  )
    return text;
  if (display.argument_ranges.length && display.default_positions.length)
    return text;
  const points = Array.from(text);
  const annotations = display.default_positions.length
    ? display.default_positions.map((position) => ({
        start: position,
        end: position,
      }))
    : display.argument_ranges;
  const marked: ReactNode[] = [];
  let cursor = 0;
  let repeatedDefaults = 0;
  for (const annotation of annotations) {
    if (!annotation) return text;
    const { start, end } = annotation;
    if (
      !Number.isInteger(start) ||
      !Number.isInteger(end) ||
      start < cursor ||
      end < start ||
      end > points.length
    )
      return text;
    if (start > cursor) {
      marked.push(points.slice(cursor, start).join(""));
      repeatedDefaults = 0;
    }
    if (start === end) {
      if (!display.default_positions.length) return text;
      marked.push(
        <span
          className="transcript-command-default"
          key={`default-${start}-${repeatedDefaults++}`}
        >
          {ui.commandDefaultArgument}
        </span>,
      );
    } else {
      marked.push(
        <strong key={`argument-${start}`}>
          {points.slice(start, end).join("")}
        </strong>,
      );
      repeatedDefaults = 0;
    }
    cursor = end;
  }
  marked.push(points.slice(cursor).join(""));
  return marked;
}

export function TemplateCommandContent({
  command,
  text,
}: {
  command: TemplateProvenance;
  text: string;
}) {
  const commandLine = command.display?.command_line || `/${command.name}`;
  return (
    <details className="transcript-template-command">
      <summary className="transcript-disclosure transcript-command-heading">
        <CommandIcon kind="template" />
        <strong className="transcript-command-line">{commandLine}</strong>
        <span className="transcript-command-source" title={`/${command.name}`}>
          {ui.commandSources[command.source]}
        </span>
        <ChevronRight
          className="transcript-chevron"
          size={14}
          aria-hidden="true"
        />
      </summary>
      <div className="transcript-command-prompt">
        {command.display ? annotatePrompt(text, command.display) : text}
      </div>
    </details>
  );
}
