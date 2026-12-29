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
  const parts: string[] = [];
  if (worker.actor) parts.push(boardActorLabel(worker.actor));
  if (worker.roster?.length)
    parts.push(
      ui.boardWorkerRoster(worker.roster.map((member) => member.name)),
    );
  return parts.join(" · ");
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
  };
}
