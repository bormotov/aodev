import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import { Page } from "../../app/Page";
import { routeHref } from "../../app/routes";
import { ProblemNotice } from "../../components/ProblemNotice";
import { Button, EmptyState } from "../../components/ui";
import { text as ui } from "../../strings";
import type { ConnectionInfo } from "../connection/Connection";
import { PlanReviewCard } from "./PlanReviewCard";
import {
  appliedChangePlansOptions,
  changePlanDetailOptions,
  supportsConfigurationPlans,
  useChangePlanApi,
} from "./queries";

interface AuditProps {
  connection: ConnectionInfo;
  onUnauthorized: () => void;
}

export function AppliedChangePlans({ connection, onUnauthorized }: AuditProps) {
  const api = useChangePlanApi(connection, onUnauthorized);
  const plans = useInfiniteQuery(appliedChangePlansOptions(api, connection));
  const configuration = useInfiniteQuery(
    appliedChangePlansOptions(api, connection, true),
  );
  const records = [
    ...new Map(
      [
        ...(plans.data?.pages ?? []),
        ...(configuration.data?.pages ?? []),
      ].flatMap((page) =>
        page.items
          .filter((plan) => plan.status === "applied")
          .map((plan) => [plan.id, plan] as const),
      ),
    ).values(),
  ];

  return (
    <Page title={ui.appliedChangePlans}>
      {plans.isPending && <p>{ui.loadingChangePlans}</p>}
      {(plans.isError || configuration.isError) && (
        <ProblemNotice
          message={ui.loadChangePlansError}
          problem={
            plans.error instanceof ApiError ? plans.error.problem : undefined
          }
          onRetry={() =>
            void (configuration.isError
              ? configuration.refetch()
              : plans.isFetchNextPageError
                ? plans.fetchNextPage()
                : plans.refetch())
          }
        />
      )}
      {!plans.isPending &&
        (!supportsConfigurationPlans(connection) || !configuration.isPending) &&
        !plans.isError &&
        !configuration.isError &&
        !records.length && <EmptyState title={ui.noAppliedChangePlans} />}
      {records.length > 0 && (
        <ul className="applied-plan-list">
          {records.map((plan) => (
            <li key={plan.id}>
              <a href={routeHref({ name: "change-plan", planId: plan.id })}>
                {ui.changePlanAuditLink(plan.id)}
              </a>
              <span>{ui.changePlanProposer(plan.proposer_id)}</span>
              <time dateTime={plan.created_at} title={plan.created_at}>
                {new Date(plan.created_at).toLocaleString()}
              </time>
            </li>
          ))}
        </ul>
      )}
      {(plans.hasNextPage || configuration.hasNextPage) &&
        !plans.isFetchNextPageError &&
        !configuration.isFetchNextPageError && (
          <Button
            size="sm"
            disabled={plans.isFetching || configuration.isFetching}
            onClick={() => {
              if (plans.hasNextPage) void plans.fetchNextPage();
              if (configuration.hasNextPage) void configuration.fetchNextPage();
            }}
          >
            {ui.loadMore}
          </Button>
        )}
    </Page>
  );
}

export function AppliedChangePlan({
  connection,
  onUnauthorized,
  planId,
}: AuditProps & { planId: string }) {
  const api = useChangePlanApi(connection, onUnauthorized);
  const detail = useQuery(changePlanDetailOptions(api, connection, planId));
  const notFound =
    detail.error instanceof ApiError && detail.error.status === 404;
  const plan = detail.data;

  return (
    <Page
      title={ui.appliedChangePlan}
      focusKey={planId}
      breadcrumbs={[
        {
          label: ui.appliedChangePlans,
          href: routeHref({ name: "change-plans" }),
        },
        { label: planId },
      ]}
    >
      {detail.isPending ? (
        <p>{ui.loadingChangePlans}</p>
      ) : notFound || (!detail.isError && plan?.status !== "applied") ? (
        <p>{ui.appliedChangePlanNotFound}</p>
      ) : detail.isError ? (
        <ProblemNotice
          message={ui.loadChangePlanDetailError}
          problem={
            detail.error instanceof ApiError ? detail.error.problem : undefined
          }
          onRetry={() => void detail.refetch()}
        />
      ) : (
        plan && (
          <PlanReviewCard
            plan={plan}
            detail={plan}
            proposerLabel={plan.proposer_id}
            headingLevel={2}
          />
        )
      )}
    </Page>
  );
}
