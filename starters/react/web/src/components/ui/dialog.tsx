// shadcn's dialog, built on the browser's own <dialog>: it keeps focus inside, closes
// on Escape, and needs no injected styles (Radix's modal dialog adds an inline <style>,
// which the app's security headers block).
import { XIcon } from "lucide-react";
import * as React from "react";
import { createContext, useContext, useEffect, useRef } from "react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

const Ctx = createContext<{ close: () => void }>({ close: () => {} });

export function Dialog({ open, onOpenChange, children, className, label, side }: {
  open: boolean; onOpenChange: (open: boolean) => void; children: React.ReactNode; className?: string; label: string;
  /** "right" makes it a sheet sliding in from the side. */
  side?: "right";
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      // The browser focuses the dialog itself; put the cursor where people expect it.
      requestAnimationFrame(() => {
        const target = d.querySelector<HTMLElement>("[data-autofocus], input:not([type=hidden]):not([disabled]):not([type=radio]):not([type=checkbox]), textarea, [contenteditable=true]");
        target?.focus();
      });
    }
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} aria-label={label}
      className={cn(
        "m-auto max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] max-w-lg overflow-visible rounded-xl border bg-background p-0 text-foreground shadow-2xl backdrop:backdrop-blur-[1px] open:animate-in",
        side === "right" && "mr-0 h-dvh max-h-dvh w-[min(560px,100vw)] max-w-none rounded-none border-y-0 border-r-0 open:animate-pane",
        className)}
      onClose={() => onOpenChange(false)}
      onCancel={(e) => { e.preventDefault(); onOpenChange(false); }}
      onMouseDown={(e) => { if (e.target === ref.current) onOpenChange(false); }}>
      <Ctx.Provider value={{ close: () => onOpenChange(false) }}>
        {open && <div className={cn("flex max-h-[inherit] flex-col overflow-y-auto p-5", side === "right" && "h-full")}>{children}</div>}
      </Ctx.Provider>
    </dialog>
  );
}

export function DialogHeader({ className, children, closable = true }: { className?: string; children: React.ReactNode; closable?: boolean }) {
  const { close } = useContext(Ctx);
  return (
    <div className={cn("mb-4 flex items-start gap-3", className)}>
      <div className="flex flex-1 flex-col gap-1.5">{children}</div>
      {closable && <Button variant="ghost" size="icon-sm" className="-mt-1 -mr-1 text-muted-foreground" aria-label="Close" onClick={close}><XIcon /></Button>}
    </div>
  );
}
export function DialogTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 className={cn("text-base leading-tight font-semibold", className)} {...props} />;
}
export function DialogDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p className={cn("text-sm text-muted-foreground", className)} {...props} />;
}
export function DialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return <div className={cn("mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end", className)} {...props} />;
}
export function useDialog() {
  return useContext(Ctx);
}
