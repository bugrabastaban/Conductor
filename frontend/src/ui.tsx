import * as Dialog from "@radix-ui/react-dialog";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, ArrowRight, CheckCircle2, Circle, CircleDashed, CircleX, Clock3, LoaderCircle, PauseCircle, X } from "lucide-react";
import { motion } from "framer-motion";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { SubtaskStatus, TaskStatus, Trace } from "./api/client";

const buttonStyles = cva("button", {
  variants: { variant: { primary: "button-primary", secondary: "button-secondary", ghost: "button-ghost" } },
  defaultVariants: { variant: "primary" },
});

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonStyles>>(
  function Button({ variant, className, type = "button", ...props }, ref) {
    return <button ref={ref} type={type} className={buttonStyles({ variant, className })} {...props} />;
  },
);

export function Modal({ title, description, open, onOpenChange, children, drawer = false,
  initialFocus, restoreFocus, showClose = true }:
  { title: string; description: string; open: boolean; onOpenChange: (value: boolean) => void;
    children: ReactNode; drawer?: boolean; initialFocus?: () => HTMLElement | null;
    restoreFocus?: () => void; showClose?: boolean }) {
  return <Dialog.Root open={open} onOpenChange={onOpenChange}>
    <Dialog.Portal>
      <Dialog.Overlay className="overlay" />
      <Dialog.Content className={drawer ? "drawer dialog-content" : "dialog dialog-content"}
        onOpenAutoFocus={event => {
          const target = initialFocus?.();
          if (target) { event.preventDefault(); target.focus(); }
        }}
        onCloseAutoFocus={restoreFocus ? event => { event.preventDefault(); restoreFocus(); } : undefined}>
        <motion.div initial={drawer ? { x: 20, opacity: 0 } : { y: 8, opacity: 0 }} animate={{ x: 0, y: 0, opacity: 1 }}
          transition={{ duration: 0.18 }} className="dialog-body">
          <header className="dialog-header">
            <div><Dialog.Title>{title}</Dialog.Title><Dialog.Description>{description}</Dialog.Description></div>
            {showClose && <Dialog.Close asChild><Button variant="ghost" className="icon-button" aria-label="Close"><X size={19} /></Button></Dialog.Close>}
          </header>
          {children}
        </motion.div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}

const statuses = {
  queued: ["Queued", "pending", Clock3],
  planning: ["Planning", "running", CircleDashed],
  awaiting_approval: ["Awaiting approval", "escalated", PauseCircle],
  running: ["Running", "running", LoaderCircle],
  completed: ["Completed", "success", CheckCircle2],
  failed: ["Failed", "danger", CircleX],
  rejected: ["Rejected", "danger", CircleX],
  pending: ["Pending", "pending", Circle],
  in_review: ["In review", "warning", Clock3],
  done: ["Done", "success", CheckCircle2],
  skipped: ["Skipped", "pending", CircleDashed],
} as const satisfies Record<TaskStatus | SubtaskStatus, readonly [string, string, typeof Circle]>;

export function statusLabel(status: TaskStatus | SubtaskStatus) { return statuses[status][0]; }
export function StatusBadge({ status }: { status: TaskStatus | SubtaskStatus }) {
  const [label, tone, Icon] = statuses[status];
  return <span className={"status status-" + tone}><Icon size={14} aria-hidden="true" />{label}</span>;
}

export function StatePanel({ title, message, action, error = false }: {
  title: string; message: string; action?: ReactNode; error?: boolean;
}) {
  const Icon = error ? AlertTriangle : ArrowRight;
  return <div className="state-panel" role={error ? "alert" : undefined}>
    <span className="state-icon"><Icon size={21} aria-hidden="true" /></span>
    <strong>{title}</strong><p>{message}</p>{action}
  </div>;
}

export function Skeleton({ label, rows = 4 }: { label: string; rows?: number }) {
  return <div className="skeleton-list" role="status" aria-label={label}>
    {Array.from({ length: rows }, (_, index) => <div key={index} className="skeleton" aria-hidden="true" />)}
  </div>;
}

export function EvidenceValue({ label, value }: { label: string; value: Trace["output"] | undefined }) {
  if (value === undefined || value === null) return null;
  const truncated = typeof value === "object" && !Array.isArray(value) && "truncated" in value && value.truncated === true;
  const text = truncated && "preview" in value && typeof value.preview === "string"
    ? value.preview : typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return <div className="trace-value">
    <div><strong>{label}</strong>{truncated && <span>Truncated by the backend</span>}</div>
    <pre tabIndex={0} aria-label={label + " evidence"}>{text}</pre>
  </div>;
}

export function money(value?: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 7,
  }).format(value ?? 0);
}

export function duration(value?: number) {
  const ms = value ?? 0;
  if (ms === 0) return "0 s";
  if (ms < 1000) return Math.round(ms) + " ms";
  if (ms < 60_000) return (ms / 1000).toFixed(1) + " s";
  return Math.floor(ms / 60_000) + "m " + Math.floor((ms % 60_000) / 1000) + "s";
}
