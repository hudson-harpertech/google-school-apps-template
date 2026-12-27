// Little messages at the bottom of the screen ("Posted."), and the ask-first
// dialog for things that can't be undone.
import { CheckCircle2Icon, AlertCircleIcon, XIcon } from "lucide-react";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Button } from "./ui/button";
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "./ui/dialog";

interface Toast { id: number; text: string; kind: "ok" | "error"; action?: { label: string; run: () => void } }
let toasts: Toast[] = [];
const subs = new Set<() => void>();
let next = 0;

function emit() { subs.forEach((fn) => fn()); }

export function toast(text: string, kind: "ok" | "error" = "ok", action?: Toast["action"]) {
  const id = ++next;
  toasts = [...toasts.slice(-3), { id, text, kind, action }];
  emit();
  window.setTimeout(() => dismiss(id), kind === "error" ? 8000 : action ? 6500 : 3500);
}

function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

/** Run a change, showing any error as a message. Returns whether it worked. */
export async function attempt(fn: () => Promise<unknown>, done?: string): Promise<boolean> {
  try {
    await fn();
    if (done) toast(done);
    return true;
  } catch (e) {
    toast((e as Error).message, "error");
    return false;
  }
}

export function Toaster() {
  const list = useSyncExternalStore((fn) => { subs.add(fn); return () => subs.delete(fn); }, () => toasts);
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[60] flex flex-col items-center gap-2 px-4" aria-live="polite">
      {list.map((t) => (
        <div key={t.id} role={t.kind === "error" ? "alert" : "status"}
          className="pointer-events-auto flex max-w-[min(32rem,100%)] items-center gap-3 rounded-lg border bg-popover py-2 pr-2 pl-3 text-sm text-popover-foreground shadow-lg animate-in">
          {t.kind === "error" ? <AlertCircleIcon className="size-4 shrink-0 text-destructive" /> : <CheckCircle2Icon className="size-4 shrink-0 text-success" />}
          <span className="flex-1">{t.text}</span>
          {t.action && <Button size="sm" variant="ghost" className="text-primary" onClick={() => { t.action!.run(); dismiss(t.id); }}>{t.action.label}</Button>}
          <Button size="icon-xs" variant="ghost" aria-label="Dismiss" onClick={() => dismiss(t.id)}><XIcon /></Button>
        </div>
      ))}
    </div>
  );
}

type Ask = { title: string; body: string; yes: string; danger: boolean; resolve: (ok: boolean) => void };
let ask: ((q: Ask) => void) | null = null;

/** Ask before something that can't be undone. */
export function confirm(title: string, body: string, yes = "Delete", danger = true): Promise<boolean> {
  return new Promise((resolve) => (ask ? ask({ title, body, yes, danger, resolve }) : resolve(window.confirm(title))));
}

export function ConfirmHost() {
  const [q, setQ] = useState<Ask | null>(null);
  useEffect(() => { ask = setQ; return () => { ask = null; }; }, []);
  const answer = (ok: boolean) => { q?.resolve(ok); setQ(null); };
  return (
    <Dialog open={!!q} onOpenChange={(o) => !o && answer(false)} label={q?.title || "Are you sure?"} className="max-w-md">
      {q && (
        <>
          <DialogHeader closable={false}><DialogTitle>{q.title}</DialogTitle><DialogDescription>{q.body}</DialogDescription></DialogHeader>
          <DialogFooter className="mt-2">
            <Button variant="outline" onClick={() => answer(false)}>Cancel</Button>
            <Button variant={q.danger ? "destructive" : "default"} onClick={() => answer(true)} data-autofocus="">{q.yes}</Button>
          </DialogFooter>
        </>
      )}
    </Dialog>
  );
}
