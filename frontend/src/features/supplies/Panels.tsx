import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Factory, Package } from "lucide-react";
import { useState } from "react";
import { can, type User } from "../../auth";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { Field, Input, NativeSelect } from "../../components/ui/form-controls";
import { errorMessage } from "../../lib/query";
import { toast } from "../../lib/toast";
import { api } from "../../offline/api";
import { shortDate, type Origin, type Replacement } from "./api";
import { ReplacementCard, useRegister } from "./ReplacementCard";

type Listed = { replacements: Replacement[]; can: string[] };

/** Ask for a part (or a whole unit) for this fault or this equipment. */
function RequestForm({ faultId, equipmentId, onDone }: { faultId?: string; equipmentId?: string; onDone: () => void }) {
  const [item, setItem] = useState("");
  const [partNumber, setPartNumber] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [whole, setWhole] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function send() {
    setError("");
    setBusy(true);
    try {
      const result = await api<Replacement>("/api/v1/procurement/replacements", { method: "POST", body: JSON.stringify({
        fault_id: faultId ?? null, equipment_id: equipmentId ?? null, item, part_number: partNumber,
        quantity: Number(quantity) || 1, whole_unit: whole, reason,
      }) });
      toast.success(result.status === "APPROVED" ? "Asked for and approved: procurement will order it." : "Asked for: your Chief Technician is told to approve it.");
      setItem(""); setPartNumber(""); setQuantity("1"); setWhole(false); setReason("");
      onDone();
    } catch (reason) {
      setError(errorMessage(reason, "Not sent."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="rounded-lg border border-border p-3">
      <summary className="cursor-pointer font-bold">Ask for a replacement part</summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-[2fr_1fr_6rem]">
        <Field label="What is needed"><Input value={item} onChange={(event) => setItem(event.target.value)} placeholder="e.g. mechanical seal kit" /></Field>
        <Field label="Part number (if known)"><Input value={partNumber} onChange={(event) => setPartNumber(event.target.value)} /></Field>
        <Field label="How many"><Input type="number" min={1} value={quantity} onChange={(event) => setQuantity(event.target.value)} /></Field>
        <Field label="Why" className="sm:col-span-3"><Input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="What you found" /></Field>
        <label className="flex items-center gap-2 text-sm font-semibold sm:col-span-3">
          <input type="checkbox" className="size-4" checked={whole} onChange={(event) => setWhole(event.target.checked)} />
          The whole unit is being replaced (the new one's maker, supplier and warranty are recorded on the equipment)
        </label>
      </div>
      {error && <Alert variant="destructive" className="mt-2">{error}</Alert>}
      <Button className="mt-3" disabled={busy || item.trim().length < 3} onClick={() => void send()}>Ask for it</Button>
    </details>
  );
}

/** On the fault page: the parts this job is waiting for, and a way to ask for one. */
export function PartsPanel({ user, faultId }: { user: User; faultId: string }) {
  const queryClient = useQueryClient();
  const key = ["procurement", "fault", faultId];
  const query = useQuery({ queryKey: key, queryFn: () => api<Listed>(`/api/v1/procurement/replacements?fault_id=${encodeURIComponent(faultId)}`),
    enabled: can(user, "supplies.view") });
  if (!can(user, "supplies.view")) return null;
  const rows = query.data?.replacements ?? [];
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["procurement"] });
  if (!rows.length && !can(user, "supplies.request")) return null;
  return (
    <Card aria-label="Parts for this job">
      <CardHeader className="pb-1"><CardTitle className="flex items-center gap-2 text-base"><Package className="size-4" />Parts for this job{rows.length ? ` (${rows.length})` : ""}</CardTitle>
        {!rows.length && <CardDescription>Need a part you do not have? Ask here: approval, the order and delivery are tracked, and you are told when it arrives.</CardDescription>}</CardHeader>
      <CardContent className="grid gap-2 pt-0">
        {rows.map((row) => <ReplacementCard key={row.id} item={row} can={query.data?.can ?? []} showEquipment={false} onDone={(text) => { toast.success(text); refresh(); }} />)}
        {can(user, "supplies.request") && <RequestForm faultId={faultId} onDone={refresh} />}
      </CardContent>
    </Card>
  );
}

/** On the equipment page: who made, supplied and fitted it, its warranty, and its replacements. */
export function OriginCard({ user, equipmentId }: { user: User; equipmentId: string }) {
  const queryClient = useQueryClient();
  const enabled = can(user, "supplies.view");
  const origin = useQuery({ queryKey: ["procurement", "origin", equipmentId], enabled,
    queryFn: () => api<Origin>(`/api/v1/procurement/equipment/${encodeURIComponent(equipmentId)}`) });
  const parts = useQuery({ queryKey: ["procurement", "equipment", equipmentId], enabled,
    queryFn: () => api<Listed>(`/api/v1/procurement/replacements?equipment_id=${encodeURIComponent(equipmentId)}`) });
  const [editing, setEditing] = useState(false);
  if (!enabled || !origin.data) return null;
  const data = origin.data;
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["procurement"] });
  return (
    <Card aria-label="Where it came from">
      <CardHeader className="pb-2"><CardTitle className="flex items-center justify-between gap-2 text-base">
        <span className="flex items-center gap-2"><Factory className="size-4" />Where it came from</span>
        {data.can_edit && !editing && <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>Edit</Button>}
      </CardTitle></CardHeader>
      <CardContent className="grid gap-2 pt-0 text-sm">
        {editing ? <OriginForm equipmentId={equipmentId} origin={data} onDone={() => { setEditing(false); refresh(); }} /> : (
          <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
            <dt className="text-muted-foreground">Made by</dt><dd className="m-0 font-semibold">{data.manufacturer || "Not recorded"}{data.model ? ` · ${data.model}` : ""}</dd>
            <dt className="text-muted-foreground">Supplied by</dt><dd className="m-0">{data.supplier || "Not recorded"}</dd>
            <dt className="text-muted-foreground">Fitted by</dt><dd className="m-0">{data.installer || (data.installed_on ? "KPC staff" : "Not recorded")}</dd>
            <dt className="text-muted-foreground">In service since</dt><dd className="m-0">{data.installed_on ? `${shortDate(data.installed_on)} (${data.age_years} years)` : "Not recorded"}</dd>
            <dt className="text-muted-foreground">Warranty</dt><dd className="m-0">{data.warranty_until
              ? (data.in_warranty ? <><Badge variant="success" className="normal-case">Under warranty</Badge> until {shortDate(data.warranty_until)}</> : `Ended on ${shortDate(data.warranty_until)}`)
              : "Not recorded"}</dd>
          </dl>
        )}
        {data.in_warranty && <Alert variant="warning">Still under warranty: a failure from the equipment itself can be claimed from the supplier.</Alert>}
        {(parts.data?.replacements.length ?? 0) > 0 && (
          <details>
            <summary className="cursor-pointer font-bold">Replacements ({parts.data!.replacements.length})</summary>
            {parts.data!.replacements.map((row) => <ReplacementCard key={row.id} item={row} can={parts.data!.can} showEquipment={false} onDone={(text) => { toast.success(text); refresh(); }} />)}
          </details>
        )}
        {can(user, "supplies.request") && <RequestForm equipmentId={equipmentId} onDone={refresh} />}
      </CardContent>
    </Card>
  );
}

function OriginForm({ equipmentId, origin, onDone }: { equipmentId: string; origin: Origin; onDone: () => void }) {
  const register = useRegister();
  const [form, setForm] = useState({
    manufacturer_id: origin.manufacturer_id ?? "", model: origin.model, supplier_id: origin.supplier_id ?? "",
    installer_id: origin.installer_id ?? "", installed_on: origin.installed_on ?? "", warranty_until: origin.warranty_until ?? "",
  });
  const [error, setError] = useState("");
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value });
  const options = (kind: string) => (register.data?.companies ?? []).filter((company) => company.kinds.includes(kind));
  async function save() {
    setError("");
    try {
      await api(`/api/v1/procurement/equipment/${encodeURIComponent(equipmentId)}`, { method: "PUT", body: JSON.stringify({
        ...form, manufacturer_id: form.manufacturer_id || null, supplier_id: form.supplier_id || null, installer_id: form.installer_id || null,
        installed_on: form.installed_on || null, warranty_until: form.warranty_until || null,
      }) });
      toast.success("Saved.");
      onDone();
    } catch (reason) {
      setError(errorMessage(reason, "Not saved."));
    }
  }
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <Field label="Maker"><NativeSelect value={form.manufacturer_id} onChange={set("manufacturer_id")}><option value="">Not recorded</option>{options("MANUFACTURER").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</NativeSelect></Field>
      <Field label="Model"><Input value={form.model} onChange={set("model")} /></Field>
      <Field label="Supplier"><NativeSelect value={form.supplier_id} onChange={set("supplier_id")}><option value="">Not recorded</option>{options("VENDOR").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</NativeSelect></Field>
      <Field label="Fitted by"><NativeSelect value={form.installer_id} onChange={set("installer_id")}><option value="">KPC staff / not recorded</option>{options("CONTRACTOR").map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</NativeSelect></Field>
      <Field label="In service since"><Input type="date" value={form.installed_on} onChange={set("installed_on")} /></Field>
      <Field label="Warranty until"><Input type="date" value={form.warranty_until} onChange={set("warranty_until")} /></Field>
      {error && <Alert variant="destructive" className="sm:col-span-2">{error}</Alert>}
      <div className="flex gap-2 sm:col-span-2"><Button onClick={() => void save()}>Save</Button><Button variant="outline" onClick={onDone}>Cancel</Button></div>
    </div>
  );
}
