// Who you are here, and what each role can do: a second page, to show how pages work.
import type { Me } from "@/types";
import { Badge, Card } from "@/components/ui/basics";

const ROLES: [string, string][] = [
  ["viewer", "Reads announcements."],
  ["editor", "Also posts announcements."],
  ["admin", "Also deletes announcements."],
];

export function About({ me }: { me: Me }) {
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">About</h1>
        <p className="mt-1 text-sm text-muted-foreground">Who can do what in {me.title}.</p>
      </div>
      <Card className="gap-1 p-4">
        <p className="text-sm text-muted-foreground">You're signed in as</p>
        <p className="font-medium break-all">{me.email}</p>
        <p className="mt-2 flex flex-wrap gap-1.5">{me.roles.map((r) => <Badge key={r}>{r}</Badge>)}</p>
      </Card>
      <Card className="p-0">
        <ul className="divide-y">
          {ROLES.map(([role, what]) => (
            <li key={role} className="flex items-center gap-3 px-4 py-3 text-sm">
              <span className="w-16 font-medium">{role}</span><span className="text-muted-foreground">{what}</span>
            </li>
          ))}
        </ul>
      </Card>
      <p className="text-xs text-muted-foreground">Roles come from roles.yaml, which IT looks after.</p>
    </div>
  );
}
