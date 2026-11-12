import type { Problem } from "../api/client";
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
          <details>
            <summary>{ui.details}</summary>
            <code>{problem.code}</code>
          </details>
        </>
      ) : (
        <span>{message}</span>
      )}
      {onRetry && (
        <button type="button" onClick={onRetry}>
          {ui.retry}
        </button>
      )}
    </div>
  );
}
