import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, type createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { ChatStopButton } from "../chat/ChatActions";
import type { ConnectionInfo } from "../connection/Connection";
import { ReviewThreadItem } from "./ReviewResult";
import {
  boardKey,
  closeBoardReviewComment,
  useReviewRunLocation,
} from "./useProjectBoard";
import { projectWorkspaceId } from "./useProjects";

export function ReviewProgress({
  api,
  connection,
  projectId,
  sessionId,
  scenario,
  reviewSupported,
  onStop,
}: {
  api: ReturnType<typeof createApi>;
  connection: ConnectionInfo;
  projectId: string | null | undefined;
  sessionId: string;
  scenario: components["schemas"]["ScenarioProgress"];
  reviewSupported: boolean;
  onStop?: () => void;
}) {
  const review = scenario.review;
  const cache = useQueryClient();
  const [closeError, setCloseError] = useState<string>();
  const workspaceId = projectWorkspaceId(connection);
  const running = scenario.status === "running";
  const hasOpenBlocker =
    running &&
    review?.threads.some(
      (thread) => thread.classification === "blocking" && !thread.decision,
    );
  const location = useReviewRunLocation(
    api,
    connection.baseUrl,
    workspaceId,
    projectId,
    sessionId,
    reviewSupported && Boolean(hasOpenBlocker),
  );
  const close = useMutation({
    mutationFn: async (commentId: string) => {
      if (
        !workspaceId ||
        !projectId ||
        !location.data?.cardId ||
        !location.data?.launchId
      ) {
        throw new ApiError(404);
      }
      return closeBoardReviewComment(
        api,
        workspaceId,
        projectId,
        location.data.cardId,
        location.data.launchId,
        commentId,
      );
    },
    onSuccess: async () => {
      setCloseError(undefined);
      await cache.invalidateQueries({ queryKey: ["session", sessionId] });
    },
    onError: async (error) => {
      setCloseError(
        error instanceof ApiError
          ? error.status === 409
            ? ui.reviewCloseConflict
            : error.status === 404
              ? ui.reviewCloseUnavailable
              : ui.reviewCloseFailed
          : ui.reviewCloseFailed,
      );
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["session", sessionId] }),
        ...(workspaceId && projectId
          ? [
              cache.invalidateQueries({
                queryKey: boardKey(connection.baseUrl, workspaceId, projectId),
              }),
              cache.invalidateQueries({
                queryKey: ["board-results", workspaceId, projectId],
              }),
            ]
          : []),
      ]);
    },
  });

  if (!review) return null;
  const summary =
    scenario.status === "running"
      ? ui.reviewRunning(
          review.round,
          review.max_rounds,
          ui.boardTaskType(scenario.phase),
          scenario.completed_steps,
          scenario.total_steps,
          scenario.failure_count,
        )
      : scenario.status === "completed"
        ? ui.reviewSummary(
            review.round,
            review.max_rounds,
            scenario.completed_steps,
            scenario.total_steps,
            scenario.failure_count,
          )
        : scenario.status === "failed"
          ? ui.reviewFailed
          : ui.reviewCancelled;
  return (
    <>
      <div className="scenario-progress-line">
        <output>{summary}</output>
        {running && onStop && <ChatStopButton onClick={onStop} />}
      </div>
      {scenario.status !== "completed" && (
        <>
          {review.failures.length > 0 && (
            <section aria-label={ui.reviewFailures}>
              <h3>{ui.reviewFailures}</h3>
              <ul>
                {review.failures.map((failure, index) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Repeated failure text is possible.
                  <li key={`${index}-${failure}`}>{failure}</li>
                ))}
              </ul>
            </section>
          )}
          <section aria-label={ui.reviewCurrentDraft}>
            <h3>{ui.reviewCurrentDraft}</h3>
            <p className="review-draft">{review.draft}</p>
          </section>
          <section aria-label={ui.reviewComments}>
            <h3>{ui.reviewComments}</h3>
            {review.threads.length === 0 ? (
              <p>{ui.reviewNone}</p>
            ) : (
              <ul className="review-threads">
                {review.threads.map((thread) => (
                  <li key={thread.id}>
                    <ReviewThreadItem thread={thread} />
                    {running &&
                      reviewSupported &&
                      thread.classification === "blocking" &&
                      !thread.decision && (
                        <div className="review-thread-actions">
                          <Button
                            size="sm"
                            disabled={close.isPending || !location.data}
                            aria-describedby={`review-risk-${thread.id}`}
                            onClick={() => {
                              setCloseError(undefined);
                              close.mutate(thread.id);
                            }}
                          >
                            {ui.reviewClose}
                          </Button>
                          <span
                            id={`review-risk-${thread.id}`}
                            className="review-risk-hint"
                          >
                            {ui.reviewCloseAcceptsRisk}
                          </span>
                        </div>
                      )}
                  </li>
                ))}
              </ul>
            )}
          </section>
          {closeError && <p role="alert">{closeError}</p>}
        </>
      )}
    </>
  );
}
