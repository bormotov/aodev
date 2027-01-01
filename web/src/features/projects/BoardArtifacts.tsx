import { useId, useState } from "react";
import type { OpenSpecSelection } from "../../app/routes";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { Badge } from "../../components/ui";
import { text as ui } from "../../strings";
import { parseArchiveName } from "../openspec/archive";
import type { BoardArtifact } from "./boardPresentation";

type Reference = BoardArtifact["reference"];

/** Typed route selection for one canonical stored reference. */
export function boardArtifactSelection(
  reference: Reference,
): OpenSpecSelection {
  return {
    changeName: reference.change,
    ...(reference.archived ? { archived: true } : {}),
    ...(reference.artifact ? { artifact: reference.artifact } : {}),
    ...(reference.capability ? { capability: reference.capability } : {}),
    ...(reference.section ? { section: reference.section } : {}),
  };
}

export function boardArtifactChangeName(
  reference: Pick<Reference, "change" | "archived">,
): string {
  return reference.archived
    ? parseArchiveName(reference.change).name
    : reference.change;
}

function artifactTargetLabel(artifact: BoardArtifact): string {
  const reference = artifact.reference;
  if (!reference.artifact) return ui.boardArtifactChange;
  const parts = [ui.openspecArtifactLabel(reference.artifact)];
  if (reference.artifact === "specs" && reference.capability)
    parts.push(reference.capability);
  if (reference.artifact === "tasks" && reference.section)
    parts.push(
      artifact.section_heading ?? ui.boardArtifactSection(reference.section),
    );
  return parts.join(" · ");
}

function artifactStatusLabel(
  status: BoardArtifact["status"],
): string | undefined {
  switch (status) {
    case "available":
      return undefined;
    case "unavailable":
      return ui.boardArtifactStatusUnavailable;
    case "ambiguous":
      return ui.boardArtifactStatusAmbiguous;
  }
}

/** Native and accessible hint for one canonical artifact reference. */
export function boardArtifactHint(artifact: BoardArtifact): string {
  const reference = artifact.reference;
  return ui.boardArtifactHint(
    `${boardArtifactChangeName(reference)} · ${artifactTargetLabel(artifact)}`,
    artifactStatusLabel(artifact.status) ?? "",
    reference.archived,
  );
}

/** Hint for an entry, including why an available target has no link here. */
export function boardArtifactActionHint(
  artifact: BoardArtifact,
  openspecHref?: (selection: OpenSpecSelection) => string,
): string {
  const hint = boardArtifactHint(artifact);
  return artifact.status === "available" && !openspecHref
    ? `${hint} · ${ui.boardArtifactHostUnavailable}`
    : hint;
}

export interface BoardArtifactGroup {
  key: string;
  change: string;
  archived: boolean;
  items: BoardArtifact[];
}

/** Group by exact change identity while preserving server order. */
export function boardArtifactGroups(
  artifacts: readonly BoardArtifact[],
): BoardArtifactGroup[] {
  const groups = new Map<string, BoardArtifactGroup>();
  for (const artifact of artifacts) {
    const { archived, change } = artifact.reference;
    const key = `${archived ? "archive" : "current"}:${change}`;
    const group = groups.get(key);
    if (group) group.items.push(artifact);
    else groups.set(key, { key, change, archived, items: [artifact] });
  }
  return [...groups.values()];
}

function ArtifactEntry({
  artifact,
  openspecHref,
}: {
  artifact: BoardArtifact;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  const reference = artifact.reference;
  const label = artifactTargetLabel(artifact);
  const status = artifactStatusLabel(artifact.status);
  const hint = boardArtifactActionHint(artifact, openspecHref);
  const content = (
    <>
      <MaterialSymbol
        name={reference.archived ? "archive" : "description"}
        size={16}
      />
      <span className="board-artifact-label">{label}</span>
      {status && <Badge tone="warning">{status}</Badge>}
      {artifact.reason && (
        <span className="board-link-reason">{artifact.reason}</span>
      )}
    </>
  );
  return (
    <li
      className="board-link-item board-artifact-item"
      data-status={artifact.status}
    >
      {artifact.status === "available" && openspecHref ? (
        <a
          className="board-artifact-link"
          href={openspecHref(boardArtifactSelection(reference))}
          aria-label={hint}
          title={hint}
        >
          {content}
        </a>
      ) : (
        <span className="board-artifact-static" title={hint}>
          {content}
        </span>
      )}
    </li>
  );
}

/** Grouped artifact entries shared by inputs, results and reviews. */
export function BoardArtifactGroups({
  artifacts,
  openspecHref,
}: {
  artifacts: readonly BoardArtifact[];
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  if (!artifacts.length) return null;
  return (
    <div className="board-artifact-groups">
      {boardArtifactGroups(artifacts).map((group) => {
        const name = boardArtifactChangeName(group);
        return (
          <section
            className="board-link-group board-artifact-group"
            key={group.key}
            aria-label={name}
          >
            <h4 className="board-artifact-change" title={group.change}>
              <MaterialSymbol name="description" size={16} />
              <span>{name}</span>
              {group.archived && (
                <Badge tone="info">{ui.boardArtifactArchived}</Badge>
              )}
            </h4>
            <ul className="board-link-list board-artifact-list">
              {group.items.map((artifact) => (
                <ArtifactEntry
                  key={artifact.id}
                  artifact={artifact}
                  openspecHref={openspecHref}
                />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

/** Expandable card inputs. */
export function BoardArtifactsSection({
  artifacts,
  openspecHref,
}: {
  artifacts: readonly BoardArtifact[] | undefined;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  const [open, setOpen] = useState(false);
  const id = useId();
  if (!artifacts?.length) return null;
  return (
    <section
      className="board-links board-artifacts"
      aria-label={ui.boardArtifacts}
    >
      <button
        type="button"
        className="chip board-links-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
      >
        <MaterialSymbol name="description" size={16} />
        <span>{ui.boardArtifactsCount(artifacts.length)}</span>
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <BoardArtifactGroups
            artifacts={artifacts}
            openspecHref={openspecHref}
          />
        )}
      </div>
    </section>
  );
}

/** Outputs published by one immutable result. */
export function BoardResultArtifacts({
  artifacts,
  openspecHref,
}: {
  artifacts: readonly BoardArtifact[] | undefined;
  openspecHref?: (selection: OpenSpecSelection) => string;
}) {
  if (!artifacts?.length) return null;
  return (
    <div className="board-result-artifacts">
      <h4>{ui.boardResultArtifacts}</h4>
      <BoardArtifactGroups artifacts={artifacts} openspecHref={openspecHref} />
    </div>
  );
}
