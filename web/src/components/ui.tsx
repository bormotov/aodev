import {
  type ComponentPropsWithoutRef,
  type ComponentPropsWithRef,
  type ReactNode,
  useId,
} from "react";
import { orderByName } from "../lib/catalogOrdering";
import { text as ui } from "../strings";

/**
 * Shared visual primitives for the WebUI shell.
 *
 * These components only own presentation and accessible semantics; layout and
 * navigation belong to the shell and page composition.
 */

type ButtonVariant =
  | "primary"
  | "secondary"
  | "ghost"
  | "danger"
  | "danger-fill";
type ButtonSize = "sm" | "md";

function classes(...values: (string | false | undefined)[]) {
  return values.filter(Boolean).join(" ");
}

export function Button({
  variant = "secondary",
  size = "md",
  className,
  type = "button",
  children,
  title,
  ...rest
}: ComponentPropsWithRef<"button"> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
}) {
  return (
    <button
      type={type}
      className={classes("btn", `btn-${variant}`, `btn-${size}`, className)}
      title={
        title ??
        rest["aria-label"] ??
        (typeof children === "string" ? children : undefined)
      }
      {...rest}
    >
      {children}
    </button>
  );
}

export function IconButton({
  label,
  className,
  variant = "ghost",
  ...rest
}: Omit<ComponentPropsWithRef<"button">, "aria-label"> & {
  label: string;
  variant?: ButtonVariant;
}) {
  return (
    <Button
      variant={variant}
      aria-label={label}
      title={label}
      className={classes("icon-btn", className)}
      {...rest}
    />
  );
}

export function Switch({
  label,
  checked,
  onChange,
  disabled,
  hideLabel = false,
  className,
  inputProps,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  hideLabel?: boolean;
  className?: string;
  inputProps?: Omit<
    ComponentPropsWithoutRef<"input">,
    "type" | "role" | "checked" | "onChange" | "disabled"
  >;
}) {
  return (
    <label className={classes("ui-switch", className)}>
      <input
        type="checkbox"
        role="switch"
        aria-checked={checked}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.currentTarget.checked)}
        {...inputProps}
      />
      <span className="ui-switch-track" aria-hidden="true" />
      <span className={hideLabel ? "sr-only" : "ui-switch-label"}>{label}</span>
    </label>
  );
}

export function Card({ className, ...rest }: ComponentPropsWithRef<"section">) {
  return <section className={classes("card", className)} {...rest} />;
}

export type Status = "ok" | "error" | "unknown" | "pending";

export function StatusDot({
  status,
  label,
  className,
}: {
  status: Status;
  label: string;
  className?: string;
}) {
  return (
    <span className={classes("status-dot", `status-dot-${status}`, className)}>
      <span className="status-dot-mark" aria-hidden="true" />
      <span className="sr-only">{label}</span>
    </span>
  );
}

export type RelationshipRow = {
  id: string;
  label: string;
  status?: "archived" | "unavailable";
};

export function RelationshipList({
  heading,
  rows,
  sortByName = true,
}: {
  heading: string;
  rows: readonly RelationshipRow[];
  sortByName?: boolean;
}) {
  const headingId = useId();
  if (!rows.length) return null;
  return (
    <section className="relationship-list" aria-labelledby={headingId}>
      <h3 id={headingId}>{ui.relationshipHeading(heading, rows.length)}</h3>
      {/* biome-ignore lint/a11y/noRedundantRoles lint/a11y/useSemanticElements: Keep list semantics in Safari when CSS hides the markers. */}
      <ul role="list">
        {(sortByName
          ? orderByName(
              rows,
              (row) => row.id,
              (row) => row.label,
            )
          : rows
        ).map(({ id, label, status }) => (
          <li key={id}>
            {status && (
              <StatusDot
                status="unknown"
                label={
                  status === "archived"
                    ? ui.archived
                    : ui.relationshipUnavailable
                }
              />
            )}
            <span>{label}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

type BadgeTone = "neutral" | "info" | "success" | "warning" | "danger";

export function Badge({
  tone = "neutral",
  className,
  ...rest
}: ComponentPropsWithRef<"span"> & { tone?: BadgeTone }) {
  return (
    <span className={classes("badge", `badge-${tone}`, className)} {...rest} />
  );
}

export interface KeyValue {
  label: string;
  value: ReactNode;
}

export function KeyValueList({
  items,
  className,
}: {
  items: readonly KeyValue[];
  className?: string;
}) {
  return (
    <dl className={classes("kv", className)}>
      {items.map((item) => (
        <div className="kv-row" key={item.label}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function EmptyState({
  title,
  description,
  action,
  headingLevel = 2,
  className,
}: {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  headingLevel?: 2 | 3;
  className?: string;
}) {
  const Heading = `h${headingLevel}` as "h2" | "h3";
  return (
    <div className={classes("empty-state", className)}>
      <Heading>{title}</Heading>
      {description && <p>{description}</p>}
      {action}
    </div>
  );
}
