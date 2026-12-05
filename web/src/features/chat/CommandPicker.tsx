import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useId, useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { text as ui } from "../../strings";

type Command = components["schemas"]["SessionCommand"];
type CommandPage = components["schemas"]["SessionCommandPage"];

// biome-ignore lint/suspicious/noControlCharactersInRegex: Python str.isspace() includes ASCII separators.
const commandWhitespace = /[\p{White_Space}\u001c-\u001f]/u;

export function isSlashCommand(text: string) {
  return (
    text.startsWith("/") &&
    text.length > 1 &&
    text[1] !== "/" &&
    !commandWhitespace.test(text[1])
  );
}

export function CommandIcon({ kind }: { kind: Command["kind"] }) {
  const label = kind === "system" ? ui.systemCommand : ui.templateCommand;
  return (
    <svg
      className="command-icon"
      role="img"
      aria-label={label}
      viewBox="0 0 24 24"
      width="16"
      height="16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <title>{label}</title>
      <path d="M5 3h9l5 5v13H5z M14 3v5h5 M8 15l4-6" />
      {kind === "template" && <path d="M13 12h3 M12 15h4 M8 18h8" />}
    </svg>
  );
}

export function useCommandPicker({
  api,
  sessionId,
  input,
  enabled,
  select,
}: {
  api: ReturnType<typeof createApi>;
  sessionId: string;
  input: string;
  enabled: boolean;
  select: (text: string) => void;
}) {
  const listId = useId();
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [activeName, setActiveName] = useState("");
  const open =
    enabled &&
    focused &&
    !dismissed &&
    (input === "/" ||
      (isSlashCommand(input) && !commandWhitespace.test(input)));
  const catalog = useQuery({
    queryKey: ["session-command-catalog", listId, sessionId],
    enabled: open,
    staleTime: 0,
    retry: false,
    queryFn: async ({ signal }) => {
      const commands: Command[] = [];
      let cursor: string | null = null;
      do {
        const { data }: { data?: CommandPage } = await api.GET(
          "/sessions/{session_id}/commands",
          {
            params: {
              path: { session_id: sessionId },
              query: cursor ? { cursor } : {},
            },
            signal,
          },
        );
        if (!data) throw new Error(ui.loadCommandsError);
        commands.push(...data.items);
        cursor = data.next_cursor;
      } while (cursor);
      return commands;
    },
  });
  const prefix = input.slice(1).toLowerCase();
  const options =
    open && !catalog.isError
      ? (catalog.data ?? []).filter((c) =>
          c.name.toLowerCase().startsWith(prefix),
        )
      : [];
  const activeIndex = Math.max(
    0,
    options.findIndex((c) => c.name === activeName),
  );
  const active = options[activeIndex];
  const activeId = active ? `${listId}-${activeIndex}` : undefined;

  useEffect(() => {
    if (activeId)
      document.getElementById(activeId)?.scrollIntoView?.({ block: "nearest" });
  }, [activeId]);

  function choose(command: Command) {
    setDismissed(true);
    select(`/${command.name} `);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (!open || event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      setDismissed(true);
      return;
    }
    if (
      !active ||
      event.shiftKey ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey
    )
      return;
    if (event.key === "Enter" || event.key === "Tab") {
      event.preventDefault();
      choose(active);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const direction = event.key === "ArrowDown" ? 1 : -1;
      const next = (activeIndex + direction + options.length) % options.length;
      setActiveName(options[next].name);
    }
  }

  const menu = open && (
    <div className="command-picker">
      {options.length ? (
        <div role="listbox" id={listId} aria-label={ui.sessionCommands}>
          {options.map((command, index) => (
            /* Keyboard selection is handled by the controlling textarea. */
            // biome-ignore lint/a11y/useKeyWithClickEvents: The textarea keeps focus and controls this listbox.
            <div
              key={command.name}
              id={`${listId}-${index}`}
              role="option"
              tabIndex={-1}
              aria-selected={index === activeIndex}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => choose(command)}
              className="command-option"
            >
              <CommandIcon kind={command.kind} />
              <span className="command-option-name">
                <strong>/{command.name}</strong>
                {command.argument_hint && <span>{command.argument_hint}</span>}
              </span>
              <span className="command-option-source">
                {ui.commandSources[command.source]}
              </span>
              {command.description && (
                <span className="command-option-description">
                  {command.description}
                </span>
              )}
            </div>
          ))}
        </div>
      ) : (
        <output className="command-picker-status">
          {catalog.isError
            ? ui.loadCommandsError
            : catalog.isPending
              ? ui.loadingCommands
              : ui.noMatchingCommands}
        </output>
      )}
    </div>
  );

  return {
    menu,
    inputProps: {
      "aria-autocomplete": enabled ? ("list" as const) : undefined,
      "aria-controls": activeId ? listId : undefined,
      "aria-activedescendant": activeId,
      onFocus: () => setFocused(true),
      onBlur: () => {
        setFocused(false);
        setDismissed(false);
        setActiveName("");
      },
    },
    onEdit: () => {
      setDismissed(false);
      setActiveName("");
    },
    onKeyDown,
  };
}
