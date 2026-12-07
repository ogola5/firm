import { Bot, Send, Sparkles, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { type User } from "../../auth";
import { Button } from "../../components/ui/button";
import { errorMessage } from "../../lib/query";
import { cn, plural } from "../../lib/utils";
import { api } from "../../offline/api";

type Source = { kind: string; label: string; link: string };
type Answer = { id: string; answer: string; sources: Source[]; used_ai: boolean; model: string; note: string; about?: string };
type Turn = { question: string; answer?: Answer; error?: string; helpful?: boolean };

const EXAMPLES: Record<string, string[]> = {
  technician: ["Pump won't start after a trip: who fixed this before?", "Tank valve won't open from SCADA: what could it be?", "How does line 4 pump A work, and what are its parts?"],
  lead: ["Who is attending breakdowns now?", "Which jobs has nobody taken yet?", "Who attended the last breakdown?"],
  operations: ["What usually stops line 4 pump A from starting?", "Tank valve won't close: what should I tell maintenance?"],
  manager: ["Which section has more faults currently?", "Who is attending breakdowns now?", "Which faults keep coming back on the tank valves?"],
};
// On a fault or equipment page, "this" means what is on the screen.
const ON_FAULT = ["Who did this before, and what fixed it?", "What did not work last time?", "Who is on this job now?"];
const ON_EQUIPMENT = ["What usually goes wrong here, and who fixed it?", "Who attended the last breakdown here?"];
const TECHNICAL = ["systems_automation", "technician_st", "technician_pt", "technician_ct", "assistant_engineer", "engineer", "senior_engineer", "chief_engineer"];
const LEADS = ["technician_ct", "senior_engineer", "chief_engineer"];
const REFERENCE = /\b((?:KPC|PU)-[A-Z]+-\d{4,5})\b/g;

/** Bold (**x**) and references that link to their record. */
function Inline({ text, sources }: { text: string; sources: Source[] }) {
  const parts: ReactNode[] = [];
  text.split(/(\*\*[^*]+\*\*)/g).forEach((chunk, index) => {
    const bold = chunk.startsWith("**") && chunk.endsWith("**");
    const body = bold ? chunk.slice(2, -2) : chunk;
    const pieces = body.split(REFERENCE).map((piece, at) => {
      const source = at % 2 ? sources.find((item) => item.label.startsWith(piece)) : undefined;
      return source ? <Link key={at} to={source.link} className="font-bold">{piece}</Link> : <Fragment key={at}>{piece}</Fragment>;
    });
    parts.push(bold ? <strong key={index}>{pieces}</strong> : <Fragment key={index}>{pieces}</Fragment>);
  });
  return <>{parts}</>;
}

/** A small, safe renderer for the answer: headings, bullet and numbered lists, bold, links to records. */
function AnswerText({ text, sources }: { text: string; sources: Source[] }) {
  const blocks: ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (!list) return;
    const items = list.items.map((item, index) => <li key={index}><Inline text={item} sources={sources} /></li>);
    blocks.push(list.ordered ? <ol key={blocks.length} className="m-0 grid gap-1 pl-5">{items}</ol> : <ul key={blocks.length} className="m-0 grid gap-1 pl-5">{items}</ul>);
    list = null;
  };
  // References arrive as [KPC-DMO-00012] or [KPC-LIB-0001, KPC-LIB-0002]: show them without brackets (they become links).
  const tidy = text.replace(/\[((?:[A-Z0-9]+(?:-[A-Z0-9]+)+)(?:\s*,\s*[A-Z0-9]+(?:-[A-Z0-9]+)+)*)\]/g, "($1)");
  for (const raw of tidy.split("\n")) {
    const line = raw.trim();
    const bullet = line.match(/^[-*•]\s+(.*)$/);
    const numbered = line.match(/^\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      const ordered = Boolean(numbered);
      if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; }
      list.items.push((bullet ?? numbered)![1]);
      continue;
    }
    flush();
    if (!line) continue;
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    blocks.push(heading
      ? <p key={blocks.length} className="m-0 mt-1 font-extrabold"><Inline text={heading[1]} sources={sources} /></p>
      : <p key={blocks.length} className="m-0"><Inline text={line} sources={sources} /></p>);
  }
  flush();
  return <div className="grid gap-2 text-[15px] leading-relaxed">{blocks}</div>;
}

function TurnView({ turn, onFeedback }: { turn: Turn; onFeedback: (helpful: boolean) => void }) {
  return (
    <li className="grid list-none gap-2">
      <p className="m-0 justify-self-end rounded-2xl rounded-br-sm bg-primary px-3 py-2 text-[15px] text-primary-foreground">{turn.question}</p>
      {!turn.answer && !turn.error && <p className="m-0 animate-pulse text-sm text-muted-foreground" role="status">Looking through our records…</p>}
      {turn.error && <p className="m-0 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm">{turn.error}</p>}
      {turn.answer && (
        <article aria-label="Answer" className="grid gap-2 rounded-2xl rounded-bl-sm border border-border bg-card px-3 py-3">
          {turn.answer.about && <p className="m-0 text-xs font-semibold text-muted-foreground">About: {turn.answer.about}</p>}
          <AnswerText text={turn.answer.answer} sources={turn.answer.sources} />
          {turn.answer.sources.length > 0 && (
            <details className="text-sm">
              <summary className="cursor-pointer font-semibold text-muted-foreground">From {plural(turn.answer.sources.length, "record")}</summary>
              <ul className="m-0 mt-1 grid gap-1 pl-5">
                {turn.answer.sources.map((source) => <li key={source.link + source.label}><Link to={source.link}>{source.label}</Link></li>)}
              </ul>
            </details>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <span>{turn.answer.used_ai ? "Written from our records" : turn.answer.note} · Illustrative data; check before you act.</span>
            <span className="flex items-center gap-1">
              <button type="button" aria-label="Helpful" aria-pressed={turn.helpful === true} onClick={() => onFeedback(true)}
                className={cn("grid size-8 place-items-center rounded-md hover:bg-secondary", turn.helpful === true && "text-success")}><ThumbsUp className="size-4" /></button>
              <button type="button" aria-label="Not helpful" aria-pressed={turn.helpful === false} onClick={() => onFeedback(false)}
                className={cn("grid size-8 place-items-center rounded-md hover:bg-secondary", turn.helpful === false && "text-destructive")}><ThumbsDown className="size-4" /></button>
            </span>
          </div>
        </article>
      )}
    </li>
  );
}

/** "Ask": a question about our equipment and faults, answered from our records within your permissions. */
export function Assistant({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const location = useLocation();
  const page = location.pathname + location.search;
  const onFault = /[?&]fault=/.test(location.search) || location.pathname.startsWith("/jobs/");
  const onEquipment = /^\/equipment\/[^/]+$/.test(location.pathname);
  const examples = onFault ? ON_FAULT : onEquipment ? ON_EQUIPMENT
    : EXAMPLES[LEADS.includes(user.role) ? "lead" : TECHNICAL.includes(user.role) ? "technician" : user.role === "operations" ? "operations" : "manager"];

  // Braces matter: newer browsers return a Promise from scrollIntoView, and an effect must return nothing
  // (or a clean-up function), or React fails and the page goes blank.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [turns]);

  async function send(text: string) {
    const asked = text.trim();
    if (!asked || busy) return;
    setBusy(true);
    setQuestion("");
    setTurns((current) => [...current, { question: asked }]);
    try {
      const answer = await api<Answer>("/api/v1/assistant/ask", { method: "POST", body: JSON.stringify({ question: asked, page }) });
      setTurns((current) => current.map((turn, index) => (index === current.length - 1 ? { ...turn, answer } : turn)));
    } catch (reason) {
      const error = errorMessage(reason, "No answer right now. Check your connection and try again.");
      setTurns((current) => current.map((turn, index) => (index === current.length - 1 ? { ...turn, error } : turn)));
    } finally {
      setBusy(false);
    }
  }

  async function feedback(index: number, helpful: boolean) {
    const answer = turns[index].answer;
    if (!answer) return;
    setTurns((current) => current.map((turn, at) => (at === index ? { ...turn, helpful } : turn)));
    await api(`/api/v1/assistant/${encodeURIComponent(answer.id)}/feedback`, { method: "POST", body: JSON.stringify({ helpful }) }).catch(() => undefined);
  }

  return (
    <>
      <Button variant="outline" className="min-h-11 shrink-0 px-3" onClick={() => setOpen(true)} aria-label="Ask about our equipment and faults">
        <Sparkles /><span className="hidden lg:inline">Ask</span>
      </Button>
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/30 print:hidden" onClick={() => setOpen(false)}>
          <section role="dialog" aria-modal="true" aria-label="Ask" onClick={(event) => event.stopPropagation()}
            className="flex h-full w-full max-w-xl flex-col bg-background shadow-2xl pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]">
            <header className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
              <div className="grid gap-0.5">
                <strong className="flex items-center gap-2 text-lg"><Bot className="size-5" aria-hidden /> Ask</strong>
                <span className="text-sm text-muted-foreground">Answers come from our own records: equipment, systems, past faults, procedures. Only what your account may see.</span>
              </div>
              <button type="button" className="grid size-11 place-items-center rounded-md hover:bg-secondary" onClick={() => setOpen(false)} aria-label="Close"><X className="size-5" /></button>
            </header>
            <div className="flex-1 overflow-y-auto px-4 py-3">
              {!turns.length && (
                <div className="grid gap-2">
                  <p className="m-0 text-sm font-semibold">For example:</p>
                  {examples.map((example) => (
                    <button key={example} type="button" onClick={() => void send(example)}
                      className="rounded-lg border border-border bg-card px-3 py-2 text-left text-[15px] hover:border-primary">{example}</button>
                  ))}
                </div>
              )}
              <ol className="m-0 grid gap-4 p-0">{turns.map((turn, index) => <TurnView key={index} turn={turn} onFeedback={(helpful) => void feedback(index, helpful)} />)}</ol>
              <div ref={end} />
            </div>
            <form onSubmit={(event: FormEvent) => { event.preventDefault(); void send(question); }} className="flex items-end gap-2 border-t border-border p-3">
              <textarea aria-label="Your question" value={question} onChange={(event) => setQuestion(event.target.value)} rows={2} maxLength={500}
                onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(question); } }}
                placeholder={onFault ? "Ask about this fault, or anything else…" : onEquipment ? "Ask about this equipment, or anything else…" : "Ask about equipment, a fault, or who is on what…"}
                className="min-h-12 flex-1 resize-none rounded-lg border border-input bg-card px-3 py-2 text-base focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              <Button type="submit" disabled={busy || question.trim().length < 3} aria-label="Send" className="min-h-12"><Send /></Button>
            </form>
          </section>
        </div>
      )}
    </>
  );
}
