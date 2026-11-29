import * as Dialog from "@radix-ui/react-dialog";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import * as RadixPopover from "@radix-ui/react-popover";
import * as RadixTooltip from "@radix-ui/react-tooltip";
import { type ComponentPropsWithRef, type ReactElement, useRef } from "react";
import { Button } from "./ui";

function MenuContent({
  className,
  ...props
}: ComponentPropsWithRef<typeof DropdownMenu.Content>) {
  return (
    <DropdownMenu.Portal>
      <DropdownMenu.Content
        sideOffset={4}
        collisionPadding={8}
        className={className ? `ui-menu ${className}` : "ui-menu"}
        {...props}
      />
    </DropdownMenu.Portal>
  );
}

export const Menu = {
  Root: DropdownMenu.Root,
  Trigger: DropdownMenu.Trigger,
  Content: MenuContent,
  Item: DropdownMenu.Item,
  RadioGroup: DropdownMenu.RadioGroup,
  RadioItem: DropdownMenu.RadioItem,
  ItemIndicator: DropdownMenu.ItemIndicator,
};

function PopoverContent({
  className,
  label,
  ...props
}: ComponentPropsWithRef<typeof RadixPopover.Content> & { label: string }) {
  return (
    <RadixPopover.Portal>
      <RadixPopover.Content
        sideOffset={4}
        collisionPadding={8}
        aria-label={label}
        className={className ? `ui-popover ${className}` : "ui-popover"}
        {...props}
      />
    </RadixPopover.Portal>
  );
}

export const Popover = {
  Root: RadixPopover.Root,
  Anchor: RadixPopover.Anchor,
  Trigger: RadixPopover.Trigger,
  Content: PopoverContent,
  Close: RadixPopover.Close,
};

export const TooltipProvider = RadixTooltip.Provider;

export function ReviewDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  actions,
  className,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  children: ReactElement | ReactElement[];
  actions: ReactElement | ReactElement[];
  className?: string;
  onCloseAutoFocus?: ComponentPropsWithRef<
    typeof Dialog.Content
  >["onCloseAutoFocus"];
}) {
  const contentRef = useRef<HTMLDivElement>(null);
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          ref={contentRef}
          className={className ? `ui-dialog ${className}` : "ui-dialog"}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            const cancel = contentRef.current?.querySelector<HTMLElement>(
              "[data-dialog-cancel]",
            );
            cancel?.focus();
          }}
          onCloseAutoFocus={onCloseAutoFocus}
          onPointerDownOutside={(event) => event.preventDefault()}
        >
          <Dialog.Title className="ui-dialog-title">{title}</Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {description}
          </Dialog.Description>
          {children}
          <div className="ui-dialog-actions">{actions}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Tooltip({
  children,
  text,
}: {
  children: ReactElement;
  text: string;
}) {
  return (
    <RadixTooltip.Root>
      <RadixTooltip.Trigger asChild>{children}</RadixTooltip.Trigger>
      <RadixTooltip.Portal>
        <RadixTooltip.Content
          sideOffset={4}
          collisionPadding={8}
          className="ui-tooltip"
        >
          {text}
        </RadixTooltip.Content>
      </RadixTooltip.Portal>
    </RadixTooltip.Root>
  );
}

export function ConfirmDialog({
  trigger,
  open,
  onOpenChange,
  onCloseAutoFocus,
  title,
  description,
  error,
  busy,
  closeOnConfirm,
  cancelLabel,
  confirmLabel,
  onConfirm,
}: {
  trigger?: ReactElement;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  onCloseAutoFocus?: ComponentPropsWithRef<
    typeof Dialog.Content
  >["onCloseAutoFocus"];
  title: string;
  description: string;
  /** Failure of the last confirmation attempt, shown before the actions. */
  error?: string;
  /** Disables both actions while the confirmation is in flight. */
  busy?: boolean;
  /**
   * Keep the dialog open when confirmation is pressed so an asynchronous
   * outcome can report its failure; the caller closes it on success.
   */
  closeOnConfirm?: boolean;
  cancelLabel: string;
  confirmLabel: string;
  onConfirm: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const confirmButton = (
    <Button variant="danger" disabled={busy} onClick={onConfirm}>
      {confirmLabel}
    </Button>
  );
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      {trigger && <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          className="ui-dialog"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            cancelRef.current?.focus();
          }}
          onCloseAutoFocus={onCloseAutoFocus}
          onPointerDownOutside={(event) => event.preventDefault()}
        >
          <Dialog.Title className="ui-dialog-title">{title}</Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {description}
          </Dialog.Description>
          {error && <p role="alert">{error}</p>}
          <div className="ui-dialog-actions">
            <Dialog.Close asChild>
              <Button ref={cancelRef} disabled={busy}>
                {cancelLabel}
              </Button>
            </Dialog.Close>
            {closeOnConfirm === false ? (
              confirmButton
            ) : (
              <Dialog.Close asChild>{confirmButton}</Dialog.Close>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
