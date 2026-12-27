import { useState } from "react";
import type { components } from "../../api/schema";
import { routeHref } from "../../app/routes";
import { Menu } from "../../components/overlays";
import { Badge, Button, StatusDot } from "../../components/ui";
import { orderCatalog } from "../../lib/catalogOrdering";
import { text as ui } from "../../strings";

type Option = components["schemas"]["SystemConfigOption"];

export type BackendListEntry = {
  id: string;
  name: string;
  enabled: boolean | null;
  pending: boolean;
};

function lastSegment(option: Option): string {
  return String(option.key.at(-1) ?? "");
}

/**
 * Build the list entries from the configuration snapshot.
 *
 * Every backend the snapshot or the runtime knows about appears once, sorted
 * by id. The display name falls back to the id, and an entry is marked as
 * pending while any of its options carries a staged value. `removalIds` adds
 * entries whose staged removal has no option row left to carry the marker.
 */
export function buildBackendEntries(
  options: readonly Option[],
  extraIds: readonly string[],
  removalIds: ReadonlySet<string> = new Set(),
): BackendListEntry[] {
  const ids = new Set<string>(extraIds);
  for (const option of options) {
    if (option.backend_id) ids.add(option.backend_id);
  }
  for (const id of removalIds) ids.add(id);
  return [...ids].sort().map((id) => {
    const own = options.filter((option) => option.backend_id === id);
    const nameOption = own.find((option) => lastSegment(option) === "name");
    const enabledOption = own.find(
      (option) => lastSegment(option) === "enabled",
    );
    const name =
      typeof nameOption?.value === "string" && nameOption.value.trim() !== ""
        ? nameOption.value
        : id;
    const enabled =
      typeof enabledOption?.value === "boolean" ? enabledOption.value : null;
    const pending =
      own.some((option) => Object.hasOwn(option, "pending_value")) ||
      removalIds.has(id);
    return { id, name, enabled, pending };
  });
}

export function BackendList({
  entries,
  selectedId,
  onSelect,
  onAdd,
  addDisabled,
  onRemove,
  removeDisabled,
}: {
  entries: readonly BackendListEntry[];
  selectedId: string | undefined;
  onSelect: (backendId: string) => void;
  onAdd?: () => void;
  addDisabled?: boolean;
  onRemove?: (entry: BackendListEntry) => void;
  removeDisabled?: boolean;
}) {
  const [filter, setFilter] = useState("");
  const query = filter.trim().toLowerCase();
  const visible = query
    ? entries.filter(
        (entry) =>
          entry.id.toLowerCase().includes(query) ||
          entry.name.toLowerCase().includes(query),
      )
    : entries;
  return (
    <div className="backend-list-pane">
      {onAdd && (
        <div className="backend-list-add">
          <Button variant="primary" onClick={onAdd} disabled={addDisabled}>
            {ui.backendAdd}
          </Button>
        </div>
      )}
      <label className="backend-list-filter">
        <span>{ui.filterBackends}</span>
        <input
          type="search"
          size={1}
          value={filter}
          onChange={(event) => setFilter(event.currentTarget.value)}
        />
      </label>
      {entries.length === 0 ? (
        <p className="muted">{ui.configSectionEmpty}</p>
      ) : visible.length === 0 ? (
        <p className="muted">{ui.backendsFilterEmpty}</p>
      ) : (
        <ul className="backend-list" aria-label={ui.backendsListHeading}>
          {orderCatalog(visible).map((entry) => (
            <li key={entry.id} className="backend-list-item">
              <a
                className="backend-list-link"
                href={routeHref({ name: "backend", backendId: entry.id })}
                aria-current={entry.id === selectedId ? "true" : undefined}
                onClick={(event) => {
                  if (
                    event.button !== 0 ||
                    event.metaKey ||
                    event.ctrlKey ||
                    event.shiftKey ||
                    event.altKey
                  )
                    return;
                  event.preventDefault();
                  onSelect(entry.id);
                }}
              >
                <span className="backend-list-main">
                  {entry.enabled !== null && (
                    <StatusDot
                      status={entry.enabled ? "ok" : "error"}
                      label={
                        entry.enabled ? ui.backendEnabled : ui.backendDisabled
                      }
                    />
                  )}
                  <span className="backend-list-name">{entry.name}</span>
                  {entry.name !== entry.id && (
                    <span className="backend-list-id muted">{entry.id}</span>
                  )}
                </span>
                {entry.pending && (
                  <Badge tone="warning">{ui.backendListPending}</Badge>
                )}
              </a>
              {onRemove && (
                <Menu.Root>
                  <Menu.Trigger asChild>
                    <button
                      title={ui.backendActions(entry.name)}
                      type="button"
                      className="icon-btn backend-list-menu"
                      aria-label={ui.backendActions(entry.name)}
                    >
                      <span aria-hidden="true">···</span>
                    </button>
                  </Menu.Trigger>
                  <Menu.Content align="end">
                    <Menu.Item
                      disabled={removeDisabled}
                      onSelect={() => onRemove(entry)}
                    >
                      {ui.backendRemove}
                    </Menu.Item>
                  </Menu.Content>
                </Menu.Root>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
