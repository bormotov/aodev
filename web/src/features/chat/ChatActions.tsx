import { Tooltip, TooltipProvider } from "../../components/overlays";
import { Button } from "../../components/ui";
import { text as ui } from "../../strings";

export function ChatSubmissionActions({
  label,
  type = "button",
  onSubmit,
  branch,
  disabled,
  busy,
}: {
  label: string;
  type?: "button" | "submit";
  onSubmit?: () => void;
  branch?: { label: string; onSubmit: () => void };
  disabled?: boolean;
  busy?: boolean;
}) {
  return (
    <TooltipProvider>
      <Tooltip text={label}>
        <Button
          type={type}
          variant="primary"
          className="chat-action-icon"
          onClick={onSubmit}
          disabled={disabled}
          aria-busy={busy}
          aria-label={label}
          title={label}
        >
          {/* Google Material Symbols: North (Outlined, Apache-2.0). */}
          <svg
            width="24"
            height="24"
            viewBox="0 -960 960 960"
            fill="currentColor"
            aria-hidden="true"
          >
            <path d="M440-80v-647L256-544l-56-56 280-280 280 280-56 57-184-184v647h-80Z" />
          </svg>
        </Button>
      </Tooltip>
      {branch && (
        <Tooltip text={branch.label}>
          <Button
            className="chat-action-icon"
            onClick={branch.onSubmit}
            disabled={disabled}
            aria-label={branch.label}
            title={branch.label}
          >
            {/* Google Material Symbols: Fork Right (Outlined, Apache-2.0). */}
            <svg
              width="26"
              height="26"
              viewBox="0 -960 960 960"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d="M360-120v-567l-64 63-56-56 160-160 160 160-56 57-64-64v261q35-31 79-44.5t88-13.5q11 0 21 1t19 3l-63-64 56-56 160 160-160 160-56-56 63-64q-11-2-22-3.5t-22-1.5q-54 0-99.5 30.5T440-280v160h-80Z" />
            </svg>
          </Button>
        </Tooltip>
      )}
    </TooltipProvider>
  );
}

export function ChatStopButton({ onClick }: { onClick: () => void }) {
  return (
    <TooltipProvider>
      <Tooltip text={ui.stop}>
        <Button
          variant="danger"
          className="chat-action-icon"
          onClick={onClick}
          aria-label={ui.stop}
          title={ui.stop}
        >
          {/* Google Material Symbols: Stop (Outlined, filled, Apache-2.0). */}
          <svg
            width="24"
            height="24"
            viewBox="0 -960 960 960"
            fill="currentColor"
            aria-hidden="true"
          >
            <path d="M240-240v-480h480v480H240Z" />
          </svg>
        </Button>
      </Tooltip>
    </TooltipProvider>
  );
}
