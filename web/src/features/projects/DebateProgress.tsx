import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { FormActions, InlineActions } from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { ChatStopButton } from "../chat/ChatActions";
import type { ConnectionInfo } from "../connection/Connection";
import {
  DebateIdeaList,
  DebateInputCard,
  DebateObjectionList,
} from "./DebateResult";
import {
  boardKey,
  continueBoardDebate,
  useDebateRunLocation,
} from "./useProjectBoard";
import { projectWorkspaceId } from "./useProjects";

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return ui.debateContinueConflict;
    if (error.status === 404) return ui.debateContinueUnavailable;
    if (error.status === 422) return ui.debateContinueInvalid;
  }
  return ui.debateContinueFailed;
}

export function DebateProgress({
  api,
  connection,
  projectId,
  sessionId,
  scenario,
  debateSupported,
  onStop,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  projectId: string | null | undefined;
  sessionId: string;
  scenario: components["schemas"]["ScenarioProgress"];
  debateSupported: boolean;
  onStop?: () => void;
}) {
  const debate = scenario.debate;
  const cache = useQueryClient();
  const [closureReasons, setClosureReasons] = useState<Record<string, string>>(
    {},
  );
  const [constraints, setConstraints] = useState<string[]>([]);
  const [questions, setQuestions] = useState<string[]>([]);
  const [submitError, setSubmitError] = useState<string>();
  const submitting = useRef(false);
  const workspaceId = projectWorkspaceId(connection);
  const running = scenario.status === "running";
  const waiting = running && scenario.phase === "waiting";
  const location = useDebateRunLocation(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    sessionId,
    debateSupported && waiting,
  );
  const activeIdeas = (debate?.ideas ?? []).filter((idea) => !idea.withdrawal);
  const resetKey = debate
    ? `${scenario.message_id}:${debate.round}:${scenario.phase}:${debate.ideas
        .map((idea) => idea.id)
        .join(",")}`
    : "";
  // biome-ignore lint/correctness/useExhaustiveDependencies: Reset staged edits when the pause identity changes.
  useEffect(() => {
    setClosureReasons({});
    setConstraints([]);
    setQuestions([]);
    setSubmitError(undefined);
    submitting.current = false;
  }, [resetKey]);

  const mutation = useMutation({
    mutationFn: async (body: components["schemas"]["DebateContinue"]) => {
      if (
        !workspaceId ||
        !projectId ||
        !location.data?.cardId ||
        !location.data?.launchId
      ) {
        throw new ApiError(404);
      }
      return continueBoardDebate(
        api,
        workspaceId,
        projectId,
        location.data.cardId,
        location.data.launchId,
        body,
      );
    },
    onSuccess: async () => {
      setSubmitError(undefined);
      setClosureReasons({});
      setConstraints([]);
      setQuestions([]);
      await cache.invalidateQueries({ queryKey: ["session", sessionId] });
      if (workspaceId && projectId) {
        await Promise.all([
          cache.invalidateQueries({
            queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
          }),
          cache.invalidateQueries({
            queryKey: ["board-results", workspaceId, projectId],
          }),
        ]);
      }
    },
    onError: async (error) => {
      setSubmitError(errorMessage(error));
      await cache.invalidateQueries({ queryKey: ["session", sessionId] });
      if (workspaceId && projectId) {
        await Promise.all([
          cache.invalidateQueries({
            queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
          }),
          cache.invalidateQueries({
            queryKey: [
              "debate-run-location",
              connection.baseUrl,
              workspaceId,
              projectId,
              sessionId,
            ],
          }),
          cache.invalidateQueries({
            queryKey: ["board-results", workspaceId, projectId],
          }),
        ]);
      }
    },
    onSettled: () => {
      submitting.current = false;
    },
  });

  if (!debate) return null;
  const summary =
    scenario.status === "running"
      ? ui.debateRunning(
          debate.round,
          debate.max_rounds,
          ui.boardTaskType(scenario.phase),
          scenario.completed_steps,
          scenario.total_steps,
          scenario.failure_count,
        )
      : scenario.status === "completed"
        ? ui.debateSummary(
            debate.round,
            debate.max_rounds,
            scenario.completed_steps,
            scenario.total_steps,
            scenario.failure_count,
          )
        : scenario.status === "failed"
          ? ui.debateFailed
          : ui.debateCancelled;
  const closureEntries = Object.entries(closureReasons);
  const valid =
    waiting &&
    Boolean(location.data) &&
    closureEntries.every(([, reason]) => reason.trim().length > 0) &&
    constraints.every((value) => value.trim().length > 0) &&
    questions.every((value) => value.trim().length > 0);
  const submit = () => {
    if (!valid || submitting.current || mutation.isPending) return;
    submitting.current = true;
    mutation.mutate({
      round: debate.round,
      closures: closureEntries.map(([ideaId, reason]) => ({
        idea_id: ideaId,
        reason: reason.trim(),
      })),
      constraints: constraints.map((value) => value.trim()),
      questions: questions.map((value) => value.trim()),
    });
  };
  return (
    <>
      <div className="scenario-progress-line">
        <output>{summary}</output>
        {running && onStop && <ChatStopButton onClick={onStop} />}
      </div>
      {scenario.status !== "completed" && (
        <>
          {debate.failures.length > 0 && (
            <section aria-label={ui.reviewFailures}>
              <h3>{ui.reviewFailures}</h3>
              <ul>
                {debate.failures.map((failure, index) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Repeated failure text is possible.
                  <li key={`${index}-${failure}`}>{failure}</li>
                ))}
              </ul>
            </section>
          )}
          <section aria-label={ui.debateIdeas}>
            <h3>{ui.debateIdeas}</h3>
            <DebateIdeaList ideas={debate.ideas} />
          </section>
          <section aria-label={ui.debateObjections}>
            <h3>{ui.debateObjections}</h3>
            <DebateObjectionList objections={debate.objections} />
          </section>
          {debate.user_input.length > 0 && (
            <section aria-label={ui.debateUserInput}>
              <h3>{ui.debateUserInput}</h3>
              <ul className="debate-inputs">
                {debate.user_input.map((input) => (
                  <li key={`${input.round}-${input.actor_id}`}>
                    <DebateInputCard input={input} />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {waiting && (
            <section
              className="debate-staging"
              aria-label={ui.debateStagedEdits}
            >
              <h3>{ui.debateStagedEdits}</h3>
              <p className="debate-staging-warning">{ui.debateStagedWarning}</p>
              {activeIdeas.map((idea) => {
                const selected = idea.id in closureReasons;
                return (
                  <div className="debate-closure" key={idea.id}>
                    <label>
                      <input
                        type="checkbox"
                        checked={selected}
                        disabled={mutation.isPending}
                        onChange={(event) =>
                          setClosureReasons((current) => {
                            if (!event.target.checked) {
                              return Object.fromEntries(
                                Object.entries(current).filter(
                                  ([ideaId]) => ideaId !== idea.id,
                                ),
                              );
                            }
                            return { ...current, [idea.id]: "" };
                          })
                        }
                      />
                      {ui.debateCloseIdea(idea.text)}
                    </label>
                    {selected && (
                      <label>
                        {ui.debateClosureReason(idea.text)}
                        <input
                          value={closureReasons[idea.id] ?? ""}
                          disabled={mutation.isPending}
                          onChange={(event) =>
                            setClosureReasons((current) => ({
                              ...current,
                              [idea.id]: event.target.value,
                            }))
                          }
                        />
                      </label>
                    )}
                  </div>
                );
              })}
              <section aria-label={ui.debateConstraints}>
                <h4>{ui.debateConstraints}</h4>
                {constraints.map((value, index) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Users can add and remove ordered rows.
                  <div className="debate-input-row" key={index}>
                    <input
                      aria-label={ui.debateConstraintInput(index + 1)}
                      value={value}
                      disabled={mutation.isPending}
                      onChange={(event) =>
                        setConstraints((current) =>
                          current.map((item, position) =>
                            position === index ? event.target.value : item,
                          ),
                        )
                      }
                    />
                    <InlineActions>
                      <Button
                        size="sm"
                        aria-label={ui.debateRemoveConstraint}
                        disabled={mutation.isPending}
                        onClick={() =>
                          setConstraints((current) =>
                            current.filter((_, position) => position !== index),
                          )
                        }
                      >
                        {ui.debateRemove}
                      </Button>
                    </InlineActions>
                  </div>
                ))}
                <InlineActions>
                  <Button
                    size="sm"
                    disabled={mutation.isPending}
                    onClick={() =>
                      setConstraints((current) => [...current, ""])
                    }
                  >
                    {ui.debateAddConstraint}
                  </Button>
                </InlineActions>
              </section>
              <section aria-label={ui.debateQuestions}>
                <h4>{ui.debateQuestions}</h4>
                {questions.map((value, index) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Users can add and remove ordered rows.
                  <div className="debate-input-row" key={index}>
                    <input
                      aria-label={ui.debateQuestionInput(index + 1)}
                      value={value}
                      disabled={mutation.isPending}
                      onChange={(event) =>
                        setQuestions((current) =>
                          current.map((item, position) =>
                            position === index ? event.target.value : item,
                          ),
                        )
                      }
                    />
                    <InlineActions>
                      <Button
                        size="sm"
                        aria-label={ui.debateRemoveQuestion}
                        disabled={mutation.isPending}
                        onClick={() =>
                          setQuestions((current) =>
                            current.filter((_, position) => position !== index),
                          )
                        }
                      >
                        {ui.debateRemove}
                      </Button>
                    </InlineActions>
                  </div>
                ))}
                <InlineActions>
                  <Button
                    size="sm"
                    disabled={mutation.isPending}
                    onClick={() => setQuestions((current) => [...current, ""])}
                  >
                    {ui.debateAddQuestion}
                  </Button>
                </InlineActions>
              </section>
              {submitError && <p role="alert">{submitError}</p>}
              <FormActions>
                <Button
                  variant="primary"
                  disabled={!valid || mutation.isPending}
                  onClick={submit}
                >
                  {ui.debateContinue}
                </Button>
              </FormActions>
            </section>
          )}
          {submitError && !waiting && <p role="alert">{submitError}</p>}
        </>
      )}
    </>
  );
}
