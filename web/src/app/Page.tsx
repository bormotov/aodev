import { type ReactNode, type Ref, useLayoutEffect, useRef } from "react";
import { text as ui } from "../strings";

export interface Breadcrumb {
  label: string;
  href?: string;
}

/**
 * Page composition shared by every authenticated route.
 *
 * The shell owns landmarks and the fixed header. A page supplies its title,
 * optional breadcrumbs and actions, scrollable content, and an optional footer
 * (for example the chat composer). The footer is omitted entirely when absent,
 * so non-chat pages collapse it.
 *
 * Focus moves to the first `[data-autofocus]` element, or the page title. It is
 * applied in a layout effect during the commit, before the destination is
 * painted, so a keystroke typed as the page appears reaches the focused control.
 * Set `focusKey` when the same page component stays mounted while its
 * destination changes.
 */
export function Page({
  title,
  breadcrumbs,
  actions,
  navigation,
  footer,
  panel,
  contentRef,
  contentLabel,
  focusKey,
  className,
  children,
}: {
  title: string | ReactNode;
  breadcrumbs?: readonly Breadcrumb[];
  actions?: ReactNode;
  navigation?: ReactNode;
  footer?: ReactNode;
  panel?: ReactNode;
  contentRef?: Ref<HTMLDivElement>;
  contentLabel?: string;
  focusKey?: string;
  className?: string;
  children?: ReactNode;
}) {
  const root = useRef<HTMLDivElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Moving focus is the purpose of a focusKey change.
  useLayoutEffect(() => {
    const target = root.current?.querySelector<HTMLElement>("[data-autofocus]");
    (target ?? titleRef.current)?.focus();
  }, [focusKey]);
  return (
    <div className={className ? `page ${className}` : "page"} ref={root}>
      <header className="page-header">
        {breadcrumbs && breadcrumbs.length > 0 && (
          <nav className="breadcrumbs" aria-label={ui.breadcrumbs}>
            <ol>
              {breadcrumbs.map((crumb) => (
                <li key={`${crumb.label}-${crumb.href ?? ""}`}>
                  {crumb.href ? (
                    <a href={crumb.href}>{crumb.label}</a>
                  ) : (
                    <span aria-current="page">{crumb.label}</span>
                  )}
                </li>
              ))}
            </ol>
          </nav>
        )}
        <div className="page-heading">
          <h1 data-page-title tabIndex={-1} ref={titleRef}>
            {title}
          </h1>
          {actions && <div className="page-actions">{actions}</div>}
        </div>
        {navigation}
      </header>
      {panel ? (
        <div className="page-body page-body-split">
          {/* biome-ignore lint/a11y/useAriaPropsSupportedByRole: The label and region role are supplied together. */}
          <div
            className="page-content"
            ref={contentRef}
            role={contentLabel ? "region" : undefined}
            aria-label={contentLabel}
            tabIndex={contentLabel ? 0 : undefined}
          >
            {children}
          </div>
          {panel}
        </div>
      ) : (
        // biome-ignore lint/a11y/useAriaPropsSupportedByRole: The label and region role are supplied together.
        <div
          className="page-content"
          ref={contentRef}
          role={contentLabel ? "region" : undefined}
          aria-label={contentLabel}
          tabIndex={contentLabel ? 0 : undefined}
        >
          {children}
        </div>
      )}
      {footer && <footer className="page-footer">{footer}</footer>}
    </div>
  );
}
