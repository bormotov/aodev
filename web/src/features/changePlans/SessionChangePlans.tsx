import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import { type Ref, useEffect, useRef, useState } from "react";
import type { createApi } from "../../api/client";
import { ActionButton, FormActions } from "../../components/actions";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { PlanReviewCard } from "./PlanReviewCard";
import {
  type ChangePlan,
  type ChangePlanDetail,
  changePlanDetailOptions,
  changePlanKeys,
  changePlanScope,
  readChangePlan,
  refreshChangePlanQueries,
  reviewedStatus,
  sessionPlanHistoryOptions,
  supportsConfigurationPlans,
} from "./queries";
import { useSessionPlanEvents } from "./useSessionPlanEvents";

type Api = ReturnType<typeof createApi>;

function PlanEntry({
  api,
  connection,
  plan,
  proposerLabel,
}: {
  api: Api;
  connection: ConnectionInfo;
  plan: ChangePlan;
  proposerLabel: string;
}) {
  const configuration = plan.family === "configuration";
  const options = changePlanDetailOptions(
    api,
    connection,
    plan.id,
    configuration,
  );
  const detail = useQuery(options);
  const cache = useQueryClient();
  const inFlight = useRef<AbortController | null>(null);
  const [deciding, setDeciding] = useState(false);
  const [needsRead, setNeedsRead] = useState(false);
  const [unconfirmed, setUnconfirmed] = useState(false);
  useEffect(() => () => inFlight.current?.abort(), []);

  const status = reviewedStatus(plan, detail.data);
  const mayDecide =
    detail.isSuccess &&
    !needsRead &&
    detail.data.id === plan.id &&
    detail.data.session_id === plan.session_id &&
    detail.data.status === status;
  const mayApply =
    mayDecide &&
    (status === "pending_review" ||
      (status === "applying" && Boolean(detail.data?.approver_id)));
  const mayDecline = mayDecide && status === "pending_review";

  async function decide(action: "apply" | "decline" | "refresh") {
    if (
      inFlight.current ||
      (action === "apply" && !mayApply) ||
      (action === "decline" && !mayDecline)
    )
      return;
    const controller = new AbortController();
    inFlight.current = controller;
    setDeciding(true);
    setUnconfirmed(false);
    try {
      let decided: ChangePlanDetail | undefined;
      if (action !== "refresh") {
        try {
          const result = await api.POST(
            configuration
              ? action === "apply"
                ? "/configuration-plans/{plan_id}/apply"
                : "/configuration-plans/{plan_id}/decline"
              : action === "apply"
                ? "/change-plans/{plan_id}/apply"
                : "/change-plans/{plan_id}/decline",
            {
              params: { path: { plan_id: plan.id } },
              signal: controller.signal,
            },
          );
          decided = result.data;
        } catch {
          // The server may have committed a decision before losing the response.
        }
      }
      if (controller.signal.aborted) return;
      const fresh =
        decided ??
        (await readChangePlan(api, plan.id, controller.signal, configuration));
      await cache.cancelQueries({ queryKey: options.queryKey, exact: true });
      if (controller.signal.aborted) return;
      cache.setQueryData(options.queryKey, (cached) =>
        reviewedStatus(cached ?? fresh, fresh) === fresh.status
          ? fresh
          : cached,
      );
      setNeedsRead(false);
      setUnconfirmed(
        !decided &&
          action !== "refresh" &&
          (fresh.status === "pending_review" || fresh.status === "applying"),
      );
    } catch {
      if (!controller.signal.aborted) setNeedsRead(true);
    } finally {
      inFlight.current = null;
      if (!controller.signal.aborted) {
        setDeciding(false);
        const scope = changePlanScope(connection);
        void refreshChangePlanQueries(
          cache,
          [
            changePlanKeys.pending(scope),
            changePlanKeys.applied(scope),
            changePlanKeys.history(scope, plan.session_id),
          ],
          controller.signal,
        );
      }
    }
  }
  return (
    <li>
      <PlanReviewCard
        plan={plan}
        detail={detail.data}
        proposerLabel={proposerLabel}
      >
        {(detail.isError || needsRead) && (
          <p role="alert">
            {ui.loadChangePlanDetailError}{" "}
            <Button
              size="sm"
              disabled={deciding}
              onClick={() => void decide("refresh")}
            >
              {ui.retry}
            </Button>
          </p>
        )}
        {unconfirmed && !detail.isError && (mayApply || mayDecline) && (
          <output>{ui.changePlanDecisionError}</output>
        )}
        {deciding && <output>{ui.changePlanSubmitting}</output>}
        {(mayApply || mayDecline) && (
          <div aria-busy={deciding}>
            <FormActions
              optOut={
                mayDecline && (
                  <ActionButton
                    icon={<X size={16} />}
                    size="sm"
                    disabled={deciding}
                    onClick={() => void decide("decline")}
                  >
                    {ui.changePlanDecline}
                  </ActionButton>
                )
              }
            >
              {mayApply && (
                <ActionButton
                  icon={<Check size={16} />}
                  variant="primary"
                  size="sm"
                  disabled={deciding}
                  onClick={() => void decide("apply")}
                >
                  {status === "applying"
                    ? ui.changePlanResume
                    : ui.changePlanApply}
                </ActionButton>
              )}
            </FormActions>
          </div>
        )}
      </PlanReviewCard>
    </li>
  );
}

export function SessionChangePlans({
  api,
  connection,
  sessionId,
  pending,
  participantLabels,
  onUnauthorized,
  sectionRef,
}: {
  api: Api;
  connection: ConnectionInfo;
  sessionId: string;
  pending: readonly ChangePlan[] | undefined;
  participantLabels: ReadonlyMap<string, string | undefined>;
  onUnauthorized: () => void;
  sectionRef: Ref<HTMLElement>;
}) {
  const events = useSessionPlanEvents(connection, sessionId, onUnauthorized);
  const historyOptions = sessionPlanHistoryOptions(api, connection, sessionId);
  const history = useInfiniteQuery({
    ...historyOptions,
    enabled: historyOptions.enabled && events.ready,
  });
  const configOptions = sessionPlanHistoryOptions(
    api,
    connection,
    sessionId,
    true,
  );
  const configHistory = useInfiniteQuery({
    ...configOptions,
    enabled: supportsConfigurationPlans(connection) && events.ready,
  });
  const [seenPending, setSeenPending] = useState<
    ReadonlyMap<string, ChangePlan>
  >(() => new Map());
  useEffect(() => {
    if (!pending?.length) return;
    setSeenPending((seen) => {
      const additions = pending.filter(
        (plan) => plan.session_id === sessionId && !seen.has(plan.id),
      );
      if (!additions.length) return seen;
      return new Map([
        ...seen,
        ...additions.map((plan) => [plan.id, plan] as const),
      ]);
    });
  }, [pending, sessionId]);
  const byId = new Map(seenPending);
  for (const plan of pending ?? []) {
    if (plan.session_id === sessionId) byId.set(plan.id, plan);
  }
  for (const page of history.data?.pages ?? []) {
    for (const plan of page.items) byId.set(plan.id, plan);
  }
  for (const page of configHistory.data?.pages ?? []) {
    for (const plan of page.items) byId.set(plan.id, plan);
  }
  const plans = [...byId.values()].sort(
    (a, b) =>
      Date.parse(a.created_at) - Date.parse(b.created_at) ||
      a.id.localeCompare(b.id),
  );
  if (
    !plans.length &&
    !history.isError &&
    !configHistory.isError &&
    !events.streamError
  ) {
    return null;
  }

  return (
    <section ref={sectionRef} tabIndex={-1} aria-label={ui.changePlans}>
      <h2>{ui.changePlans}</h2>
      {!events.ready && <p>{ui.loadingChangePlans}</p>}
      {events.streamError && (
        <p role="alert">
          {ui.changePlanEventsError}{" "}
          <Button size="sm" onClick={events.retryStream}>
            {ui.retry}
          </Button>
        </p>
      )}
      {(history.isError || configHistory.isError) && (
        <p role="alert">
          {ui.loadChangePlansError}{" "}
          <Button
            size="sm"
            onClick={() =>
              void (configHistory.isError
                ? configHistory.refetch()
                : history.isFetchNextPageError
                  ? history.fetchNextPage()
                  : history.refetch())
            }
          >
            {ui.retry}
          </Button>
        </p>
      )}
      {events.ready && plans.length > 0 && (
        <ul className="plan-cards">
          {plans.map((plan) => (
            <PlanEntry
              key={plan.id}
              api={api}
              connection={connection}
              plan={plan}
              proposerLabel={
                participantLabels.get(plan.proposer_id) || plan.proposer_id
              }
            />
          ))}
        </ul>
      )}
      {(history.hasNextPage || configHistory.hasNextPage) &&
        !history.isFetchNextPageError &&
        !configHistory.isFetchNextPageError && (
          <Button
            size="sm"
            disabled={history.isFetching || configHistory.isFetching}
            onClick={() => {
              if (history.hasNextPage) void history.fetchNextPage();
              if (configHistory.hasNextPage) void configHistory.fetchNextPage();
            }}
          >
            {ui.loadOlderChangePlans}
          </Button>
        )}
    </section>
  );
}
