import type { ComponentPropsWithRef, ReactNode } from "react";
import { Button } from "./ui";

export function FormActions({
  children,
  optOut,
}: {
  children?: ReactNode;
  optOut?: ReactNode;
}) {
  return (
    <div className="final-actions-container">
      <div className="final-actions">
        {children}
        {optOut && <span className="action-opt-out">{optOut}</span>}
      </div>
    </div>
  );
}

export function InlineActions({ children }: { children: ReactNode }) {
  return <div className="inline-actions">{children}</div>;
}

export function ActionButton({
  icon,
  children,
  title = children,
  className,
  ...props
}: Omit<ComponentPropsWithRef<typeof Button>, "children"> & {
  icon: ReactNode;
  children: string;
}) {
  return (
    <Button
      {...props}
      className={className ? `compact-action ${className}` : "compact-action"}
      title={title}
      aria-label={props["aria-label"] ?? children}
    >
      <span className="compact-action-icon" aria-hidden="true">
        {icon}
      </span>
      <span className="compact-action-label">{children}</span>
    </Button>
  );
}
