import type { Problem } from "../../api/client";
import type { components } from "../../api/schema";
import type { MaterialSymbolName } from "../../components/MaterialSymbol";
import { text as ui } from "../../strings";

export type BoardCard = components["schemas"]["ProjectBoardCard"];
export type BoardSnapshot = components["schemas"]["ProjectBoard"];
export type BoardTaskType = components["schemas"]["ProjectBoardTaskType"];
export type BoardWorker = components["schemas"]["ProjectBoardWorker"];
export type BoardWorkerOrigin = BoardWorker["origin"];
export type BoardCardResult = components["schemas"]["ProjectBoardCardResult"];
export type BoardResultPreview = components["schemas"]["BoardResultPreview"];
export type BoardOutputPreview = components["schemas"]["BoardOutputPreview"];
export type BoardArtifact = components["schemas"]["TaskArtifactReference"];
export type BoardRelation = components["schemas"]["BoardRelationProjection"];
export type BoardCardReference = components["schemas"]["BoardCardReference"];
export type BoardRelationDirection = BoardRelation["direction"];

export const boardTypeSymbols: Record<BoardTaskType, MaterialSymbolName> = {
  task: "task_alt",
  bug: "bug_report",
  feature: "extension",
  improvement: "trending_up",
  ideas: "lightbulb",
  review: "rate_review",
  debate: "forum",
};

export const boardActions = {
  take: { label: ui.takeBoardCard, icon: "pan_tool_alt" },
  finish: { label: ui.finishBoardCard, icon: "check_circle" },
} as const;

export function boardWorkerOriginLabel(origin: BoardWorkerOrigin): string {
  switch (origin) {
    case "take":
      return ui.boardWorkerOriginTake;
    case "agent_take":
      return ui.boardWorkerOriginAgentTake;
    case "take_into_chat":
      return ui.boardWorkerOriginTakeIntoChat;
    case "run":
      return ui.boardWorkerOriginRun;
  }
}

export function boardActorLabel(author: { kind: string; id: string }): string {
  return ui.boardWorkerActor(author.kind, author.id);
}

export function boardWorkerIdentity(worker: BoardWorker): string {
  if (worker.roster?.length)
    return ui.boardWorkerRoster(worker.roster.map((member) => member.name));
  return worker.actor ? boardActorLabel(worker.actor) : "";
}

export function boardWorkerInitiator(worker: BoardWorker): string | undefined {
  const { actor, roster } = worker;
  if (!actor || !roster?.length) return;
  if (
    actor.kind === "agent" &&
    roster.length === 1 &&
    roster[0].agent_id === actor.id
  )
    return;
  return boardActorLabel(actor);
}

export function boardWorkerTime(startedAt: string): string {
  return new Date(startedAt).toLocaleString();
}

export function boardWorkerTargets(workers: readonly BoardWorker[]) {
  const labels = workers.map((worker) =>
    [
      boardWorkerIdentity(worker),
      boardWorkerOriginLabel(worker.origin),
      boardWorkerTime(worker.started_at),
    ].join(" · "),
  );
  return workers.map((worker, index) => {
    const base = labels[index];
    const peers = workers.filter(
      (_, other) => other !== index && labels[other] === base,
    );
    if (!peers.length) return { worker, label: base };
    let prefix = worker.id.slice(0, 8);
    while (
      prefix.length < worker.id.length &&
      peers.some((peer) => peer.id.startsWith(prefix))
    )
      prefix = worker.id.slice(0, prefix.length + 1);
    return { worker, label: `${base} · ${ui.boardWorkerReference(prefix)}` };
  });
}

export function boardEligibleWorkers(card: Pick<BoardCard, "active_workers">) {
  return (card.active_workers ?? []).filter(
    (worker) => !worker.scenario_controlled,
  );
}

export function boardCardStalled(
  card: Pick<BoardCard, "active_workers">,
  columnRole: string | undefined,
): boolean {
  return (
    columnRole === "in_progress" &&
    card.active_workers !== undefined &&
    card.active_workers.length === 0
  );
}

export function boardWorkflowRetiredMessage(
  problem: Problem | undefined,
): string | undefined {
  return problem?.code === "board_workflow_version_retired"
    ? ui.boardWorkflowRetired(problem.detail)
    : undefined;
}

export function boardBlockers(
  card: Pick<BoardCard, "blockers">,
): BoardCardReference[] {
  return card.blockers ?? [];
}

export function boardIsBlocked(card: Pick<BoardCard, "blockers">): boolean {
  return boardBlockers(card).length > 0;
}

/** Stable partition: unblocked cards first, keeping the server order inside each group. */
export function boardPartition<T extends { blockers?: BoardCardReference[] }>(
  cards: readonly T[],
): T[] {
  return [
    ...cards.filter((card) => !card.blockers?.length),
    ...cards.filter((card) => !!card.blockers?.length),
  ];
}

export const boardRelationOrder: BoardRelationDirection[] = [
  "derived_from",
  "produced",
  "related_to",
  "depends_on",
  "blocks",
];

export function boardRelationGroups(relations: readonly BoardRelation[]) {
  return boardRelationOrder
    .map(
      (direction) =>
        [
          direction,
          relations.filter((relation) => relation.direction === direction),
        ] as const,
    )
    .filter(([, items]) => items.length > 0);
}

export function boardRelationLabel(direction: BoardRelationDirection): string {
  return ui.boardRelationDirections[direction];
}

export function boardCapabilities(capabilities: readonly string[]) {
  const runs = capabilities.includes("project-board-runs");
  const ideas = runs && capabilities.includes("scenario-runs-ideas");
  const review = runs && capabilities.includes("scenario-runs-review");
  const debate = runs && capabilities.includes("scenario-runs-debate");
  const types: BoardTaskType[] = ["task", "bug", "feature", "improvement"];
  if (ideas) types.push("ideas");
  if (review) types.push("review");
  if (debate) types.push("debate");
  return {
    runs,
    ideas,
    review,
    debate,
    types,
    results: ideas || review || debate,
    summaries: runs && capabilities.includes("project-board-session-summaries"),
    taskSessionLinks: capabilities.includes("task-session-links"),
    taskResultHistory: capabilities.includes("task-result-history"),
    taskRunSkill: capabilities.includes("task-run-skill"),
    relations: capabilities.includes("task-relations"),
    artifacts: capabilities.includes("task-artifact-references"),
  };
}
