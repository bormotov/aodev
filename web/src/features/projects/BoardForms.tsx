import { Plus, Save, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import type { components } from "../../api/schema";
import { ActionButton, FormActions } from "../../components/actions";
import { text as ui } from "../../strings";

export function CreateCardForm({
  pending,
  taskTypes = false,
  ideasEnabled = false,
  reviewEnabled = false,
  debateEnabled = false,
  cancel,
  save,
}: {
  pending: boolean;
  ideasEnabled?: boolean;
  reviewEnabled?: boolean;
  debateEnabled?: boolean;
  taskTypes?: boolean;
  cancel: () => void;
  save: (body: components["schemas"]["ProjectBoardCardCreate"]) => void;
}) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [taskType, setTaskType] =
    useState<components["schemas"]["ProjectBoardTaskType"]>("task");
  const attempt = useRef<{
    title: string;
    description: string | null;
    creation_id: string;
  } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);
  const headingId = useId();
  return (
    <form
      className="board-form board-create-form"
      aria-labelledby={headingId}
      onSubmit={(event) => {
        event.preventDefault();
        const nextTitle = title.trim();
        const nextDescription = description.trim() ? description : null;
        if (!nextTitle || pending) return;
        if (
          attempt.current?.title !== nextTitle ||
          attempt.current.description !== nextDescription
        ) {
          const bytes = crypto.getRandomValues(new Uint8Array(16));
          attempt.current = {
            title: nextTitle,
            description: nextDescription,
            creation_id: Array.from(bytes, (byte) =>
              byte.toString(16).padStart(2, "0"),
            ).join(""),
          };
        }
        save(
          taskTypes
            ? { ...attempt.current, task_type: taskType }
            : attempt.current,
        );
      }}
    >
      <h2 id={headingId}>{ui.newBoardCard}</h2>
      <label>
        {ui.boardCardTitle}
        <input
          ref={input}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          disabled={pending}
          required
        />
      </label>
      <label>
        {ui.boardCardDescription}
        <textarea
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          disabled={pending}
          rows={3}
        />
      </label>
      {taskTypes && (
        <label>
          {ui.boardCardType}
          <select
            value={taskType}
            onChange={(event) =>
              setTaskType(event.target.value as typeof taskType)
            }
            disabled={pending}
          >
            {[
              "task",
              "bug",
              "feature",
              "improvement",
              ...(ideasEnabled ? ["ideas"] : []),
              ...(reviewEnabled ? ["review"] : []),
              ...(debateEnabled ? ["debate"] : []),
            ].map((type) => (
              <option key={type} value={type}>
                {ui.boardTaskType(type)}
              </option>
            ))}
          </select>
        </label>
      )}
      <FormActions
        optOut={
          <ActionButton
            icon={<X size={16} />}
            onClick={cancel}
            disabled={pending}
          >
            {ui.cancel}
          </ActionButton>
        }
      >
        <ActionButton
          icon={<Plus size={16} />}
          type="submit"
          variant="primary"
          disabled={!title.trim() || pending}
        >
          {ui.addBoardCard}
        </ActionButton>
      </FormActions>
    </form>
  );
}

export function RenameColumnForm({
  initial,
  pending,
  cancel,
  save,
}: {
  initial: string;
  pending: boolean;
  cancel: () => void;
  save: (label: string) => void;
}) {
  const [label, setLabel] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);
  const changed = label.trim() && label.trim() !== initial;
  return (
    <form
      className="board-form"
      onSubmit={(event) => {
        event.preventDefault();
        if (changed && !pending) save(label.trim());
      }}
    >
      <label>
        {ui.boardColumnLabel}
        <input
          ref={input}
          value={label}
          onChange={(event) => setLabel(event.target.value)}
          disabled={pending}
          required
        />
      </label>
      <FormActions
        optOut={
          <ActionButton
            icon={<X size={16} />}
            size="sm"
            onClick={cancel}
            disabled={pending}
          >
            {ui.cancel}
          </ActionButton>
        }
      >
        <ActionButton
          icon={<Save size={16} />}
          type="submit"
          size="sm"
          variant="primary"
          disabled={!changed || pending}
        >
          {ui.save}
        </ActionButton>
      </FormActions>
    </form>
  );
}
