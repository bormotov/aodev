import type { MaterialSymbolName } from "../../components/MaterialSymbol";

const actionSymbols: Record<string, MaterialSymbolName> = {
  propose: "add",
  explore: "explore",
  continue: "arrow_forward",
  apply: "play_arrow",
  archive: "archive",
};

/** Central Material Symbols map for OpenSpec commands and controls. */
export const OPENSPEC_SYMBOLS = {
  back: "arrow_back",
  refresh: "refresh",
  copyLink: "content_copy",
  actions: actionSymbols,
} as const satisfies {
  back: MaterialSymbolName;
  refresh: MaterialSymbolName;
  copyLink: MaterialSymbolName;
  actions: Record<string, MaterialSymbolName>;
};

export function openspecActionSymbol(actionId: string): MaterialSymbolName {
  return actionSymbols[actionId] ?? "play_arrow";
}
