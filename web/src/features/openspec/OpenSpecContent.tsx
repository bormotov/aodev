import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { Components } from "react-markdown";
import { ApiError } from "../../api/client";
import type { components } from "../../api/schema";
import { SafeMarkdown } from "../../components/MarkdownText";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Badge, Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { OpenSpecView } from "./useOpenSpecView";

type State = NonNullable<OpenSpecView["state"]["data"]>;
type Detail = NonNullable<OpenSpecView["selectedChange"]["data"]>;
type Problem = components["schemas"]["Problem"];
type Section = components["schemas"]["OpenSpecSection"];

function problemOf(error: unknown) {
  return error instanceof ApiError ? error.problem : undefined;
}

function targetSelection(
  target: { changeName: string; archived: boolean },
  extra?: {
    artifact?: "proposal" | "design" | "tasks" | "specs";
    capability?: string;
    section?: string;
  },
) {
  return {
    changeName: target.changeName,
    ...(target.archived ? { archived: true } : {}),
    ...extra,
  };
}

export function OpenSpecReferenceIssue({
  view,
  problem,
  message,
  recovery,
  sectionCandidates,
}: {
  view: OpenSpecView;
  problem?: Problem;
  message?: string;
  recovery?: { href: string; label: string };
  sectionCandidates?: Section[];
}) {
  const archiveCandidates = problem?.archive_candidates ?? [];
  const candidates = problem?.section_candidates ?? sectionCandidates ?? [];
  return (
    <div className="openspec-reference-issue">
      <ProblemNotice problem={problem} message={message} />
      {problem && message && <p>{message}</p>}
      {recovery && (
        <p>
          <a href={recovery.href}>{recovery.label}</a>
        </p>
      )}
      {archiveCandidates.length > 0 && (
        <ul className="openspec-candidate-list">
          {archiveCandidates.map((candidate) => (
            <li key={candidate.name}>
              <a
                href={view.selectionHref({
                  changeName: candidate.name,
                  archived: true,
                })}
              >
                {ui.openspecChangeHint(
                  candidate.name,
                  candidate.created ?? null,
                )}
              </a>
            </li>
          ))}
        </ul>
      )}
      {candidates.length > 0 && (
        <ul className="openspec-candidate-list">
          {candidates.map((candidate) => (
            <li key={`${candidate.line}:${candidate.heading}`}>
              {ui.openspecSectionCandidate(candidate.heading, candidate.line)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function OpenSpecBlockingReferenceNotice({
  view,
}: {
  view: OpenSpecView;
}) {
  if (!view.referenceError) return null;
  return (
    <OpenSpecReferenceIssue
      view={view}
      problem={view.referenceProblem}
      message={
        view.referenceProblem ? undefined : ui.openspecReferenceLoadError
      }
      recovery={{
        href: view.selectionHref(null),
        label: ui.openspecBackToChanges,
      }}
    />
  );
}

export function OpenSpecStateBoundary({
  view: { enabled, state },
  children,
}: {
  view: OpenSpecView;
  children: (state: State) => ReactNode;
}) {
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
  return children(state.data);
}

export function OpenSpecCompatibility({
  compatibility,
}: {
  compatibility: State["compatibility"];
}) {
  return (
    <p className="openspec-compatibility" title={ui.openspecCompatibility}>
      {ui.openspecVersion(
        compatibility.version ?? ui.openspecUnknownVersion,
        compatibility.supported_range,
      )}
    </p>
  );
}

export function OpenSpecChangeMeta({
  item,
  compatibility,
}: {
  item: Detail;
  compatibility?: State["compatibility"];
}) {
  return (
    <div className="openspec-meta">
      <p>{ui.openspecSchema(item.schema)}</p>
      {item.goal && <p>{ui.openspecGoal(item.goal)}</p>}
      {item.created && <p>{ui.openspecCreated(item.created)}</p>}
      <p>{ui.openspecTaskProgress(item.completed_tasks, item.total_tasks)}</p>
      {compatibility && <OpenSpecCompatibility compatibility={compatibility} />}
    </div>
  );
}

/**
 * Collapsible reverse navigation from the selected change to board cards.
 *
 * Every card is a plain route link: following one creates no session and
 * submits no turn. The section stays absent when either project feature or the
 * capability is unavailable, so the document remains readable on its own.
 */
export function OpenSpecLinkedTasks({ view }: { view: OpenSpecView }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const { linkedTasks, linkedTasksEnabled, cardHref } = view;
  if (!linkedTasksEnabled || !cardHref) return null;
  if (linkedTasks.isError) {
    if (
      linkedTasks.error instanceof ApiError &&
      [403, 404].includes(linkedTasks.error.status)
    )
      return null;
    return (
      <ProblemNotice
        message={ui.linkedBoardTasksLoadError}
        onRetry={() => void linkedTasks.refetch()}
      />
    );
  }
  const items = linkedTasks.data?.items;
  if (!items?.length) return null;
  return (
    <section className="openspec-linked-tasks" aria-label={ui.linkedBoardTasks}>
      <button
        type="button"
        className="chip board-links-toggle"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((value) => !value)}
      >
        <MaterialSymbol name="task_alt" size={16} />
        <span>{ui.linkedBoardTasksCount(items.length)}</span>
      </button>
      <div id={id} hidden={!open}>
        {open && (
          <ul className="board-link-list openspec-linked-task-list">
            {items.map((item) => (
              <li key={item.card_id} className="board-link-item">
                <a className="board-link-peer" href={cardHref(item.card_id)}>
                  {item.title}
                </a>
                <span className="board-link-column">
                  {ui.linkedBoardTaskColumn(item.column_id)}
                </span>
                {item.roles.map((role) => (
                  <Badge
                    key={role}
                    tone={role === "input" ? "info" : "success"}
                  >
                    {role === "input"
                      ? ui.linkedBoardTaskRoleInput
                      : ui.linkedBoardTaskRoleResult}
                  </Badge>
                ))}
                {item.result_ids.length > 0 && (
                  <span className="openspec-linked-results">
                    {ui.linkedBoardTaskResults(item.result_ids.length)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

const TASK_LINE = /^(\s*(?:[-*+]|\d+[.)])\s+)\[([^\]]*)\](.*)$/;

/**
 * Replace task markers with standard GFM checkboxes using the API completion
 * state matched by source line, including nonstandard markers such as `[~]`.
 */
export function normalizeTaskMarkdown(
  text: string,
  tasks: readonly { line: number; completed: boolean }[],
): string {
  const byLine = new Map(tasks.map((task) => [task.line, task.completed]));
  return text
    .split("\n")
    .map((line, index) => {
      const completed = byLine.get(index + 1);
      if (completed === undefined) return line;
      const match = TASK_LINE.exec(line);
      if (!match) return line;
      return `${match[1]}[${completed ? "x" : " "}]${match[3]}`;
    })
    .join("\n");
}

const taskMarkdownComponents: Components = {
  h2: ({ node, children, ...props }) => {
    const line = node?.position?.start.line;
    return (
      <h2 {...props} data-openspec-line={line}>
        {children}
      </h2>
    );
  },
};

export function OpenSpecArtifactView({
  view,
  item,
}: {
  view: OpenSpecView;
  item: Detail;
}) {
  const {
    artifact,
    setArtifact,
    capability,
    setCapability,
    artifactText,
    delta,
    target,
    sections,
    activeSection,
    sectionIssue,
  } = view;
  const idPrefix = useId();
  const readerRef = useRef<HTMLDivElement>(null);
  const selectedEntry = item.artifacts.find((entry) => entry.id === artifact);
  const selectedStatus = selectedEntry?.status ?? "pending";
  const selectedPresent = selectedEntry?.present ?? false;

  const listHref = view.selectionHref(null);
  const changeHref = target
    ? view.selectionHref(targetSelection(target))
    : listHref;
  const tasksHref = target
    ? view.selectionHref(targetSelection(target, { artifact: "tasks" }))
    : listHref;
  const specsHref = target
    ? view.selectionHref(targetSelection(target, { artifact: "specs" }))
    : listHref;

  const navigationKey = `${target?.archived ? "archive" : "change"}:${
    target?.changeName ?? ""
  }:${artifact}:${view.section ?? ""}:${capability ?? ""}`;
  const previousNavigation = useRef<string | null>(null);
  const pendingScroll = useRef(false);
  useEffect(() => {
    if (previousNavigation.current === navigationKey) return;
    previousNavigation.current = navigationKey;
    pendingScroll.current =
      view.references && artifact === "tasks" && !!view.section;
  }, [navigationKey, view.references, artifact, view.section]);
  useEffect(() => {
    if (!pendingScroll.current) return;
    if (sectionIssue) {
      pendingScroll.current = false;
      return;
    }
    if (!activeSection) return;
    const targetHeading = readerRef.current?.querySelector<HTMLElement>(
      `[data-openspec-line="${activeSection.line}"]`,
    );
    if (!targetHeading) return;
    targetHeading.scrollIntoView({ block: "start" });
    pendingScroll.current = false;
  }, [activeSection, sectionIssue]);

  const tabs = (
    <div
      className="openspec-artifact-tabs"
      role="tablist"
      aria-label={ui.openspecArtifacts}
    >
      {item.artifacts.map((entry) => {
        const label = ui.openspecArtifactLabel(entry.id);
        const status = ui.openspecArtifactStatus(entry.status);
        const statusIcon =
          entry.status === "done"
            ? "check_box"
            : entry.status === "skipped"
              ? "indeterminate_check_box"
              : undefined;
        const selected = artifact === entry.id;
        return (
          <button
            title={`${label}: ${status}`}
            key={entry.id}
            id={`${idPrefix}-${entry.id}`}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={`${idPrefix}-body`}
            tabIndex={selected ? 0 : -1}
            className="session-panel-tab"
            disabled={!entry.present && entry.status !== "skipped"}
            onClick={() => setArtifact(entry.id)}
          >
            {label}
            {statusIcon ? (
              <>
                <span
                  className="openspec-artifact-status-icon"
                  aria-hidden="true"
                >
                  <MaterialSymbol name={statusIcon} size={16} />
                </span>
                <span className="sr-only">{status}</span>
              </>
            ) : (
              <span className="badge">{status}</span>
            )}
          </button>
        );
      })}
    </div>
  );

  const sectionNavigation =
    artifact === "tasks" && view.references && sections.length > 0 && target ? (
      <nav className="openspec-sections" aria-label={ui.openspecSections}>
        <h3>{ui.openspecSections}</h3>
        <ul>
          {sections.map((section) => (
            <li key={`${section.line}:${section.key}:${section.heading}`}>
              <a
                href={view.selectionHref(
                  targetSelection(target, {
                    artifact: "tasks",
                    section: section.key,
                  }),
                )}
                aria-current={
                  activeSection?.key === section.key &&
                  activeSection.line === section.line
                    ? "location"
                    : undefined
                }
              >
                {section.heading}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    ) : null;

  const body = (() => {
    if (
      artifact !== "specs" &&
      (view.documentProblem || view.explicitArtifactUnavailable)
    ) {
      return (
        <OpenSpecReferenceIssue
          view={view}
          problem={view.documentProblem}
          message={
            view.documentProblem
              ? undefined
              : ui.openspecArtifactUnavailable(
                  ui.openspecArtifactLabel(artifact),
                )
          }
          recovery={{ href: changeHref, label: ui.openspecOpenChange }}
        />
      );
    }
    if (artifact === "specs") {
      if (item.skip_specs || selectedStatus === "skipped")
        return <p>{ui.openspecArtifactStatus("skipped")}</p>;
      if (!item.delta_capabilities.length)
        return <p>{ui.openspecNoDeltaSpecs}</p>;
      const specsUnavailable =
        view.documentProblem !== undefined ||
        view.explicitCapabilityUnavailable;
      return (
        <>
          <fieldset
            className="openspec-delta-tabs"
            aria-label={ui.openspecDeltaSpecs}
          >
            <legend className="sr-only">{ui.openspecDeltaSpecs}</legend>
            {item.delta_capabilities.map((name) => (
              <Button
                key={name}
                size="sm"
                variant={capability === name ? "primary" : "ghost"}
                aria-pressed={capability === name}
                onClick={() => setCapability(name)}
              >
                {name}
              </Button>
            ))}
          </fieldset>
          {specsUnavailable ? (
            <OpenSpecReferenceIssue
              view={view}
              problem={view.documentProblem}
              message={ui.openspecDeltaUnavailable(capability ?? "")}
              recovery={{ href: specsHref, label: ui.openspecOpenSpecs }}
            />
          ) : delta.isError ? (
            <ProblemNotice
              problem={problemOf(delta.error)}
              message={ui.openspecChangeLoadError}
              onRetry={() => void delta.refetch()}
            />
          ) : delta.data ? (
            <div className="openspec-reader">
              <SafeMarkdown value={delta.data.text} />
            </div>
          ) : (
            <output>{ui.loadingOpenSpecChange}</output>
          )}
        </>
      );
    }
    if (!selectedPresent) {
      return <p>{ui.openspecArtifactStatus(selectedStatus)}</p>;
    }
    if (artifactText.isError) {
      return (
        <ProblemNotice
          problem={problemOf(artifactText.error)}
          message={ui.openspecChangeLoadError}
          onRetry={() => void artifactText.refetch()}
        />
      );
    }
    if (!artifactText.data) {
      return <output>{ui.loadingOpenSpecChange}</output>;
    }
    if (artifact === "tasks") {
      return (
        <>
          {sectionNavigation}
          {sectionIssue && (
            <OpenSpecReferenceIssue
              view={view}
              problem={sectionIssue.problem}
              message={
                sectionIssue.kind === "ambiguous"
                  ? ui.openspecSectionAmbiguous(view.section ?? "")
                  : ui.openspecSectionUnavailable(view.section ?? "")
              }
              recovery={{ href: tasksHref, label: ui.openspecOpenTasks }}
              sectionCandidates={
                sectionIssue.problem ? undefined : sectionIssue.candidates
              }
            />
          )}
          <div className="openspec-reader" ref={readerRef}>
            <SafeMarkdown
              value={normalizeTaskMarkdown(artifactText.data.text, item.tasks)}
              components={taskMarkdownComponents}
            />
          </div>
        </>
      );
    }
    return (
      <div className="openspec-reader">
        <SafeMarkdown value={artifactText.data.text} />
      </div>
    );
  })();

  return (
    <section className="openspec-artifact" aria-label={ui.openspecArtifacts}>
      {tabs}
      <div
        id={`${idPrefix}-body`}
        className="openspec-artifact-body"
        role="tabpanel"
        aria-labelledby={`${idPrefix}-${artifact}`}
      >
        {body}
      </div>
    </section>
  );
}
