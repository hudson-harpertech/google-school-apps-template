// The example page: everyone reads announcements, editors post them, admins delete them.
// Replace it with your own; keep asking the server (it decides who may do what).
import { MegaphoneIcon, Trash2Icon } from "lucide-react";
import { useState } from "react";
import { del, post, useGet } from "@/api";
import type { Announcement, Me } from "@/types";
import { attempt, confirm } from "@/components/toast";
import { Card, Skeleton, Textarea } from "@/components/ui/basics";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/menus";

const MAX = 2000;

function when(iso: string) {
  const d = new Date(iso);
  const days = Math.round((Date.now() - d.getTime()) / 86_400_000);
  if (days < 1) return d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (days < 7) return d.toLocaleDateString(undefined, { weekday: "long" });
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}

export function Announcements({ me }: { me: Me }) {
  const { data, error, setData } = useGet<{ announcements: Announcement[] }>("/announcements");
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const list = data?.announcements;

  const send = async () => {
    if (!text.trim() || saving) return;
    setSaving(true);
    const ok = await attempt(async () => {
      const r = await post<{ announcement: Announcement }>("/announcements", { text });
      setData({ announcements: [r.announcement, ...(list ?? [])] });
      setText("");
    }, "Posted.");
    setSaving(false);
    return ok;
  };

  const remove = async (a: Announcement) => {
    if (!(await confirm("Delete this announcement?", "Everyone stops seeing it. This can't be undone."))) return;
    await attempt(async () => {
      await del(`/announcements/${encodeURIComponent(a.id)}`);
      setData({ announcements: (list ?? []).filter((x) => x.id !== a.id) });
    }, "Deleted.");
  };

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Announcements</h1>
        <p className="mt-1 text-sm text-muted-foreground">News for everyone, newest first.</p>
      </div>

      {me.can_post && (
        <Card className="gap-3 p-4">
          <label htmlFor="new" className="text-sm font-medium">New announcement</label>
          <Textarea id="new" value={text} maxLength={MAX} rows={3} placeholder="What should everyone know?"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(); } }} />
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">{text.length > MAX - 200 ? `${MAX - text.length} characters left` : "Ctrl + Enter to post"}</span>
            <Button onClick={() => void send()} disabled={!text.trim() || saving}>{saving ? "Posting…" : "Post"}</Button>
          </div>
        </Card>
      )}

      <section aria-labelledby="list" className="flex flex-col gap-3">
        <h2 id="list" className="sr-only">All announcements</h2>
        {error ? (
          <p role="alert" className="rounded-xl border border-destructive/40 bg-danger-soft p-4 text-sm">{error.message}</p>
        ) : !list ? (
          <><Skeleton className="h-20" /><Skeleton className="h-20" /></>
        ) : !list.length ? (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed py-12 text-center">
            <MegaphoneIcon className="size-6 text-muted-foreground" />
            <p className="font-medium">Nothing yet</p>
            <p className="text-sm text-muted-foreground">{me.can_post ? "Post the first announcement above." : "Announcements will show here."}</p>
          </div>
        ) : list.map((a) => (
          <Card key={a.id} className="gap-2 p-4">
            <p className="text-[15px] leading-relaxed break-words whitespace-pre-wrap">{a.text}</p>
            <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground">
              <span className="truncate">{a.author} · <time dateTime={a.created} title={new Date(a.created).toLocaleString()}>{when(a.created)}</time></span>
              {me.can_delete && (
                <Tooltip content="Delete">
                  <Button variant="ghost" size="icon-sm" aria-label="Delete announcement" onClick={() => void remove(a)}><Trash2Icon /></Button>
                </Tooltip>
              )}
            </div>
          </Card>
        ))}
      </section>
    </div>
  );
}
