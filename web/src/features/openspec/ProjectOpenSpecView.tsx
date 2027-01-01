import { ChevronDown, ChevronRight } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { EmptyState, IconButton } from "../../components/ui";
import { text as ui } from "../../strings";
import { parseArchiveName } from "./archive";
import { orderChanges } from "./changeOrder";
import {
  OpenSpecArtifactView,
  OpenSpecBlockingReferenceNotice,
  OpenSpecChangeMeta,
  OpenSpecLinkedTasks,
} from "./OpenSpecContent";
import { OpenSpecLayout } from "./OpenSpecLayout";
import { OPENSPEC_SYMBOLS } from "./symbols";
import type { OpenSpecViewProps } from "./useOpenSpecView";
import { type OpenSpecView, useOpenSpecView } from "./useOpenSpecView";

type State = NonNullable<OpenSpecView["state"]["data"]>;
type Summary = State["changes"][number];

function problemOf(error: unknown) {
  return error instanceof ApiError ? error.problem : undefined;
}

function matchesFilter(item: Summary, query: string) {
  return !query || item.name.toLocaleLowerCase().includes(query);
}

function NavigatorRowContent({
  item,
  displayName,
}: {
  item: Summary;
  displayName: string;
}) {
  return (
    <>
      <span className="openspec-nav-name">{displayName}</span>
      <span
        className="openspec-nav-count"
        title={ui.openspecTaskProgress(item.completed_tasks, item.total_tasks)}
      >
        {ui.openspecTaskCount(item.completed_tasks, item.total_tasks)}
      </span>
    </>
  );
}

function NavigatorGroup({
  id,
  label,
  collapsed,
  onToggle,
  children,
}: {
  id: string;
  label: string;
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className="openspec-nav-group" aria-labelledby={`${id}-label`}>
      <div className="openspec-nav-group-heading">
        <button
          type="button"
          className="openspec-nav-disclosure"
          aria-expanded={!collapsed}
          aria-controls={`${id}-content`}
          aria-label={
            collapsed
              ? ui.expandOpenSpecGroup(label)
              : ui.collapseOpenSpecGroup(label)
          }
          onClick={onToggle}
        >
          {collapsed ? (
            <ChevronRight size={15} aria-hidden="true" />
          ) : (
            <ChevronDown size={15} aria-hidden="true" />
          )}
        </button>
        <h3 id={`${id}-label`}>{label}</h3>
      </div>
      {!collapsed && (
        <div id={`${id}-content`} className="openspec-nav-group-content">
          {children}
        </div>
      )}
    </section>
  );
}

function OpenSpecNavigator({ view }: { view: OpenSpecView }) {
  const id = useId();
  const [filter, setFilter] = useState("");
  const [collapsed, setCollapsed] = useState({
    current: false,
    archived: false,
  });
  const query = filter.trim().toLocaleLowerCase();
  const current = orderChanges(view.state.data?.changes ?? []);
  const archived = orderChanges(view.archive.data?.changes ?? []);
  const currentVisible = current.filter((item) => matchesFilter(item, query));
  const archivedVisible = archived.filter((item) => matchesFilter(item, query));

  const renderEmpty = (message: string) => (
    <p className="muted openspec-nav-empty">{message}</p>
  );

  return (
    <aside className="openspec-nav-pane" aria-label={ui.openspecChanges}>
      <div className="openspec-nav-heading">
        <h2>{ui.openspecChanges}</h2>
      </div>
      <label className="backend-list-filter openspec-nav-filter">
        <span>{ui.filterOpenSpecChanges}</span>
        <input
          type="search"
          size={1}
          value={filter}
          onChange={(event) => setFilter(event.currentTarget.value)}
        />
      </label>
      <div className="openspec-nav-groups">
        <NavigatorGroup
          id={`${id}-current`}
          label={ui.openspecCurrent}
          collapsed={collapsed.current}
          onToggle={() =>
            setCollapsed((value) => ({
              ...value,
              current: !value.current,
            }))
          }
        >
          {view.state.isError ? (
            <ProblemNotice
              problem={problemOf(view.state.error)}
              message={ui.openspecLoadError}
              onRetry={() => void view.state.refetch()}
            />
          ) : !view.state.data ? (
            <output>{ui.loadingOpenSpec}</output>
          ) : current.length === 0 ? (
            renderEmpty(ui.noOpenSpecChanges)
          ) : currentVisible.length === 0 ? (
            renderEmpty(ui.noOpenSpecMatches)
          ) : (
            <ul className="openspec-nav-list">
              {currentVisible.map((item) => (
                <li key={item.name}>
                  <a
                    className="openspec-nav-open"
                    href={view.selectionHref({ changeName: item.name })}
                    aria-label={item.name}
                    aria-current={
                      !view.isArchived && item.name === view.changeName
                        ? "page"
                        : undefined
                    }
                    title={ui.openspecChangeHint(item.name, item.created)}
                    onClick={() => {
                      if (!view.references) view.setArchivedName(null);
                    }}
                  >
                    <NavigatorRowContent item={item} displayName={item.name} />
                  </a>
                </li>
              ))}
            </ul>
          )}
        </NavigatorGroup>
        <NavigatorGroup
          id={`${id}-archived`}
          label={ui.openspecArchived}
          collapsed={collapsed.archived}
          onToggle={() =>
            setCollapsed((value) => ({
              ...value,
              archived: !value.archived,
            }))
          }
        >
          {view.archive.isError ? (
            <ProblemNotice
              problem={problemOf(view.archive.error)}
              message={ui.openspecArchiveLoadError}
              onRetry={() => void view.archive.refetch()}
            />
          ) : !view.archive.data ? (
            <output>{ui.loadingOpenSpecArchive}</output>
          ) : archived.length === 0 ? (
            renderEmpty(ui.noOpenSpecArchive)
          ) : archivedVisible.length === 0 ? (
            renderEmpty(ui.noOpenSpecMatches)
          ) : (
            <ul className="openspec-nav-list">
              {archivedVisible.map((item) => {
                const displayName = parseArchiveName(item.name).name;
                const current =
                  view.isArchived && item.name === view.archivedName
                    ? "true"
                    : undefined;
                const title = ui.openspecChangeHint(item.name, item.created);
                return (
                  <li key={item.name}>
                    {view.references ? (
                      <a
                        className="openspec-nav-open"
                        href={view.selectionHref({
                          changeName: item.name,
                          archived: true,
                        })}
                        aria-label={displayName}
                        aria-current={current}
                        title={title}
                      >
                        <NavigatorRowContent
                          item={item}
                          displayName={displayName}
                        />
                      </a>
                    ) : (
                      <button
                        type="button"
                        className="openspec-nav-open"
                        aria-label={displayName}
                        aria-current={current}
                        title={title}
                        onClick={() => view.setArchivedName(item.name)}
                      >
                        <NavigatorRowContent
                          item={item}
                          displayName={displayName}
                        />
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </NavigatorGroup>
      </div>
    </aside>
  );
}

function ProjectChangeDetail({ view }: { view: OpenSpecView }) {
  const item = view.selectedChange.data;
  const compatibility = view.state.data?.compatibility;
  const title = view.hasSelection && item ? item.name : ui.openspecPanelTab;
  const detailRef = useRef<HTMLElement>(null);
  const selectionKey = view.hasSelection
    ? `${view.isArchived ? "archive" : "active"}:${
        view.isArchived ? view.archivedName : view.changeName
      }`
    : "";
  const previousSelection = useRef(selectionKey);
  // Keep the initial page focus; move focus only when the selection changes.

  useEffect(() => {
    if (previousSelection.current === selectionKey) return;
    previousSelection.current = selectionKey;
    if (selectionKey) detailRef.current?.focus();
  }, [selectionKey]);

  const header = (
    <div className="board-panel-heading openspec-detail-heading">
      <h2>{title}</h2>
      <div className="openspec-detail-actions">
        <IconButton label={ui.openspecRefresh} onClick={view.refresh}>
          <MaterialSymbol name={OPENSPEC_SYMBOLS.refresh} />
        </IconButton>
        {view.hasSelection && item && (view.references || !view.isArchived) && (
          <IconButton
            label={ui.copyOpenSpecLink}
            onClick={() => void view.copyLink(item.name)}
          >
            <MaterialSymbol name={OPENSPEC_SYMBOLS.copyLink} />
          </IconButton>
        )}
      </div>
    </div>
  );

  let content: ReactNode;
  if (!view.hasSelection) {
    const current = view.state.data?.changes;
    const archived = view.archive.data?.changes;
    const bothEmpty =
      Boolean(view.state.data && view.archive.data) &&
      current?.length === 0 &&
      archived?.length === 0;
    content = bothEmpty ? (
      <EmptyState
        title={ui.openspecEmpty}
        description={ui.openspecEmptyDescription}
      />
    ) : (
      <EmptyState title={ui.openspecSelectChange} />
    );
  } else if (view.referenceError) {
    content = <OpenSpecBlockingReferenceNotice view={view} />;
  } else if (view.selectedChange.isError) {
    content = (
      <>
        <ProblemNotice
          problem={problemOf(view.selectedChange.error)}
          message={ui.openspecChangeLoadError}
          onRetry={() => void view.selectedChange.refetch()}
        />
        <p>
          <a href={view.selectionHref(null)}>{ui.openspecBackToChanges}</a>
        </p>
      </>
    );
  } else if (!item) {
    content = <output>{ui.loadingOpenSpecChange}</output>;
  } else {
    content = (
      <article className="openspec-change">
        <OpenSpecChangeMeta item={item} compatibility={compatibility} />
        <OpenSpecArtifactView view={view} item={item} />
        <OpenSpecLinkedTasks view={view} />
      </article>
    );
  }

  return (
    <section
      ref={detailRef}
      className="openspec-detail-pane"
      aria-label={ui.projectOpenSpecTab}
      tabIndex={-1}
    >
      {header}
      {view.announcement && <output>{view.announcement}</output>}
      {content}
    </section>
  );
}

export function ProjectOpenSpecView(props: OpenSpecViewProps) {
  const view = useOpenSpecView(props);
  if (!view.enabled) {
    return <ProblemNotice message={ui.openspecUnavailable} />;
  }

  return (
    <OpenSpecLayout list={<OpenSpecNavigator view={view} />}>
      <ProjectChangeDetail view={view} />
    </OpenSpecLayout>
  );
}
