import add from "../assets/material-symbols/add.svg?raw";
import bug_report from "../assets/material-symbols/bug_report.svg?raw";
import check_circle from "../assets/material-symbols/check_circle.svg?raw";
import content_copy from "../assets/material-symbols/content_copy.svg?raw";
import description from "../assets/material-symbols/description.svg?raw";
import edit from "../assets/material-symbols/edit.svg?raw";
import expand_less from "../assets/material-symbols/expand_less.svg?raw";
import expand_more from "../assets/material-symbols/expand_more.svg?raw";
import extension from "../assets/material-symbols/extension.svg?raw";
import forum from "../assets/material-symbols/forum.svg?raw";
import lightbulb from "../assets/material-symbols/lightbulb.svg?raw";
import more_horiz from "../assets/material-symbols/more_horiz.svg?raw";
import open_in_new from "../assets/material-symbols/open_in_new.svg?raw";
import pan_tool_alt from "../assets/material-symbols/pan_tool_alt.svg?raw";
import play_arrow from "../assets/material-symbols/play_arrow.svg?raw";
import rate_review from "../assets/material-symbols/rate_review.svg?raw";
import task_alt from "../assets/material-symbols/task_alt.svg?raw";
import trending_up from "../assets/material-symbols/trending_up.svg?raw";

const symbols = {
  add,
  bug_report,
  check_circle,
  content_copy,
  description,
  edit,
  expand_less,
  expand_more,
  extension,
  forum,
  lightbulb,
  more_horiz,
  open_in_new,
  pan_tool_alt,
  pan_tool_alt_left: pan_tool_alt,
  play_arrow,
  rate_review,
  task_alt,
  trending_up,
};

export type MaterialSymbolName = keyof typeof symbols;

export function MaterialSymbol({
  name,
  size = 18,
}: {
  name: MaterialSymbolName;
  size?: number;
}) {
  const path = symbols[name].match(/<path d="([^"]+)"/)?.[1];
  if (!path) throw new Error(`Missing SVG path for Material Symbol: ${name}`);
  const rotatedLeft = name === "pan_tool_alt_left";

  return (
    <svg
      aria-hidden="true"
      className="material-symbol"
      width={size}
      height={size}
      viewBox="0 -960 960 960"
      fill="currentColor"
    >
      <path
        d={path}
        transform={rotatedLeft ? "rotate(-90 480 -480)" : undefined}
      />
    </svg>
  );
}
