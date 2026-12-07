import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Check, CheckCircle2, Clock, History, Link2, Undo2, UserPlus, XCircle } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../../components/ui/button";
import { Input } from "../../../components/ui/form-controls";
import { cn } from "../../../lib/utils";
import { api } from "../../../offline/api";
import {
  daysAgo, durationWords, faultLink, fetchPossibleRepeats, fetchRepeat, fixedByWords, nameList,
  type EarlierFault, type LastTime, type RepeatInfo, type RepeatLayerKind,
} from "../repeats";
import { useDetail } from "./context";

type Candidate = { id: string; name: string; section: string; role: string; available: boolean };

const LAYER_WORDS: Record<RepeatLayerKind, string> = {
  same_fault: "Same fault",
  same_equipment: "Same equipment",
  same_system: "Same system",
  linked: "Linked",
};

function lower(text: string): string {
  return text ? text.charAt(0).toLowerCase() + text.slice(1) : "";
}

/** "Fixed by Demo PT" with "Call them in" when the viewer is on the job and that person can be called. */
function FixedBy({ last }: { last: LastTime }) {
  const { faultId, can, user, offline, done, fail } = useDetail();
  const active = can.activeAssignment;
  const helpers = ((active?.helpers ?? []) as Array<{ user_id: string }>).map((item) => item.user_id);
  const canCall = !offline && Boolean(active?.assigned_user_id)
    && (can.onTheJob || (can.isSectionChief && active?.section === user.section));
  const people = last.fixed_by.map((name, index) => ({ name, id: last.fixed_by_ids?.[index] ?? "" }));
  const candidates = useQuery({
    // Same key as "Call someone to help", so both share one list.
    queryKey: ["helper-candidates", faultId, helpers.length],
    enabled: canCall && people.some((person) => person.id),
    retry: false,
    queryFn: () => api<Candidate[]>(`/api/v1/faults/${encodeURIComponent(faultId)}/helper-candidates`),
  });
  const [busy, setBusy] = useState("");

  async function callIn(id: string, name: string) {
    setBusy(id);
    try {
      const added = await api<{ name: string }>(`/api/v1/faults/${encodeURIComponent(faultId)}/helpers`, {
        method: "POST", body: JSON.stringify({ user_id: id, note: `Fixed it last time (${last.reference})` }),
      });
      await done(`${added?.name || name} has been asked to help.`);
    } catch (reason) {
      fail(reason, "Could not call them in.");
    } finally {
      setBusy("");
    }
  }

  if (!people.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span className="text-sm"><span className="text-muted-foreground">Fixed by </span><strong>{nameList(last.fixed_by)}</strong></span>
      {people.map((person) => {
        if (!person.id) return null;
        if (person.id === user.id) return <span key={person.id} className="text-sm text-muted-foreground">That was you.</span>;
        if (person.id === active?.assigned_user_id || helpers.includes(person.id)) {
          return <span key={person.id} className="inline-flex items-center gap-1 text-sm text-success"><Check className="size-4" aria-hidden />{people.length > 1 ? `${person.name} is` : "Already"} on this job</span>;
        }
        const candidate = (candidates.data ?? []).find((item) => item.id === person.id);
        if (!canCall || !candidate) return null;
        return (
          <Button key={person.id} type="button" size="sm" variant="outline" className="min-h-9" disabled={Boolean(busy)}
            aria-label={`Call ${person.name} in to help`} onClick={() => void callIn(person.id, person.name)}>
            <UserPlus aria-hidden />
            {busy === person.id ? "Calling…" : people.length > 1 ? `Call ${person.name} in` : "Call them in"}
            {!candidate.available && <span className="font-medium text-muted-foreground">· away</span>}
          </Button>
        );
      })}
    </div>
  );
}

function ActionList({ tone, title, items }: { tone: "success" | "destructive"; title: string; items: string[] }) {
  if (!items.length) return null;
  const Icon = tone === "success" ? CheckCircle2 : XCircle;
  return (
    <div className={cn("grid content-start gap-2 rounded-lg border-l-4 p-3",
      tone === "success" ? "border-success bg-success/5" : "border-destructive bg-destructive/5")}>
      <h4 className={cn("m-0 flex items-center gap-1.5 text-sm font-extrabold", tone === "success" ? "text-success" : "text-destructive")}>
        <Icon className="size-4 shrink-0" aria-hidden />{title}
      </h4>
      <ol className="m-0 grid list-none gap-1.5 p-0 text-[15px]">
        {items.map((item, index) => (
          <li key={index} className="flex gap-2">
            <span aria-hidden className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-2xs font-extrabold",
              tone === "success" ? "bg-success/15 text-success" : "bg-destructive/15 text-destructive")}>{index + 1}</span>
            <span className={cn(tone === "destructive" && "text-foreground/90")}>{item}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

function LastTimeBlock({ last }: { last: LastTime }) {
  const took = durationWords(last.hours_to_restore);
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h3 className="m-0 text-base font-extrabold">Last time</h3>
        <span className="text-sm text-muted-foreground">
          (<Link to={faultLink(last.id)} className="font-semibold text-ring underline-offset-2 hover:underline">{last.reference}</Link>, {daysAgo(last.days_ago)})
        </span>
      </div>
      <p className="m-0 text-sm text-muted-foreground">
        {[last.equipment_tag, last.symptom].filter(Boolean).join(" · ")}{last.status ? ` · ${last.status}` : ""}
      </p>
      {last.cause && <p className="m-0 text-[15px]"><span className="font-bold">Cause: </span>{last.cause}</p>}
      {(last.worked.length > 0 || last.did_not_work.length > 0) && (
        <div className="grid gap-2 sm:grid-cols-2">
          <ActionList tone="success" title="What worked" items={last.worked} />
          <ActionList tone="destructive" title="What did not work: don't repeat" items={last.did_not_work} />
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-border pt-3">
        <FixedBy last={last} />
        {took && <span className="inline-flex items-center gap-1 text-sm text-muted-foreground"><Clock className="size-4" aria-hidden />Took {took}</span>}
        {last.helpers?.length > 0 && <span className="text-sm text-muted-foreground">Helped by {nameList(last.helpers)}</span>}
        {last.procedure && (
          <Link to={`/procedures/${encodeURIComponent(last.procedure.id)}/versions`} className="inline-flex items-center gap-1 text-sm font-semibold text-ring underline-offset-2 hover:underline">
            <BookOpen className="size-4" aria-hidden />{last.procedure.title || last.procedure.reference}
          </Link>
        )}
      </div>
    </div>
  );
}

function OtherLayers({ info }: { info: RepeatInfo }) {
  const shownId = info.last_time?.id;
  const rows = info.layers.flatMap((layer) => layer.faults
    .filter((item) => item.id !== shownId)
    .slice(0, 3)
    .map((item) => ({ kind: layer.kind, item })));
  if (!rows.length) return null;
  return (
    <div className="grid gap-1.5">
      <h3 className="m-0 text-2xs font-extrabold uppercase tracking-[0.12em] text-muted-foreground">Also seen</h3>
      <ul className="m-0 grid list-none gap-1 p-0">
        {rows.map(({ kind, item }) => (
          <li key={`${kind}-${item.id}`}>
            <Link to={faultLink(item.id)} title={item.why || undefined}
              className="flex min-h-10 flex-wrap items-center gap-x-2 rounded-md px-2 py-1.5 text-sm hover:bg-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <span className="font-bold text-muted-foreground">{LAYER_WORDS[kind]}:</span>
              <span className="font-semibold text-foreground">{item.equipment_tag}</span>
              <span className="text-foreground">{lower(item.symptom)}, {daysAgo(item.days_ago)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** "Same as an earlier fault?": pick from recent faults on this equipment or matching its words, then link them. */
function SameAsPicker({ info }: { info: RepeatInfo | null }) {
  const { faultId, context, done, fail } = useDetail();
  const queryClient = useQueryClient();
  const fault = context.fault;
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const words = [fault.equipment_tag, fault.reported_equipment_text, fault.symptom].filter(Boolean).map(String).join(" ");
  const equipmentId = fault.equipment_confirmed !== false && fault.equipment_id ? String(fault.equipment_id) : null;
  const candidates = useQuery({
    queryKey: ["fault", faultId, "possible-repeats", words, equipmentId],
    enabled: open,
    retry: false,
    queryFn: () => fetchPossibleRepeats(words, equipmentId),
  });
  const linked = new Set((info?.layers ?? []).filter((layer) => layer.kind === "linked").flatMap((layer) => layer.faults.map((item) => item.id)));
  const options = (candidates.data ?? []).filter((item) => item.id !== faultId && !linked.has(item.id));

  async function link(item: EarlierFault, event?: FormEvent) {
    event?.preventDefault();
    setBusy(item.id);
    try {
      const answer = await api<RepeatInfo>(`/api/v1/faults/${encodeURIComponent(faultId)}/same-as`, {
        method: "POST", body: JSON.stringify({ earlier_fault_id: item.id, note: note.trim() }),
      });
      if (answer && typeof answer === "object") queryClient.setQueryData(["fault", faultId, "repeat"], answer);
      setOpen(false); setNote("");
      await done(`Linked to ${item.reference}.`);
    } catch (reason) {
      fail(reason, "Could not link them.");
    } finally {
      setBusy("");
    }
  }

  if (!open) {
    return (
      <Button type="button" variant="ghost" size="sm" className="min-h-9 justify-self-start px-2 text-muted-foreground" onClick={() => setOpen(true)}>
        <Link2 aria-hidden />Same as an earlier fault?
      </Button>
    );
  }
  return (
    <div className="rise-in grid gap-2 rounded-lg border border-dashed border-input p-3" role="group" aria-label="Same as an earlier fault">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="m-0 text-sm font-extrabold">Is it the same as one of these?</h3>
        <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>Close</Button>
      </div>
      {candidates.isLoading && <p className="m-0 text-sm text-muted-foreground" role="status">Looking…</p>}
      {candidates.data && !options.length && <p className="m-0 text-sm text-muted-foreground">No recent fault looks like this one.</p>}
      {options.length > 0 && (
        <>
          <ul className="m-0 grid list-none gap-2 p-0">
            {options.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2">
                <div className="grid min-w-0 gap-0.5 text-sm">
                  <span><strong>{item.equipment_tag}</strong> · {item.symptom} · {daysAgo(item.days_ago)}</span>
                  <span className="text-muted-foreground">{item.reference}{item.why ? ` · ${item.why}` : ""}{fixedByWords(item) ? ` · fixed by ${fixedByWords(item)}` : ""}</span>
                </div>
                <Button type="button" size="sm" className="min-h-9" disabled={Boolean(busy)} aria-label={`Same as ${item.reference}`} onClick={() => void link(item)}>
                  {busy === item.id ? "Linking…" : "Same one"}
                </Button>
              </li>
            ))}
          </ul>
          <label className="grid gap-1 text-sm">
            <span className="font-semibold">Note <span className="font-medium text-muted-foreground">(optional)</span></span>
            <Input value={note} onChange={(event) => setNote(event.target.value)} placeholder="e.g. same strainer, blocked again" />
          </label>
        </>
      )}
    </div>
  );
}

/**
 * Top of the "Now" tab: has this happened before, and what did we learn last time?
 * Silent when the repeat check is unavailable (offline, older server) or finds nothing.
 */
export function LastTimeCard() {
  const { faultId, can, offline, context } = useDetail();
  const query = useQuery({
    queryKey: ["fault", faultId, "repeat"],
    enabled: !offline && !context.fault.offline_pending,
    retry: false,
    queryFn: () => fetchRepeat(faultId),
  });
  const info = query.data ?? null;
  const canLink = !offline && !context.fault.offline_pending && (can.canInvestigate || can.isSectionChief);
  const found = Boolean(info && (info.is_repeat || info.last_time));

  if (!found) {
    // Nothing known: only the quiet "Same as an earlier fault?" action, for those who work jobs.
    if (!canLink || query.isLoading) return null;
    return <SameAsPicker info={info} />;
  }

  const last = info!.last_time;
  const cameBack = info!.came_back_after_fix;
  const headline = info!.headline || (last ? `Seen before: ${last.reference}, ${daysAgo(last.days_ago)}` : "Seen before");
  const HeadIcon = cameBack ? Undo2 : History;
  return (
    <section aria-labelledby="last-time-headline" className="rise-in overflow-hidden rounded-xl border-2 border-warning/50 bg-card shadow-sm">
      <div className="flex items-start gap-3 bg-warning/10 px-4 py-3">
        <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-full bg-warning/15 text-warning">
          <HeadIcon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0">
          <p className="m-0 text-2xs font-extrabold uppercase tracking-[0.12em] text-warning">{cameBack ? "Came back" : "Seen before"}</p>
          <h2 id="last-time-headline" className="m-0 text-lg font-bold leading-snug md:text-xl">{headline}</h2>
        </div>
      </div>
      <div className="grid gap-4 p-4">
        {last && <LastTimeBlock last={last} />}
        <OtherLayers info={info!} />
        {canLink && <SameAsPicker info={info} />}
      </div>
    </section>
  );
}
