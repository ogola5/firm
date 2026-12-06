import { HelpCircle, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { type User } from "../../auth";
import { Button } from "../../components/ui/button";
import { guideFor, pageHelp, TERMS } from "./guides";

const dismissedKey = (user: User) => `kpc-welcome-dismissed:${user.id}:${user.access.home}`;

/** Three lines on what this home is for, shown until the person dismisses it (kept on this device). */
export function Welcome({ user }: { user: User }) {
  const [hidden, setHidden] = useState(() => localStorage.getItem(dismissedKey(user)) === "1");
  if (hidden) return null;
  const guide = guideFor(user.access.home);
  return (
    <section aria-label="Welcome" className="mb-4 rounded-xl border border-primary/30 bg-primary/5 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="grid gap-1">
          <strong className="text-base">Welcome. Here is how this page works:</strong>
          <ol className="m-0 grid gap-0.5 pl-5 text-[15px]">{guide.welcome.map((line) => <li key={line}>{line}</li>)}</ol>
          <Link to="/guide" className="mt-1 text-sm font-bold">Open the quick guide for your role</Link>
        </div>
        <Button variant="ghost" size="sm" aria-label="Got it, hide this" onClick={() => { localStorage.setItem(dismissedKey(user), "1"); setHidden(true); }}>
          <X /><span className="hidden sm:inline">Got it</span>
        </Button>
      </div>
    </section>
  );
}

/**
 * "Help for this page", in the top bar on every screen: what this page is for, how to use it, and where to ask.
 * Closes with Escape or a click outside, so it never gets in the way.
 */
export function PageHelpButton({ user }: { user: User }) {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const help = pageHelp(location.pathname);
  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    const onClick = (event: MouseEvent) => { if (panel.current && !panel.current.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);
  if (!help) return null;
  const steps = location.pathname.startsWith("/dashboard") || location.pathname === "/" ? guideFor(user.access.home).welcome : help.steps;
  return (
    <div className="relative" ref={panel}>
      <Button variant="outline" className="min-h-11 px-3" aria-expanded={open} aria-label="Help for this page" onClick={() => setOpen(!open)}>
        <HelpCircle /><span className="hidden lg:inline">Help</span>
      </Button>
      {open && (
        <section role="dialog" aria-label={`Help: ${help.title}`}
          className="absolute right-0 top-12 z-50 grid w-[22rem] max-w-[calc(100vw-1.5rem)] gap-2 rounded-xl border border-border bg-card p-4 text-sm shadow-xl">
          <strong className="text-base">{help.title}</strong>
          <p className="m-0 text-muted-foreground">{help.purpose}</p>
          <ol className="m-0 grid gap-1 pl-5">{steps.map((step) => <li key={step}>{step}</li>)}</ol>
          <p className="m-0 border-t border-border pt-2 text-xs text-muted-foreground">
            Still stuck? Ask the assistant (top bar) in your own words, or open the <Link to="/guide" className="font-bold">quick guide for your role</Link>.
          </p>
        </section>
      )}
    </div>
  );
}

/** A small "?" next to a term; tap or click to read what it means. */
export function Term({ name, label }: { name: keyof typeof TERMS | string; label?: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const text = TERMS[name];
  if (!text) return null;
  return (
    <span className="relative inline-flex align-middle">
      <button type="button" aria-expanded={open} aria-controls={id} aria-label={`What is ${label ?? name.replace(/-/g, " ")}?`}
        onClick={() => setOpen(!open)}
        className="inline-grid size-6 place-items-center rounded-full text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <HelpCircle className="size-4" aria-hidden />
      </button>
      {open && (
        <span id={id} role="note" className="absolute left-0 top-7 z-40 w-72 max-w-[80vw] rounded-lg border border-border bg-card p-3 text-left text-sm font-normal normal-case tracking-normal text-foreground shadow-lg">
          {text}
        </span>
      )}
    </span>
  );
}
