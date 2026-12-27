import type { components } from "../../api/schema";
import { text as ui } from "../../strings";

type ReviewThread = components["schemas"]["ReviewThread"];
type ProjectBoardResult = components["schemas"]["ProjectBoardResult"];

export function ReviewThreadItem({ thread }: { thread: ReviewThread }) {
  return (
    <article className="review-thread">
      <p className="review-thread-meta">
        <strong>{thread.author.name}</strong> ·{" "}
        {thread.classification === "blocking"
          ? ui.reviewBlocking
          : ui.reviewSuggestion}{" "}
        · {ui.reviewRound(thread.round)}
      </p>
      <p className="review-comment-text">{thread.text}</p>
      {thread.replies.length > 0 && (
        <ul className="review-replies">
          {thread.replies.map((reply, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: Replies in a thread can repeat text in one round.
            <li key={`${thread.id}-${reply.round}-${index}`}>
              <span className="review-reply-round">
                {ui.reviewRound(reply.round)}
              </span>{" "}
              {reply.text}
            </li>
          ))}
        </ul>
      )}
      {thread.decision && (
        <p className="review-decision">
          {ui.reviewDecision(
            thread.decision.outcome === "accepted_risk"
              ? ui.reviewAcceptedRisk
              : ui.reviewResolved,
            thread.decision.actor_name,
            thread.decision.round,
          )}
        </p>
      )}
    </article>
  );
}

export function ReviewThreadList({ threads }: { threads: ReviewThread[] }) {
  return (
    <ul className="review-threads">
      {threads.map((thread) => (
        <li key={thread.id}>
          <ReviewThreadItem thread={thread} />
        </li>
      ))}
    </ul>
  );
}

export function ReviewDocument({ result }: { result: ProjectBoardResult }) {
  const review = result.review;
  if (!review) {
    return (
      <section className="board-form ideas-document review-document">
        <output>{ui.ideasResultUnavailable}</output>
      </section>
    );
  }
  const byId = new Map(review.threads.map((thread) => [thread.id, thread]));
  const openIds = new Set(review.open_disagreement_ids);
  const acceptedIds = new Set(review.accepted_risk_ids);
  const open = review.open_disagreement_ids.flatMap((id) => {
    const thread = byId.get(id);
    return thread ? [thread] : [];
  });
  const accepted = review.accepted_risk_ids.flatMap((id) => {
    const thread = byId.get(id);
    return thread ? [thread] : [];
  });
  const other = review.threads.filter(
    (thread) => !openIds.has(thread.id) && !acceptedIds.has(thread.id),
  );
  return (
    <section
      className="board-form ideas-document review-document"
      aria-label={ui.reviewResult}
    >
      <h2>{result.title ?? ui.reviewResult}</h2>
      <p className="review-meta">
        {ui.reviewHolderName(review.holder.name)} ·{" "}
        {ui.reviewRoundsUsed(review.rounds)}
      </p>
      {result.failures.length > 0 && (
        <section aria-label={ui.reviewFailures}>
          <h3>{ui.reviewFailures}</h3>
          <ul>
            {result.failures.map((failure, index) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: Immutable documents can contain repeated failure text.
              <li key={`${index}-${failure}`}>{failure}</li>
            ))}
          </ul>
        </section>
      )}
      <section aria-label={ui.reviewFinalDraft}>
        <h3>{ui.reviewFinalDraft}</h3>
        <p className="review-draft">{review.draft}</p>
      </section>
      <section aria-label={ui.reviewOpenDisagreements}>
        <h3>{ui.reviewOpenDisagreements}</h3>
        {open.length ? (
          <ReviewThreadList threads={open} />
        ) : (
          <p>{ui.reviewNone}</p>
        )}
      </section>
      <section aria-label={ui.reviewAcceptedRisks}>
        <h3>{ui.reviewAcceptedRisks}</h3>
        {accepted.length ? (
          <ReviewThreadList threads={accepted} />
        ) : (
          <p>{ui.reviewNone}</p>
        )}
      </section>
      {other.length > 0 && (
        <section aria-label={ui.reviewOtherComments}>
          <h3>{ui.reviewOtherComments}</h3>
          <ReviewThreadList threads={other} />
        </section>
      )}
    </section>
  );
}
