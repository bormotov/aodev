import { type ReactNode, useId } from "react";
import { ApiError } from "../../api/client";
import { SafeMarkdown } from "../../components/MarkdownText";
import { MaterialSymbol } from "../../components/MaterialSymbol";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { OpenSpecView } from "./useOpenSpecView";

type State = NonNullable<OpenSpecView["state"]["data"]>;
type Detail = NonNullable<OpenSpecView["selectedChange"]["data"]>;

function problemOf(error: unknown) {
  return error instanceof ApiError ? error.problem : undefined;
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
  } = view;
  const idPrefix = useId();
  const selectedEntry = item.artifacts.find((entry) => entry.id === artifact);
  const selectedStatus = selectedEntry?.status ?? "pending";
  const selectedPresent = selectedEntry?.present ?? false;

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

  const body = (() => {
    if (artifact === "specs") {
      if (item.skip_specs || selectedStatus === "skipped")
        return <p>{ui.openspecArtifactStatus("skipped")}</p>;
      if (!item.delta_capabilities.length)
        return <p>{ui.openspecNoDeltaSpecs}</p>;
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
          {delta.isError ? (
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
    return (
      <div className="openspec-reader">
        <SafeMarkdown
          value={
            artifact === "tasks"
              ? normalizeTaskMarkdown(artifactText.data.text, item.tasks)
              : artifactText.data.text
          }
        />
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
