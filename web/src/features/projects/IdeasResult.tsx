import { useState } from "react";
import type { createApi } from "../../api/client";
import type { components } from "../../api/schema";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { useBoardResult } from "./useProjectBoard";

export function IdeasResult({
  api,
  workspaceId,
  projectId,
  resultId,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string | null;
  projectId: string | null | undefined;
  resultId: string;
}) {
  const result = useBoardResult(api, workspaceId, projectId, resultId);
  if (result.isError || !workspaceId || !projectId) {
    return (
      <p>
        <output>{ui.ideasResultUnavailable}</output>{" "}
        {result.isError && (
          <Button onClick={() => void result.refetch()}>{ui.retry}</Button>
        )}
      </p>
    );
  }
  if (!result.data) return <output>{ui.ideasLoadingResult}</output>;
  return <IdeasDocument result={result.data} />;
}

export function IdeasResultDisclosure(
  props: Parameters<typeof IdeasResult>[0],
) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{ui.ideasResult}</summary>
      {open && <IdeasResult {...props} />}
    </details>
  );
}

export function IdeasDocument({
  result,
}: {
  result: components["schemas"]["ProjectBoardResult"];
}) {
  return (
    <section className="board-form ideas-document" aria-label={ui.ideasResult}>
      <h2>{result.title ?? ui.ideasResult}</h2>
      <ul>
        {result.options.map((option) => (
          <li key={option.id}>
            <h3>
              {option.rank == null ? ui.ideasUnscored : `#${option.rank}`} ·{" "}
              {option.text}
            </h3>
            <p>{option.authors.map((author) => author.name).join(", ")}</p>
            {option.mean != null &&
              option.minimum != null &&
              option.maximum != null && (
                <p>
                  {ui.ideasScore(
                    option.mean,
                    option.minimum,
                    option.maximum,
                    option.vote_count,
                  )}
                </p>
              )}
            {option.originals.length > 1 && (
              <details>
                <summary>{ui.ideasOriginals}</summary>
                <ul>
                  {option.originals.map((original, index) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: Immutable documents can contain repeated text.
                    <li key={`${index}-${original}`}>{original}</li>
                  ))}
                </ul>
              </details>
            )}
            {option.objections.length ? (
              <>
                <p>{ui.ideasObjections}</p>
                <ul>
                  {option.objections.map((objection, index) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: Immutable documents can contain repeated text.
                    <li key={`${index}-${objection}`}>{objection}</li>
                  ))}
                </ul>
              </>
            ) : (
              option.vote_count > 0 && <p>{ui.ideasNoObjections}</p>
            )}
          </li>
        ))}
      </ul>
      {result.failures.length > 0 && (
        <ul>
          {result.failures.map((failure, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: Immutable documents can contain repeated text.
            <li key={`${index}-${failure}`}>{failure}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
