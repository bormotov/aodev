import type { components } from "../../api/schema";
import { text as ui } from "../../strings";

type ProjectBoardResult = components["schemas"]["ProjectBoardResult"];
type DebateIdea = components["schemas"]["DebateIdea"];
type DebateObjection = components["schemas"]["DebateObjection"];
type DebateInput = components["schemas"]["DebateInput"];

export function DebateIdeaCard({ idea }: { idea: DebateIdea }) {
  return (
    <article className="debate-idea">
      <p className="debate-idea-meta">
        <strong>{idea.author.name}</strong> · {ui.boardTaskType(idea.status)} ·{" "}
        {ui.reviewRound(idea.introduced_round)}
      </p>
      <p className="debate-idea-text">{idea.text}</p>
      {idea.original_text !== idea.text && (
        <p className="debate-original">
          <span>{ui.debateOriginalText}:</span> {idea.original_text}
        </p>
      )}
      {idea.revisions.length > 0 && (
        <ul className="debate-revisions" aria-label={ui.debateRevisions}>
          {idea.revisions.map((revision, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: One idea can be revised once per round.
            <li key={`${idea.id}-${revision.round}-${index}`}>
              <span className="debate-meta">
                {revision.author.name} · {ui.reviewRound(revision.round)}
              </span>{" "}
              {revision.text}
            </li>
          ))}
        </ul>
      )}
      {idea.withdrawal && (
        <p className="debate-withdrawal">
          {ui.debateWithdrawal(
            idea.withdrawal.actor_name,
            idea.withdrawal.actor_kind,
            idea.withdrawal.round,
          )}
          <br />
          {ui.debateWithdrawalReason(idea.withdrawal.reason)}
        </p>
      )}
      {idea.unexamined && (
        <p className="debate-unexamined">{ui.debateUnexamined}</p>
      )}
    </article>
  );
}

export function DebateIdeaList({ ideas }: { ideas: DebateIdea[] }) {
  if (ideas.length === 0) return <p>{ui.debateNone}</p>;
  return (
    <ul className="debate-ideas">
      {ideas.map((idea) => (
        <li key={idea.id}>
          <DebateIdeaCard idea={idea} />
        </li>
      ))}
    </ul>
  );
}

export function DebateObjectionCard({
  objection,
}: {
  objection: DebateObjection;
}) {
  return (
    <article className="debate-objection">
      <p className="debate-objection-meta">
        <strong>{objection.critic.name}</strong> ·{" "}
        {ui.boardTaskType(objection.status)} · {ui.reviewRound(objection.round)}
      </p>
      <p>{objection.argument}</p>
      <p className="debate-criterion">
        {ui.debateCriterion(objection.criterion)}
      </p>
      {objection.exchanges.length > 0 && (
        <ul className="debate-exchanges" aria-label={ui.debateExchanges}>
          {objection.exchanges.map((exchange, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: One objection can be answered and judged each round.
            <li key={`${objection.id}-${exchange.round}-${index}`}>
              <span className="debate-exchange-meta">
                {ui.debateExchangeMeta(
                  exchange.actor.name,
                  exchange.kind,
                  exchange.round,
                )}
              </span>{" "}
              {exchange.reason}
              {exchange.argument ? ` — ${exchange.argument}` : ""}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

export function DebateObjectionList({
  objections,
}: {
  objections: DebateObjection[];
}) {
  if (objections.length === 0) return <p>{ui.debateNone}</p>;
  return (
    <ul className="debate-objections">
      {objections.map((objection) => (
        <li key={objection.id}>
          <DebateObjectionCard objection={objection} />
        </li>
      ))}
    </ul>
  );
}

export function DebateInputCard({ input }: { input: DebateInput }) {
  return (
    <article className="debate-input">
      <p className="debate-input-meta">
        <strong>{input.actor_name}</strong> · {ui.reviewRound(input.round)}
      </p>
      {input.constraints.length === 0 && input.questions.length === 0 ? (
        <p>{ui.debateNone}</p>
      ) : (
        <>
          {input.constraints.length > 0 && (
            <section aria-label={ui.debateConstraints}>
              <h4>{ui.debateConstraints}</h4>
              <ul>
                {input.constraints.map((constraint, index) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: Users can repeat constraint text.
                  <li key={`${input.round}-constraint-${index}`}>
                    {constraint}
                  </li>
                ))}
              </ul>
            </section>
          )}
          {input.questions.length > 0 && (
            <section aria-label={ui.debateQuestions}>
              <h4>{ui.debateQuestions}</h4>
              <ul>
                {input.questions.map((question) => (
                  <li key={question.id}>
                    <p>{question.text}</p>
                    {question.answers.length > 0 && (
                      <ul
                        className="debate-answers"
                        aria-label={ui.debateAnswers}
                      >
                        {question.answers.map((answer, index) => (
                          // biome-ignore lint/suspicious/noArrayIndexKey: Members answer once per round and can repeat text.
                          <li key={`${question.id}-${index}`}>
                            <strong>{answer.author.name}</strong>: {answer.text}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </article>
  );
}

export function DebateDocument({ result }: { result: ProjectBoardResult }) {
  const debate = result.debate;
  if (!debate) {
    return (
      <section className="board-form debate-document">
        <output>{ui.ideasResultUnavailable}</output>
      </section>
    );
  }
  const disputeIds = new Set(debate.disputes);
  const disputed = debate.objections.filter((item) => disputeIds.has(item.id));
  const other = debate.objections.filter((item) => !disputeIds.has(item.id));
  return (
    <section
      className="board-form debate-document"
      aria-label={ui.debateResult}
    >
      <h2>{result.title ?? ui.debateResult}</h2>
      <p className="debate-meta">
        {ui.reviewRoundsUsed(debate.rounds)} ·{" "}
        {ui.debateStopReason(debate.stop_reason)}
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
      <section aria-label={ui.debateSurvivors}>
        <h3>{ui.debateSurvivors}</h3>
        <DebateIdeaList ideas={debate.survivors} />
      </section>
      <section aria-label={ui.debateWithdrawals}>
        <h3>{ui.debateWithdrawals}</h3>
        <DebateIdeaList ideas={debate.withdrawals} />
      </section>
      <section aria-label={ui.debateOpenDisputes}>
        <h3>{ui.debateOpenDisputes}</h3>
        <DebateObjectionList objections={disputed} />
      </section>
      {other.length > 0 && (
        <section aria-label={ui.debateOtherObjections}>
          <h3>{ui.debateOtherObjections}</h3>
          <DebateObjectionList objections={other} />
        </section>
      )}
      <section aria-label={ui.debateUserInput}>
        <h3>{ui.debateUserInput}</h3>
        {debate.user_input.length === 0 ? (
          <p>{ui.debateNone}</p>
        ) : (
          <ul className="debate-inputs">
            {debate.user_input.map((input) => (
              <li key={`${input.round}-${input.actor_id}`}>
                <DebateInputCard input={input} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
