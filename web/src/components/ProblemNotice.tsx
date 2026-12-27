import type { Problem } from "../api/client";
import { routeHref } from "../app/routes";
import { text as ui } from "../strings";

export function ProblemNotice({
  problem,
  message,
  onRetry,
}: {
  problem?: Problem;
  message?: string;
  onRetry?: () => void;
}) {
  return (
    <div role="alert">
      {problem ? (
        <>
          <strong>{problem.title}</strong>
          {problem.detail && <p>{problem.detail}</p>}
          {problem.code === "session_active_assignments" && (
            <>
              <p>{ui.stopAssignmentsBeforeDeleting}</p>
              {!!problem.blocking_session_ids?.length && (
                <ul>
                  {problem.blocking_session_ids.map((sessionId) => (
                    <li key={sessionId}>
                      <a href={routeHref({ name: "session", sessionId })}>
                        {ui.blockingAssignment(sessionId)}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
          <details>
            <summary>{ui.details}</summary>
            <code>{problem.code}</code>
          </details>
        </>
      ) : (
        <span>{message}</span>
      )}
      {onRetry && (
        <button title={ui.retry} type="button" onClick={onRetry}>
          {ui.retry}
        </button>
      )}
    </div>
  );
}
