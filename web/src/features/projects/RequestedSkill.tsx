import { text as ui } from "../../strings";

export function RequestedSkill({
  skillName,
  skillRef,
}: {
  skillName?: string;
  skillRef?: string;
}) {
  if (!skillName && !skillRef) return null;
  const label = skillName ?? skillRef ?? "";
  if (!skillName || !skillRef) {
    return (
      <span className="board-requested-skill">
        {ui.boardRequestedSkill}: <strong>{label}</strong>
      </span>
    );
  }
  return (
    <details className="board-requested-skill">
      <summary>
        {ui.boardRequestedSkill}: <strong>{skillName}</strong>
      </summary>
      <code>{skillRef}</code>
    </details>
  );
}
