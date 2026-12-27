import { useState } from "react";
import type { createApi } from "../../api/client";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import { DebateDocument } from "./DebateResult";
import { IdeasDocument } from "./IdeasResult";
import { ReviewDocument } from "./ReviewResult";
import { useBoardResult } from "./useProjectBoard";

export type ResultKind = "ideas" | "review" | "debate";

export function ScenarioResult({
  api,
  workspaceId,
  projectId,
  resultId,
  kindHint,
}: {
  api: ReturnType<typeof createApi>;
  workspaceId: string | null;
  projectId: string | null | undefined;
  resultId: string;
  kindHint?: ResultKind;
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
  if (!result.data) {
    return (
      <output>
        {kindHint === "review"
          ? ui.reviewLoadingResult
          : kindHint === "debate"
            ? ui.debateLoadingResult
            : ui.ideasLoadingResult}
      </output>
    );
  }
  return result.data.kind === "review" || result.data.review ? (
    <ReviewDocument result={result.data} />
  ) : result.data.kind === "debate" || result.data.debate ? (
    <DebateDocument result={result.data} />
  ) : (
    <IdeasDocument result={result.data} />
  );
}

export function ScenarioResultDisclosure({
  summary,
  ...props
}: Parameters<typeof ScenarioResult>[0] & { summary?: string }) {
  const [open, setOpen] = useState(false);
  const fallback =
    props.kindHint === "review"
      ? ui.reviewResult
      : props.kindHint === "debate"
        ? ui.debateResult
        : ui.ideasResult;
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{summary ?? fallback}</summary>
      {open && <ScenarioResult {...props} />}
    </details>
  );
}
