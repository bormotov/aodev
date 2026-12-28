import { useMemo, useState } from "react";
import { ApiError, createApi } from "../../api/client";
import { SafeMarkdown } from "../../components/MarkdownText";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { projectWorkspaceId, supportsOpenSpec } from "../projects/useProjects";
import { groupArchivedChanges, parseArchiveName } from "./archive";
import {
  useOpenSpecArchive,
  useOpenSpecArtifact,
  useOpenSpecChange,
  useOpenSpecDelta,
  useOpenSpecState,
} from "./queries";

type Artifact = "proposal" | "specs" | "design" | "tasks";

function problemOf(error: unknown) {
  return error instanceof ApiError ? error.problem : undefined;
}

/**
 * OpenSpec reader for project and session navigation.
 *
 * Reads are keyed by the connection and project and invalidated by
 * `openspec.updated` in the session panel. The caller supplies change links
 * and can attach a chat submission handler.
 */
export function OpenSpecTab({
  connection,
  onUnauthorized,
  workspaceId,
  projectId,
  projectName,
  changeName,
  changeHref,
  openspecHref,
  submitText,
}: {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
  workspaceId: string;
  projectId: string;
  projectName?: string;
  changeName?: string;
  changeHref: (name: string) => string;
  openspecHref: string;
  submitText?: (text: string) => void;
}) {
  const api = useMemo(
    () => createApi(connection.baseUrl, connection.token, onUnauthorized),
    [connection, onUnauthorized],
  );
  const enabled =
    supportsOpenSpec(connection) &&
    projectWorkspaceId(connection) === workspaceId;
  const state = useOpenSpecState(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const [archivedName, setArchivedName] = useState<string | null>(null);
  const [artifact, setArtifact] = useState<Artifact>("proposal");
  const [capability, setCapability] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const change = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    changeName,
    false,
    enabled,
  );
  const archive = useOpenSpecArchive(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    enabled,
  );
  const archived = useOpenSpecChange(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    archivedName ?? undefined,
    true,
    enabled && archivedName !== null,
  );
  const detail = archivedName ? archived.data : change.data;
  const isArchived = archivedName !== null;
  const selectedArtifact: "proposal" | "design" | "tasks" | undefined =
    artifact === "specs" ? undefined : artifact;
  const artifactText = useOpenSpecArtifact(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    detail?.name,
    selectedArtifact,
    isArchived,
    enabled && !!detail && selectedArtifact !== undefined,
  );
  const delta = useOpenSpecDelta(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    detail?.name,
    capability ?? undefined,
    isArchived,
    enabled && !!detail && capability !== null,
  );

  const refresh = () => {
    void state.refetch();
    if (changeName) void change.refetch();
    if (archivedName) void archived.refetch();
    if (detail && selectedArtifact) void artifactText.refetch();
    if (detail && artifact === "specs" && capability) void delta.refetch();
    void archive.refetch();
  };

  if (!enabled) {
    return <ProblemNotice message={ui.openspecUnavailable} />;
  }
  if (state.isError) {
    return (
      <ProblemNotice
        problem={problemOf(state.error)}
        message={ui.openspecLoadError}
        onRetry={() => void state.refetch()}
      />
    );
  }
  if (!state.data) {
    return <output>{ui.loadingOpenSpec}</output>;
  }
  const activeChanges = state.data.changes;
  const changeActions = (name: string | undefined) =>
    state.data?.actions.map((action) => {
      const text = name ? `${action.command} ${name}` : action.command;
      return { action, text };
    }) ?? [];

  const copyLink = async (name: string) => {
    try {
      const base = window.location.href.split("#")[0];
      await navigator.clipboard.writeText(`${base}${changeHref(name)}`);
      setAnnouncement(ui.openspecLinkCopied);
    } catch {
      /* Clipboard access is optional; the link stays visible in the address. */
    }
  };

  const actions = submitText ? (
    <div className="openspec-actions">
      <h3>{ui.openspecActions}</h3>
      <ul>
        {changeActions(detail && !isArchived ? detail.name : undefined).map(
          ({ action, text }) => (
            <li key={action.id}>
              <Button
                size="sm"
                disabled={!action.available}
                title={
                  action.available
                    ? text
                    : ui.openspecActionUnavailable(action.reason ?? "")
                }
                onClick={() => submitText(text)}
              >
                {action.label}
              </Button>
              {!action.available && action.reason && (
                <span className="openspec-action-reason">
                  {ui.openspecActionUnavailable(action.reason)}
                </span>
              )}
            </li>
          ),
        )}
      </ul>
    </div>
  ) : null;

  const changeList = (
    <>
      <div className="board-panel-heading">
        <h2>{projectName ? `${projectName} OpenSpec` : "OpenSpec"}</h2>
        <Button size="sm" variant="ghost" onClick={refresh}>
          {ui.openspecRefresh}
        </Button>
      </div>
      {activeChanges.length ? (
        <ul className="openspec-changes">
          {activeChanges.map((item) => (
            <li key={item.name}>
              <a href={changeHref(item.name)}>
                <strong>{item.name}</strong>
              </a>
              <span>
                {ui.openspecTaskProgress(
                  item.completed_tasks,
                  item.total_tasks,
                )}
              </span>
              <span className="openspec-artifact-badges">
                {item.artifacts
                  .filter((entry) => entry.present)
                  .map((entry) => (
                    <span key={entry.id} className="badge">
                      {ui.openspecArtifactLabel(entry.id)}
                    </span>
                  ))}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p>{ui.noOpenSpecChanges}</p>
      )}
      {actions}
    </>
  );

  const archivedDetail = archivedName ? archived.data : undefined;
  const selectedDetail = detail;
  const artifactsList = selectedDetail ? (
    <div className="openspec-artifact-tabs" role="tablist">
      {selectedDetail.artifacts.map((entry) => (
        <button
          title={ui.openspecArtifactLabel(entry.id)}
          key={entry.id}
          type="button"
          role="tab"
          aria-selected={artifact === entry.id}
          className="session-panel-tab"
          disabled={!entry.present && entry.status !== "skipped"}
          onClick={() => {
            setArtifact(entry.id as Artifact);
            if (entry.id === "specs") {
              setCapability(selectedDetail.delta_capabilities[0] ?? null);
            }
          }}
        >
          {ui.openspecArtifactLabel(entry.id)}
          <span className="badge">
            {ui.openspecArtifactStatus(entry.status)}
          </span>
        </button>
      ))}
    </div>
  ) : null;

  const artifactBody = (() => {
    if (!selectedDetail || artifact !== "specs") {
      if (artifactText.isError)
        return (
          <ProblemNotice
            problem={problemOf(artifactText.error)}
            message={ui.openspecChangeLoadError}
            onRetry={() => void artifactText.refetch()}
          />
        );
      if (artifactText.data)
        return <SafeMarkdown value={artifactText.data.text} />;
      return <output>{ui.loadingOpenSpecChange}</output>;
    }
    if (selectedDetail.skip_specs)
      return <p>{ui.openspecArtifactStatus("skipped")}</p>;
    if (!selectedDetail.delta_capabilities.length)
      return <p>{ui.noOpenSpecChanges}</p>;
    return (
      <>
        <div className="openspec-delta-tabs">
          {selectedDetail.delta_capabilities.map((name) => (
            <Button
              key={name}
              size="sm"
              variant={capability === name ? "primary" : "ghost"}
              onClick={() => setCapability(name)}
            >
              {name}
            </Button>
          ))}
        </div>
        {delta.isError ? (
          <ProblemNotice
            problem={problemOf(delta.error)}
            message={ui.openspecChangeLoadError}
            onRetry={() => void delta.refetch()}
          />
        ) : delta.data ? (
          <SafeMarkdown value={delta.data.text} />
        ) : (
          <output>{ui.loadingOpenSpecChange}</output>
        )}
      </>
    );
  })();

  const detailView = (() => {
    if (isArchived) {
      if (archived.isError)
        return (
          <ProblemNotice
            problem={problemOf(archived.error)}
            message={ui.openspecChangeLoadError}
            onRetry={() => void archived.refetch()}
          />
        );
      if (!archivedDetail) return <output>{ui.loadingOpenSpecChange}</output>;
    } else {
      if (change.isError)
        return (
          <ProblemNotice
            problem={problemOf(change.error)}
            message={ui.openspecChangeLoadError}
            onRetry={() => void change.refetch()}
          />
        );
      if (!selectedDetail) return <output>{ui.loadingOpenSpecChange}</output>;
    }
    const item = isArchived ? archivedDetail : selectedDetail;
    if (!item) return null;
    return (
      <article className="openspec-change">
        <p>
          {isArchived ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => setArchivedName(null)}
            >
              {ui.openspecArchive}
            </Button>
          ) : (
            <a href={openspecHref}>{ui.openspecBackToChanges}</a>
          )}
        </p>
        <div className="board-panel-heading">
          <h2>{item.name}</h2>
          <div className="openspec-detail-actions">
            <Button size="sm" variant="ghost" onClick={refresh}>
              {ui.openspecRefresh}
            </Button>
            {!isArchived && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => void copyLink(item.name)}
              >
                {ui.copyOpenSpecLink}
              </Button>
            )}
          </div>
        </div>
        <p>{ui.openspecSchema(item.schema)}</p>
        {item.goal && <p>{ui.openspecGoal(item.goal)}</p>}
        {item.created && <p>{ui.openspecCreated(item.created)}</p>}
        {announcement && <output>{announcement}</output>}
        {artifactsList}
        {artifactBody}
        <h3>{ui.openspecTasks}</h3>
        {item.tasks.length ? (
          <ul className="openspec-tasks">
            {item.tasks.map((task) => (
              <li key={`${task.line}-${task.text}`}>
                <input
                  type="checkbox"
                  checked={task.completed}
                  disabled
                  readOnly
                />{" "}
                {task.text}
              </li>
            ))}
          </ul>
        ) : (
          <p>
            {ui.openspecTaskProgress(item.completed_tasks, item.total_tasks)}
          </p>
        )}
        {actions}
      </article>
    );
  })();

  return (
    <>
      {changeName || archivedName ? detailView : changeList}
      <section className="openspec-archive">
        <h3>{ui.openspecArchive}</h3>
        {archive.isError ? (
          <ProblemNotice
            problem={problemOf(archive.error)}
            message={ui.openspecArchiveLoadError}
            onRetry={() => void archive.refetch()}
          />
        ) : archive.data ? (
          archive.data.changes.length ? (
            <div className="openspec-archive-groups">
              {groupArchivedChanges(archive.data.changes).map((group) => (
                <section
                  key={group.key}
                  className="openspec-archive-group"
                  aria-labelledby={`openspec-archive-${group.key}`}
                >
                  <h4 id={`openspec-archive-${group.key}`}>{group.label}</h4>
                  <ul>
                    {group.items.map((item) => (
                      <li key={item.name} className="openspec-archive-row">
                        <button
                          title={parseArchiveName(item.name).name}
                          type="button"
                          className="openspec-archive-open"
                          onClick={() => setArchivedName(item.name)}
                        >
                          <span className="openspec-archive-name">
                            {parseArchiveName(item.name).name}
                          </span>
                          <span className="session-meta">
                            {ui.openspecTaskProgress(
                              item.completed_tasks,
                              item.total_tasks,
                            )}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          ) : (
            <p>{ui.noOpenSpecArchive}</p>
          )
        ) : (
          <output>{ui.loadingOpenSpecArchive}</output>
        )}
      </section>
    </>
  );
}
