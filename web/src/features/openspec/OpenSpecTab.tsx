import { type ReactNode, useEffect, useRef } from "react";
import { ApiError } from "../../api/client";
import type { components } from "../../api/schema";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import { parseArchiveName } from "./archive";
import { orderChanges } from "./changeOrder";
import {
  OpenSpecArtifactView,
  OpenSpecBlockingReferenceNotice,
  OpenSpecChangeMeta,
  OpenSpecCompatibility,
  OpenSpecLinkedTasks,
  OpenSpecStateBoundary,
} from "./OpenSpecContent";
import { OPENSPEC_SYMBOLS, openspecActionSymbol } from "./symbols";
import type { OpenSpecViewProps } from "./useOpenSpecView";
import { type OpenSpecView, useOpenSpecView } from "./useOpenSpecView";

type State = NonNullable<OpenSpecView["state"]["data"]>;
type Summary = State["changes"][number];

function problemOf(error: unknown) {
  return error instanceof ApiError ? error.problem : undefined;
}

function navigateTo(href: string) {
  if (href.startsWith("#")) window.location.hash = href;
  else window.location.assign(href);
}

function OpenSpecActions({
  actions,
  changeName,
  submitText,
}: {
  actions: components["schemas"]["OpenSpecAction"][];
  changeName?: string;
  submitText: (text: string) => void;
}) {
  return (
    <div className="openspec-actions">
      <h3>{ui.openspecActions}</h3>
      <ul>
        {actions.map((action) => {
          const command = changeName
            ? `${action.command} ${changeName}`
            : action.command;
          const reason = action.reason ?? "";
          const reasonId = `openspec-action-reason-${action.id}`;
          return (
            <li key={action.id}>
              <IconButton
                label={action.label}
                title={
                  action.available
                    ? ui.openspecActionTitle(action.label, command)
                    : ui.openspecActionUnavailable(reason)
                }
                disabled={!action.available}
                aria-describedby={
                  !action.available && reason ? reasonId : undefined
                }
                onClick={() => {
                  if (action.available) submitText(command);
                }}
              >
                <MaterialSymbol name={openspecActionSymbol(action.id)} />
              </IconButton>
              {!action.available && reason && (
                <span id={reasonId} className="openspec-action-reason">
                  {ui.openspecActionUnavailable(reason)}
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function OpenSpecChangesList({
  view,
  changes,
  title,
  changeHref,
  compatibility,
}: {
  view: OpenSpecView;
  changes: Summary[];
  title: string;
  changeHref: (name: string) => string;
  compatibility: State["compatibility"];
}) {
  return (
    <>
      <div className="board-panel-heading">
        <h2>{title}</h2>
      </div>
      <OpenSpecCompatibility compatibility={compatibility} />
      {changes.length ? (
        <ul className="openspec-changes">
          {orderChanges(changes).map((item) => (
            <li key={item.name}>
              <button
                type="button"
                className="openspec-change-button"
                aria-label={item.name}
                onClick={() => {
                  if (view.references)
                    navigateTo(view.selectionHref({ changeName: item.name }));
                  else {
                    navigateTo(changeHref(item.name));
                    view.setArchivedName(null);
                  }
                }}
              >
                <strong>{item.name}</strong>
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
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p>{ui.noOpenSpecChanges}</p>
      )}
    </>
  );
}

function OpenSpecArchiveList({ view }: { view: OpenSpecView }) {
  const { archive } = view;
  return (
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
          <ul className="openspec-archive-list">
            {orderChanges(archive.data.changes).map((item) => {
              const displayName = parseArchiveName(item.name).name;
              return (
                <li key={item.name} className="openspec-archive-row">
                  <button
                    title={ui.openspecChangeHint(item.name, item.created)}
                    aria-label={displayName}
                    type="button"
                    className="openspec-archive-open"
                    onClick={() => {
                      if (view.references)
                        navigateTo(
                          view.selectionHref({
                            changeName: item.name,
                            archived: true,
                          }),
                        );
                      else view.setArchivedName(item.name);
                    }}
                  >
                    <span className="openspec-archive-name">{displayName}</span>
                    <span
                      className="session-meta"
                      title={ui.openspecTaskProgress(
                        item.completed_tasks,
                        item.total_tasks,
                      )}
                    >
                      {ui.openspecTaskCount(
                        item.completed_tasks,
                        item.total_tasks,
                      )}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        ) : (
          <p>{ui.noOpenSpecArchive}</p>
        )
      ) : (
        <output>{ui.loadingOpenSpecArchive}</output>
      )}
    </section>
  );
}

function OpenSpecDetail({
  view,
  compatibility,
  openspecHref,
  commands,
}: {
  view: OpenSpecView;
  compatibility: State["compatibility"];
  openspecHref: string;
  commands: ReactNode;
}) {
  const {
    selectedChange,
    isArchived,
    setArchivedName,
    refresh,
    copyLink,
    announcement,
  } = view;
  const item = selectedChange.data;

  const header = (
    <div className="openspec-change-header">
      <IconButton
        label={ui.openspecBackToChanges}
        onClick={() => {
          if (view.references) navigateTo(view.selectionHref(null));
          else if (isArchived) setArchivedName(null);
          else navigateTo(openspecHref);
        }}
      >
        <MaterialSymbol name={OPENSPEC_SYMBOLS.back} />
      </IconButton>
      {item && <h2>{item.name}</h2>}
      <div className="openspec-detail-actions">
        <IconButton label={ui.openspecRefresh} onClick={refresh}>
          <MaterialSymbol name={OPENSPEC_SYMBOLS.refresh} />
        </IconButton>
        {item && (view.references || !isArchived) && (
          <IconButton
            label={ui.copyOpenSpecLink}
            onClick={() => void copyLink(item.name)}
          >
            <MaterialSymbol name={OPENSPEC_SYMBOLS.copyLink} />
          </IconButton>
        )}
      </div>
    </div>
  );

  return (
    <article className="openspec-change" data-detail-focus tabIndex={-1}>
      {header}
      {announcement && <output>{announcement}</output>}
      {view.referenceError ? (
        <OpenSpecBlockingReferenceNotice view={view} />
      ) : selectedChange.isError ? (
        <>
          <ProblemNotice
            problem={problemOf(selectedChange.error)}
            message={ui.openspecChangeLoadError}
            onRetry={() => void selectedChange.refetch()}
          />
          <p>
            <a href={view.selectionHref(null)}>{ui.openspecBackToChanges}</a>
          </p>
        </>
      ) : !item ? (
        <output>{ui.loadingOpenSpecChange}</output>
      ) : (
        <>
          <OpenSpecChangeMeta item={item} compatibility={compatibility} />
          <OpenSpecArtifactView view={view} item={item} />
          <OpenSpecLinkedTasks view={view} />
          {commands}
        </>
      )}
    </article>
  );
}

export function OpenSpecTab({
  projectName,
  submitText,
  ...props
}: OpenSpecViewProps & {
  projectName?: string;
  submitText: (text: string) => void;
}) {
  const view = useOpenSpecView(props);
  const containerRef = useRef<HTMLDivElement>(null);
  const selectionKey = view.hasSelection
    ? `${view.isArchived ? "archive" : "active"}:${
        view.isArchived ? view.archivedName : view.changeName
      }`
    : "";
  const previousSelection = useRef(selectionKey);
  // Keep the initial landing focus (composer or page title); move focus only
  // when the user changes selection inside the panel.

  useEffect(() => {
    if (previousSelection.current === selectionKey) return;
    const wasSelected = previousSelection.current !== "";
    previousSelection.current = selectionKey;
    if (selectionKey) {
      containerRef.current
        ?.querySelector<HTMLElement>("[data-detail-focus]")
        ?.focus();
    } else if (wasSelected) {
      containerRef.current
        ?.querySelector<HTMLElement>("[data-list-focus]")
        ?.focus();
    }
  }, [selectionKey]);

  return (
    <div className="openspec-panel" ref={containerRef}>
      <OpenSpecStateBoundary view={view}>
        {({ actions, changes, compatibility }) => {
          const commands = !view.isArchived && (
            <OpenSpecActions
              actions={actions}
              changeName={view.selectedChange.data?.name}
              submitText={submitText}
            />
          );
          return view.hasSelection ? (
            <OpenSpecDetail
              view={view}
              compatibility={compatibility}
              openspecHref={props.openspecHref}
              commands={commands}
            />
          ) : (
            <div className="openspec-list" data-list-focus tabIndex={-1}>
              <OpenSpecChangesList
                view={view}
                changes={changes}
                title={projectName ? `${projectName} OpenSpec` : "OpenSpec"}
                changeHref={props.changeHref}
                compatibility={compatibility}
              />
              {commands}
              <OpenSpecArchiveList view={view} />
            </div>
          );
        }}
      </OpenSpecStateBoundary>
    </div>
  );
}
