import { useQuery } from "@tanstack/react-query";
import { Check, Clock, Package } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Field, Input, NativeSelect } from "../../components/ui/form-controls";
import { errorMessage } from "../../lib/query";
import { cn } from "../../lib/utils";
import { api } from "../../offline/api";
import { days, shortDate, STEPS, type Register, type Replacement } from "./api";

/** Five dots: where this replacement is. */
export function StepTrack({ item }: { item: Replacement }) {
  const reached = item.status === "CANCELLED" ? -1 : STEPS.findIndex((step) => step.status === item.status);
  return (
    <ol aria-label={`Step: ${item.status_label}`} className="m-0 flex flex-wrap items-center gap-1 p-0 text-2xs font-bold">
      {STEPS.map((step, index) => (
        <li key={step.status} className={cn(
          "flex list-none items-center gap-1 rounded-full px-2 py-0.5",
          index < reached || item.status === "INSTALLED" ? "bg-success/10 text-success"
            : index === reached ? "bg-primary text-primary-foreground" : "bg-secondary text-muted-foreground",
        )}>
          {(index < reached || item.status === "INSTALLED") && <Check className="size-3" aria-hidden />}{step.label}
        </li>
      ))}
    </ol>
  );
}

export function useRegister() {
  return useQuery({ queryKey: ["procurement", "register"], queryFn: () => api<Register>("/api/v1/procurement/companies"), staleTime: 60_000 });
}

/** The one action this person can take next on this replacement, if any. */
function NextAction({ item, can, onDone }: { item: Replacement; can: string[]; onDone: (message: string) => void }) {
  const register = useRegister();
  const [form, setForm] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (key: string) => (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value });
  const companies = (kind: string) => (register.data?.companies ?? []).filter((company) => company.active && company.kinds.includes(kind));
  async function run(path: string, body: object, message: string) {
    setError("");
    setBusy(true);
    try {
      await api(`/api/v1/procurement/replacements/${item.id}/${path}`, { method: "POST", body: JSON.stringify(body) });
      setForm({});
      onDone(message);
    } catch (reason) {
      setError(errorMessage(reason, "Not saved."));
    } finally {
      setBusy(false);
    }
  }
  const has = (ability: string) => can.includes(ability);
  let content: JSX.Element | null = null;
  if (item.status === "REQUESTED" && has("supplies.approve")) {
    content = (
      <div className="flex flex-wrap items-end gap-2">
        <Button disabled={busy} onClick={() => void run("approve", {}, "Approved: procurement can order it.")}>Approve</Button>
        <Field label="If not needed, why" className="min-w-[14rem] flex-1"><Input value={form.reason ?? ""} onChange={set("reason")} /></Field>
        <Button variant="outline" disabled={busy || (form.reason ?? "").trim().length < 3}
          onClick={() => void run("cancel", { reason: form.reason }, "Marked as not needed.")}>Not needed</Button>
      </div>
    );
  } else if (item.status === "APPROVED" && has("supplies.order")) {
    content = (
      <div className="grid gap-2 sm:grid-cols-3">
        <Field label="Supplier"><NativeSelect value={form.vendor_id ?? ""} onChange={set("vendor_id")}>
          <option value="">Choose…</option>{companies("VENDOR").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </NativeSelect></Field>
        <Field label="Maker (if known)"><NativeSelect value={form.manufacturer_id ?? ""} onChange={set("manufacturer_id")}>
          <option value="">Not known</option>{companies("MANUFACTURER").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </NativeSelect></Field>
        <Field label="Order reference"><Input value={form.order_reference ?? ""} onChange={set("order_reference")} placeholder="e.g. PO number" /></Field>
        <Field label="Supplier promised it by"><Input type="date" value={form.promised_on ?? ""} onChange={set("promised_on")} /></Field>
        <Field label="Warranty (months)"><Input type="number" min={0} value={form.warranty_months ?? ""} onChange={set("warranty_months")} /></Field>
        <Field label="Cost (KES, optional)"><Input type="number" min={0} value={form.cost ?? ""} onChange={set("cost")} /></Field>
        <Button className="sm:col-span-3 sm:w-fit" disabled={busy || !form.vendor_id} onClick={() => void run("order", {
          vendor_id: form.vendor_id, manufacturer_id: form.manufacturer_id || null, order_reference: form.order_reference ?? "",
          promised_on: form.promised_on || null, warranty_months: form.warranty_months ? Number(form.warranty_months) : null,
          cost: form.cost ? Number(form.cost) : null,
        }, "Ordered: the person who asked is told.")}>Record the order</Button>
      </div>
    );
  } else if (item.status === "ORDERED" && has("supplies.order")) {
    const condition = form.condition ?? "GOOD";
    content = (
      <div className="flex flex-wrap items-end gap-2">
        <Field label="It arrived" className="min-w-[14rem]"><NativeSelect value={condition} onChange={set("condition")}>
          {(register.data?.conditions ?? [{ value: "GOOD", label: "Arrived in good order" }]).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </NativeSelect></Field>
        <Field label="Note" className="min-w-[12rem] flex-1"><Input value={form.note ?? ""} onChange={set("note")} /></Field>
        <Button disabled={busy} onClick={() => void run("deliver", { condition, note: form.note ?? "" }, "Delivered: the person on the job is told it is ready to fit.")}>
          {condition === "GOOD" ? "Delivered" : "Keep it anyway"}
        </Button>
        {condition !== "GOOD" && (
          <Button variant="outline" disabled={busy} onClick={() => void run("deliver", { condition, note: form.note ?? "", send_back: true }, "Sent back: still waiting for delivery.")}>
            Send it back
          </Button>
        )}
      </div>
    );
  } else if (item.status === "DELIVERED" && (has("supplies.fit") || has("supplies.order"))) {
    content = (
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Fitted by" className="min-w-[14rem]"><NativeSelect value={form.contractor_id ?? ""} onChange={set("contractor_id")}>
          <option value="">Us (KPC staff)</option>{companies("CONTRACTOR").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </NativeSelect></Field>
        <Button disabled={busy} onClick={() => void run("fit", { contractor_id: form.contractor_id || null }, "Fitted. The clock for this replacement stops here.")}>It is fitted</Button>
      </div>
    );
  } else if (item.status === "INSTALLED" && has("supplies.warranty") && item.vendor && !["HONOURED", "REFUSED"].includes(item.warranty_claim)) {
    content = (
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Warranty claim" className="min-w-[14rem]"><NativeSelect value={form.claim ?? ""} onChange={set("claim")}>
          <option value="">Choose…</option>{(register.data?.claims ?? []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </NativeSelect></Field>
        <Button variant="outline" disabled={busy || !form.claim} onClick={() => void run("warranty", { claim: form.claim }, "Warranty claim recorded.")}>Record</Button>
      </div>
    );
  }
  if (!content) return null;
  return <div className="grid gap-2 rounded-lg bg-secondary/50 p-3">{content}{error && <Alert variant="destructive">{error}</Alert>}</div>;
}

/** One replacement: what, for which equipment, where it is now, how long it has waited, and the next step. */
export function ReplacementCard({ item, can, onDone, showEquipment = true, open = false }: {
  item: Replacement; can: string[]; onDone: (message: string) => void; showEquipment?: boolean; open?: boolean;
}) {
  return (
    <article id={`replacement-${item.id}`} aria-label={`${item.reference} ${item.item}`}
      className={cn("grid gap-2 border-b border-border py-4 text-sm last:border-0", open && "rounded-lg bg-primary/5 px-3 ring-2 ring-primary/40")}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="grid min-w-0 gap-0.5">
          <strong className="flex items-center gap-2 text-base"><Package className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            {item.item}{item.quantity > 1 ? ` × ${item.quantity}` : ""}{item.whole_unit && <Badge variant="outline">Whole unit</Badge>}
          </strong>
          <span className="text-muted-foreground">
            {item.reference}
            {showEquipment && item.equipment && <> · <Link to={`/equipment/${item.equipment.id}`}>{item.equipment.tag}</Link> {item.equipment.name}</>}
            {item.fault && <> · fault <Link to={`/faults?mode=history&fault=${item.fault.id}`}>{item.fault.reference}</Link></>}
          </span>
        </div>
        {item.stage && item.days_in_stage != null && (
          <Badge variant={item.slow || item.overdue_promise ? "destructive" : "default"} className="normal-case">
            <Clock className="mr-1 size-3" aria-hidden />{item.stage_label}: {days(item.days_in_stage)}
            {item.overdue_promise && item.promised_on
              ? ` · past the promised date (${shortDate(item.promised_on)})`
              : item.usual_days != null ? ` (usually ${days(item.usual_days)})` : ""}
          </Badge>
        )}
        {item.status === "INSTALLED" && <Badge variant="success" className="normal-case">Fitted{item.total_days != null ? ` · ${days(item.total_days)} from fault` : ""}</Badge>}
        {item.status === "CANCELLED" && <Badge variant="outline" className="normal-case">Not needed</Badge>}
      </div>
      <StepTrack item={item} />
      <span className="text-muted-foreground">
        Asked for by {item.requested_by || "—"}{item.reason ? `: ${item.reason}` : ""}
        {item.vendor && <> · from <strong className="text-foreground">{item.vendor}</strong></>}
        {item.manufacturer && <> · made by {item.manufacturer}</>}
        {item.order_reference && <> · order {item.order_reference}</>}
        {item.promised_on && <> · promised {shortDate(item.promised_on)}{item.overdue_promise && <strong className="text-destructive"> (late)</strong>}</>}
        {item.returns > 0 && <> · <span className="text-warning">sent back {item.returns}×</span></>}
        {item.contractor && <> · fitted by {item.contractor}</>}
        {item.warranty_claim_label && <> · {item.warranty_claim_label}</>}
        {item.cancelled_reason && <> · {item.cancelled_reason}</>}
      </span>
      <NextAction item={item} can={can} onDone={onDone} />
      {item.history.length > 0 && (
        <details className="text-xs text-muted-foreground" open={open}>
          <summary className="cursor-pointer font-semibold">Every step ({item.history.length})</summary>
          <ol className="m-0 mt-1 grid gap-0.5 pl-5">
            {item.history.map((step, index) => <li key={index}>{shortDate(step.at)} · {step.what}{step.by ? ` (${step.by})` : ""}</li>)}
          </ol>
        </details>
      )}
    </article>
  );
}
