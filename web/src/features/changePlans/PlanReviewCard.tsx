import { type ReactNode, useId } from "react";
import type { components } from "../../api/schema";
import { Badge, Card, type KeyValue, KeyValueList } from "../../components/ui";
import { text as ui } from "../../strings";
import {
  type ChangePlan,
  type ChangePlanDetail,
  reviewedStatus,
} from "./queries";

type Item = components["schemas"]["ChangePlanProposedItem"];
type Preview = components["schemas"]["ChangePlanConflictPreviewItem"];
type Outcome = components["schemas"]["ChangePlanItemOutcome"];
type Reference =
  | components["schemas"]["ChangePlanItemReference"]
  | components["schemas"]["ChangePlanExistingReference"]
  | components["schemas"]["ChangePlanQualifiedSkillReference"];

const statusLabels: Record<ChangePlan["status"], string> = {
  pending_review: ui.changePlanPending,
  applying: ui.changePlanApplying,
  applied: ui.changePlanApplied,
  declined: ui.changePlanDeclined,
};

const kindLabels: Record<Item["kind"], string> = {
  workspace: ui.changePlanWorkspace,
  project: ui.project,
  agent: ui.agent,
  skill: ui.changePlanSkill,
};

const outcomeLabels: Record<
  Outcome["state"],
  [string, "success" | "warning" | "danger"]
> = {
  created: [ui.changePlanCreated, "success"],
  conflict: [ui.changePlanConflict, "warning"],
  skipped_dependency: [ui.changePlanSkippedDependency, "warning"],
  failed: [ui.changePlanFailed, "danger"],
};

function Dependencies({
  keys,
  reference,
}: {
  keys: readonly string[];
  reference: (ref: Reference) => ReactNode;
}) {
  return (
    <>
      {ui.changePlanDependencyLabel}{" "}
      {keys.map((key, index) => (
        <span key={key}>
          {index > 0 && ", "}
          {reference({ kind: "item", key })}
        </span>
      ))}
    </>
  );
}

function ItemOutcome({
  item,
  reference,
}: {
  item: Outcome;
  reference: (ref: Reference) => ReactNode;
}) {
  const [label, tone] = outcomeLabels[item.state] ?? [item.state, undefined];
  const reason = item.reason;
  const reasons: Record<string, string> = ui.changePlanReasons;
  return (
    <>
      <p>
        <Badge tone={tone}>{label}</Badge>{" "}
        {reason && (Object.hasOwn(reasons, reason) ? reasons[reason] : reason)}
        {item.missing_dependencies?.length ? (
          <Dependencies
            keys={item.missing_dependencies}
            reference={reference}
          />
        ) : null}
      </p>
      {item.resource_id && (
        <p>
          {ui.changePlanResourceId} · <code>{item.resource_id}</code>
        </p>
      )}
      {item.residual_directory && (
        <p>
          {ui.changePlanResidualDirectory} ·{" "}
          <code>{item.residual_directory}</code>
        </p>
      )}
    </>
  );
}

function LiteralDisclosure({ label, text }: { label: string; text: string }) {
  return (
    <details>
      <summary>{label}</summary>
      <pre className="plan-literal">{text}</pre>
    </details>
  );
}

function PreviewStatus({
  preview,
  reference,
}: {
  preview: Preview;
  reference: (ref: Reference) => ReactNode;
}) {
  switch (preview.state) {
    case "conflict":
      return (
        <p>
          <Badge tone="warning">{ui.changePlanExpectedSkip}</Badge>{" "}
          {preview.reason && ui.changePlanReasons[preview.reason]}
        </p>
      );
    case "skipped_dependency":
      return (
        <p>
          <Badge tone="warning">{ui.changePlanExpectedSkip}</Badge>{" "}
          <Dependencies
            keys={preview.missing_dependencies ?? []}
            reference={reference}
          />
        </p>
      );
    case "unavailable":
      return (
        <p className="plan-review-note">{ui.changePlanCheckUnavailable}</p>
      );
    case "no_conflict_detected":
      return <p className="plan-review-note">{ui.changePlanNoConflict}</p>;
  }
}

function ItemFields({
  item,
  reference,
}: {
  item: Item;
  reference: (ref: Reference) => ReactNode;
}) {
  const fields: KeyValue[] = [];
  if (item.kind === "project" || item.kind === "agent") {
    fields.push({
      label: ui.changePlanWorkspace,
      value: item.workspace ? reference(item.workspace) : ui.changePlanGlobal,
    });
  }
  if (item.kind === "workspace" || item.kind === "project") {
    fields.push({
      label: ui.changePlanDirectory,
      value: item.directory ?? ui.changePlanNoDirectory,
    });
  }
  if (item.kind === "agent") {
    fields.push(
      { label: ui.backend, value: item.backend_id },
      {
        label: ui.changePlanModel,
        value: item.model ?? ui.backendDefaultModel,
      },
      {
        label: ui.skills,
        value: item.skills.length ? (
          <ul className="plan-skill-links">
            {item.skills.map((link, index) => (
              <li key={JSON.stringify([link, index])}>{reference(link)}</li>
            ))}
          </ul>
        ) : (
          ui.changePlanNoSkills
        ),
      },
    );
  }
  if (item.kind === "skill") {
    fields.push({ label: ui.changePlanScope, value: ui.changePlanGlobal });
    if (item.description)
      fields.push({ label: ui.changePlanDescription, value: item.description });
  }
  return (
    <>
      <KeyValueList items={fields} className="plan-fields" />
      {item.kind === "agent" && item.system_prompt && (
        <LiteralDisclosure label={ui.systemPrompt} text={item.system_prompt} />
      )}
      {item.kind === "skill" && (
        <LiteralDisclosure label={ui.changePlanSkillBody} text={item.body} />
      )}
    </>
  );
}

export function PlanReviewCard({
  plan,
  detail,
  proposerLabel,
  headingLevel = 3,
  children,
}: {
  plan: ChangePlan;
  detail?: ChangePlanDetail;
  proposerLabel: string;
  headingLevel?: 2 | 3;
  children?: ReactNode;
}) {
  const headingId = useId();
  const Heading = headingLevel === 2 ? "h2" : "h3";
  const ItemHeading = headingLevel === 2 ? "h3" : "h4";
  const status = reviewedStatus(plan, detail);
  const configuration = detail && "review" in detail ? detail : undefined;
  const legacy = detail && !("review" in detail) ? detail : undefined;
  const items = legacy?.proposed_items;
  const outcomes = status === "applied" ? (legacy?.items ?? []) : [];
  const created = outcomes.filter((item) => item.state === "created").length;
  const outcomeByKey = new Map(outcomes.map((item) => [item.key, item]));
  const itemByKey = new Map(items?.map((item) => [item.key, item]));
  const previewByKey = new Map(
    legacy?.conflict_preview?.map((preview) => [preview.key, preview]),
  );
  const idFor = (key: string) => `${headingId}-${key}`;
  const reference = (ref: Reference) => {
    if (ref.kind === "existing") return ui.changePlanExistingRef(ref.id);
    if (ref.kind === "qualified") return ui.changePlanQualifiedRef(ref.path);
    const item = itemByKey.get(ref.key);
    if (!item) return ref.key;
    return (
      <button
        title={ui.changePlanNewRef(item.name)}
        type="button"
        className="plan-reference"
        onClick={() => document.getElementById(idFor(ref.key))?.focus()}
      >
        {ui.changePlanNewRef(item.name)}
      </button>
    );
  };

  return (
    <Card className="plan-review-card" aria-labelledby={headingId}>
      <Heading id={headingId}>
        {ui.changePlanProposer(proposerLabel)} · {statusLabels[status]}
      </Heading>
      {detail?.approver_id && (
        <KeyValueList
          className="plan-fields"
          items={[
            {
              label: ui.changePlanApprovedBy,
              value: <code>{detail.approver_id}</code>,
            },
            ...(detail.approved_at
              ? [
                  {
                    label: ui.changePlanApprovedAt,
                    value: (
                      <time
                        dateTime={detail.approved_at}
                        title={detail.approved_at}
                      >
                        {new Date(detail.approved_at).toLocaleString()}
                      </time>
                    ),
                  },
                ]
              : []),
          ]}
        />
      )}
      {status === "pending_review" &&
      (legacy?.conflict_preview?.length ||
        configuration?.conflict_preview?.length) ? (
        <p className="plan-review-note">{ui.changePlanAdvisory}</p>
      ) : null}
      {configuration && (
        <ol className="plan-items">
          {configuration.review.map((item) => {
            const preview = configuration.conflict_preview?.find(
              (p) => p.key === item.key,
            );
            const outcome = configuration.items?.find(
              (p) => p.key === item.key,
            );
            return (
              <li key={item.key}>
                <ItemHeading>
                  {item.operation.kind} · {item.operation.operation} ·{" "}
                  {item.key}
                </ItemHeading>
                {preview && (
                  <p className="plan-review-note">
                    {preview.state} {preview.reason}
                  </p>
                )}
                {item.restart_required && <p>{ui.changePlanRestart}</p>}
                {item.changes.map((change) => (
                  <div key={JSON.stringify(change.path)}>
                    <strong>{change.path.join(" / ")}</strong>
                    <pre className="plan-literal">
                      {JSON.stringify(change.before, null, 2)} →{" "}
                      {JSON.stringify(change.after, null, 2)}
                    </pre>
                  </div>
                ))}
                {item.affected_resources.map((resource) => (
                  <details key={`${resource.kind}:${resource.id}`}>
                    <summary>
                      {resource.kind} · {resource.id}
                      {resource.pinned_exception
                        ? ` · ${ui.changePlanPinned}`
                        : ""}
                    </summary>
                    <pre className="plan-literal">
                      {JSON.stringify(resource.changes, null, 2)}
                    </pre>
                  </details>
                ))}
                {item.dependencies.length > 0 && (
                  <p>
                    {ui.changePlanDependencyLabel}{" "}
                    {item.dependencies.join(", ")}
                  </p>
                )}
                {outcome && (
                  <p>
                    <Badge
                      tone={
                        outcome.state === "created" ||
                        outcome.state === "updated"
                          ? "success"
                          : "warning"
                      }
                    >
                      {outcome.state}
                    </Badge>{" "}
                    {outcome.reason} {outcome.dependency_keys?.join(", ")}
                  </p>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {outcomes.length > 0 && created < outcomes.length && (
        <p>{created > 0 ? ui.changePlanMixed : ui.changePlanNoneCreated}</p>
      )}
      {items?.length ? (
        <ol className="plan-items">
          {items.map((item) => {
            const outcome = outcomeByKey.get(item.key);
            const preview =
              status === "pending_review"
                ? previewByKey.get(item.key)
                : undefined;
            return (
              <li key={item.key}>
                <ItemHeading id={idFor(item.key)} tabIndex={-1}>
                  {kindLabels[item.kind]} · {item.name}
                </ItemHeading>
                {preview && (
                  <PreviewStatus preview={preview} reference={reference} />
                )}
                <ItemFields item={item} reference={reference} />
                {outcome && (
                  <ItemOutcome item={outcome} reference={reference} />
                )}
              </li>
            );
          })}
        </ol>
      ) : legacy?.summary ? (
        <LiteralDisclosure
          label={ui.changePlanProposal}
          text={legacy.summary}
        />
      ) : null}
      {outcomes.some((item) => !itemByKey.has(item.key)) && (
        <ol className="plan-items">
          {outcomes
            .filter((item) => !itemByKey.has(item.key))
            .map((item) => (
              <li key={item.key}>
                <ItemHeading>
                  {kindLabels[item.kind]} · {item.key}
                </ItemHeading>
                <ItemOutcome item={item} reference={reference} />
              </li>
            ))}
        </ol>
      )}
      {children}
    </Card>
  );
}
