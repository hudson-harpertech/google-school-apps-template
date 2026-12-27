// The frame every page sits in: the app's name, the pages, and who's signed in. Pages
// are in pages/; add one by giving it an address in PAGES.
import { InfoIcon, MegaphoneIcon } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useGet } from "./api";
import { Link, usePath } from "./router";
import type { Me } from "./types";
import { ConfirmHost, Toaster } from "./components/toast";
import { Skeleton } from "./components/ui/basics";
import { TooltipProvider } from "./components/ui/menus";
import { cn } from "./lib/utils";
import { Announcements } from "./pages/Announcements";
import { About } from "./pages/About";

const PAGES: { path: string; label: string; icon: ReactNode; page: (me: Me) => ReactNode }[] = [
  { path: "/", label: "Announcements", icon: <MegaphoneIcon />, page: (me) => <Announcements me={me} /> },
  { path: "/about", label: "About", icon: <InfoIcon />, page: (me) => <About me={me} /> },
];

/** Light or dark, as the device is set. */
function useDeviceTheme() {
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => document.documentElement.classList.toggle("dark", media.matches);
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, []);
}

export function App() {
  useDeviceTheme();
  const path = usePath();
  const { data: me, error } = useGet<Me>("/me");
  const current = PAGES.find((p) => p.path === path);
  useEffect(() => {
    if (me) document.title = current && current.path !== "/" ? `${current.label} · ${me.title}` : me.title;
  }, [me, current]);

  return (
    <TooltipProvider>
      {me?.env === "preview" && <p className="bg-warning-soft px-4 py-1.5 text-center text-[13px]">Preview of a proposed change. Data here is separate from the live app.</p>}
      {me?.env === "local" && <p className="bg-muted px-4 py-1.5 text-center text-[13px]">Running locally. Nothing here is saved.</p>}
      <div className="mx-auto flex min-h-dvh w-full max-w-5xl flex-col md:flex-row md:gap-8 md:px-6">
        <header className="border-b px-4 md:w-52 md:shrink-0 md:border-0 md:px-0 md:pt-8">
          <div className="flex items-center gap-2 py-3 md:mb-5 md:py-0">
            <img src="/static/icon.svg" alt="" className="size-7 rounded-md" />
            <span className="truncate text-[15px] font-semibold">{me?.title ?? document.getElementById("root")?.dataset.title}</span>
          </div>
          <nav aria-label="Pages" className="-mb-px flex gap-1 md:flex-col md:gap-0.5">
            {PAGES.map((p) => (
              <Link key={p.path} to={p.path} aria-current={path === p.path ? "page" : undefined}
                className={cn("flex items-center gap-2 border-b-2 border-transparent px-2 py-2 text-[13px] font-medium text-muted-foreground hover:text-foreground md:rounded-md md:border-0 md:py-1.5 md:hover:bg-muted [&_svg]:size-4",
                  path === p.path && "border-primary text-foreground md:bg-muted")}>
                {p.icon}{p.label}
              </Link>
            ))}
          </nav>
          {me && <p className="mt-6 hidden truncate text-xs text-muted-foreground md:block" title={me.email}>Signed in as {me.email}</p>}
        </header>
        <main className="min-w-0 flex-1 px-4 py-6 md:px-0 md:py-8">
          {error ? (
            <div role="alert" className="rounded-xl border border-destructive/40 bg-danger-soft p-4 text-sm">{error.message}</div>
          ) : !me ? (
            <div className="flex flex-col gap-3" aria-busy="true"><Skeleton className="h-7 w-48" /><Skeleton className="h-24" /><Skeleton className="h-24" /></div>
          ) : current ? current.page(me) : (
            <div className="py-16 text-center">
              <h1 className="text-lg font-semibold">There's no page here</h1>
              <p className="mt-1 text-sm text-muted-foreground"><Link to="/" className="text-primary underline-offset-4 hover:underline">Go to the start</Link></p>
            </div>
          )}
        </main>
      </div>
      <Toaster />
      <ConfirmHost />
    </TooltipProvider>
  );
}
