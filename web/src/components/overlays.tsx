import * as Dialog from "@radix-ui/react-dialog";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import * as RadixPopover from "@radix-ui/react-popover";
import * as RadixTooltip from "@radix-ui/react-tooltip";
import { Check, X } from "lucide-react";
import {
  type ComponentPropsWithRef,
  type ReactElement,
  type ReactNode,
  useRef,
} from "react";
import { ActionButton, FormActions } from "./actions";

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
  Sub: DropdownMenu.Sub,
  SubTrigger: DropdownMenu.SubTrigger,
  SubContent: MenuContent,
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
  optOut,
  className,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  children: ReactElement | ReactElement[];
  actions?: ReactNode;
  optOut?: ReactNode;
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
          {(actions || optOut) && (
            <FormActions optOut={optOut}>{actions}</FormActions>
          )}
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
  const previousFocus = useRef<HTMLElement | null>(null);
  const confirmButton = (
    <ActionButton
      variant="danger-fill"
      icon={<Check size={16} />}
      disabled={busy}
      aria-busy={busy}
      onClick={onConfirm}
    >
      {confirmLabel}
    </ActionButton>
  );
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(nextOpen) => {
        if (nextOpen || !busy) onOpenChange?.(nextOpen);
      }}
    >
      {trigger && <Dialog.Trigger asChild>{trigger}</Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="ui-dialog-overlay" />
        <Dialog.Content
          className="ui-dialog"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            previousFocus.current =
              document.activeElement instanceof HTMLElement
                ? document.activeElement
                : null;
            cancelRef.current?.focus();
          }}
          onCloseAutoFocus={(event) => {
            onCloseAutoFocus?.(event);
            if (
              !event.defaultPrevented &&
              !trigger &&
              previousFocus.current?.isConnected
            ) {
              event.preventDefault();
              previousFocus.current.focus();
            }
          }}
          onEscapeKeyDown={(event) => {
            if (busy) event.preventDefault();
          }}
          onPointerDownOutside={(event) => event.preventDefault()}
        >
          <Dialog.Title className="ui-dialog-title">{title}</Dialog.Title>
          <Dialog.Description className="ui-dialog-description">
            {description}
          </Dialog.Description>
          {error && <p role="alert">{error}</p>}
          <FormActions
            optOut={
              <Dialog.Close asChild>
                <ActionButton
                  ref={cancelRef}
                  icon={<X size={16} />}
                  disabled={busy}
                >
                  {cancelLabel}
                </ActionButton>
              </Dialog.Close>
            }
          >
            {closeOnConfirm === false ? (
              confirmButton
            ) : (
              <Dialog.Close asChild>{confirmButton}</Dialog.Close>
            )}
          </FormActions>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
