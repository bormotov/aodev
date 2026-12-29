import type { components } from "../../api/schema";
import type { MaterialSymbolName } from "../../components/MaterialSymbol";
import { text as ui } from "../../strings";

export type BoardCard = components["schemas"]["ProjectBoardCard"];
export type BoardSnapshot = components["schemas"]["ProjectBoard"];
export type BoardTaskType = components["schemas"]["ProjectBoardTaskType"];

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
  };
}
