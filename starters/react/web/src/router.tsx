// Page addresses without reloads: <Link to="/about">, navigate("/"), usePlace().
import { type AnchorHTMLAttributes, useSyncExternalStore } from "react";

const subs = new Set<() => void>();
let current = location.pathname;

window.addEventListener("popstate", () => { current = location.pathname; subs.forEach((fn) => fn()); });

export function navigate(to: string, replace = false) {
  if (replace) history.replaceState({}, "", to);
  else history.pushState({}, "", to);
  current = location.pathname;
  subs.forEach((fn) => fn());
  window.scrollTo(0, 0);
}

export function usePath(): string {
  return useSyncExternalStore((fn) => { subs.add(fn); return () => subs.delete(fn); }, () => current);
}

export function Link({ to, onClick, ...rest }: { to: string } & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a href={to} {...rest} onClick={(e) => {
      onClick?.(e);
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      navigate(to);
    }} />
  );
}
