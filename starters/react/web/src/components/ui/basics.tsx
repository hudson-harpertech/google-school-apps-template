// Small shadcn pieces: input, textarea, label, badge, separator, skeleton, kbd, card.
import { cva, type VariantProps } from "class-variance-authority";
import { Label as LabelPrimitive, Separator as SeparatorPrimitive } from "radix-ui";
import * as React from "react";
import { cn } from "@/lib/utils";

export function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input type={type} data-slot="input" className={cn(
      "flex h-8 w-full min-w-0 rounded-md border border-input bg-transparent px-2.5 py-1 text-sm shadow-xs transition-[color,box-shadow] outline-none placeholder:text-muted-foreground selection:bg-primary selection:text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/20",
      "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 aria-invalid:border-destructive aria-invalid:ring-destructive/20",
      "max-md:text-base", className)} {...props} />
  );
}

export function Textarea({ className, ...props }: React.ComponentProps<"textarea">) {
  return (
    <textarea data-slot="textarea" className={cn(
      "flex field-sizing-content min-h-16 w-full rounded-md border border-input bg-transparent px-2.5 py-2 text-sm shadow-xs transition-[color,box-shadow] outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 disabled:cursor-not-allowed disabled:opacity-50 dark:bg-input/20 max-md:text-base",
      className)} {...props} />
  );
}

export function Label({ className, ...props }: React.ComponentProps<typeof LabelPrimitive.Root>) {
  return <LabelPrimitive.Root data-slot="label" className={cn("flex items-center gap-2 text-[13px] leading-none font-medium select-none peer-disabled:opacity-50", className)} {...props} />;
}

export const badgeVariants = cva(
  "inline-flex w-fit shrink-0 items-center justify-center gap-1 whitespace-nowrap rounded-md border px-1.5 py-0.5 text-xs font-medium [&>svg]:pointer-events-none [&>svg]:size-3",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-foreground",
        secondary: "border-transparent bg-secondary text-secondary-foreground",
        outline: "text-foreground",
        success: "border-transparent bg-success-soft text-success",
        warning: "border-transparent bg-warning-soft text-warning",
        danger: "border-transparent bg-danger-soft text-destructive",
        accent: "border-transparent bg-accent text-accent-foreground",
      },
    },
    defaultVariants: { variant: "secondary" },
  },
);

export function Badge({ className, variant, ...props }: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export function Separator({ className, orientation = "horizontal", decorative = true, ...props }: React.ComponentProps<typeof SeparatorPrimitive.Root>) {
  return <SeparatorPrimitive.Root data-slot="separator" decorative={decorative} orientation={orientation}
    className={cn("shrink-0 bg-border data-[orientation=horizontal]:h-px data-[orientation=horizontal]:w-full data-[orientation=vertical]:h-full data-[orientation=vertical]:w-px", className)} {...props} />;
}

export function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="skeleton" className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />;
}

export function Kbd({ className, ...props }: React.ComponentProps<"kbd">) {
  return <kbd className={cn("pointer-events-none inline-flex h-5 min-w-5 items-center justify-center gap-1 rounded border bg-muted px-1 font-sans text-[11px] font-medium text-muted-foreground select-none", className)} {...props} />;
}

export function Card({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card" className={cn("flex flex-col gap-4 rounded-xl border bg-card py-5 text-card-foreground shadow-xs", className)} {...props} />;
}
export function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("flex items-start gap-2 px-5", className)} {...props} />;
}
export function CardTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 className={cn("text-sm leading-none font-semibold", className)} {...props} />;
}
export function CardDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p className={cn("text-[13px] text-muted-foreground", className)} {...props} />;
}
export function CardContent({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("px-5", className)} {...props} />;
}

/** A styled native select: the browser's own list, which works everywhere, including phones. */
export function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <select className={cn("h-8 w-full rounded-md border border-input bg-transparent px-2 text-sm shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 disabled:opacity-50 dark:bg-input/20 max-md:text-base", className)} {...props} />
  );
}

/** A titled block of settings, as on Asana's settings pages. */
export function SettingsCard({ title, description, children, footer, className }: {
  title: string; description?: React.ReactNode; children: React.ReactNode; footer?: React.ReactNode; className?: string;
}) {
  return (
    <section className={cn("rounded-xl border bg-card shadow-xs", className)}>
      <div className="flex flex-col gap-4 p-5">
        <div><h2 className="text-sm font-semibold">{title}</h2>{description && <p className="mt-1 text-[13px] text-muted-foreground">{description}</p>}</div>
        {children}
      </div>
      {footer && <div className="flex items-center justify-end gap-2 border-t bg-muted/30 px-5 py-3">{footer}</div>}
    </section>
  );
}

export function FieldRow({ label, hint, children, className }: { label: string; hint?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn("flex flex-col gap-1.5", className)}>
      <span className="text-[13px] font-medium">{label}{hint && <span className="ml-1.5 font-normal text-muted-foreground">{hint}</span>}</span>
      {children}
    </label>
  );
}

/** Pick one of a few options shown as cards (privacy, theme). */
export function OptionCards<T extends string>({ value, onChange, options, name }: {
  value: T; onChange: (v: T) => void; name: string; options: { value: T; title: string; body: React.ReactNode; icon?: React.ReactNode; disabled?: boolean }[];
}) {
  return (
    <div className={cn("grid gap-2", options.length === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2")} role="radiogroup">
      {options.map((o) => (
        <label key={o.value} className={cn("flex cursor-pointer gap-3 rounded-lg border p-3 transition-colors hover:bg-muted/40 has-[:checked]:border-primary has-[:checked]:bg-accent/40 has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/30", o.disabled && "pointer-events-none opacity-50")}>
          <input type="radio" name={name} className="sr-only" checked={value === o.value} disabled={o.disabled} onChange={() => onChange(o.value)} />
          {o.icon && <span className="mt-0.5 text-muted-foreground [&_svg]:size-4">{o.icon}</span>}
          <span className="flex flex-col gap-0.5"><span className="text-[13px] font-medium">{o.title}</span><span className="text-xs text-muted-foreground">{o.body}</span></span>
        </label>
      ))}
    </div>
  );
}
