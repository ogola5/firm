import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { can, type User } from "../../auth";
import { RankedBars } from "../../components/charts/RankedBars";
import { Alert } from "../../components/ui/alert";
import { Badge } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "../../components/ui/card";
import { ChoiceButtons } from "../../components/ui/choice";
import { Field, Input } from "../../components/ui/form-controls";
import { EmptyState, Page, PageHeader, Stat } from "../../components/ui/page";
import { Skeleton } from "../../components/ui/skeleton";
import { errorMessage } from "../../lib/query";
import { toast } from "../../lib/toast";
import { api } from "../../offline/api";
import { days, plural, type MakerRow, type Overview, type Scorecards } from "./api";
import { ReplacementCard, useRegister } from "./ReplacementCard";

type Tab = "waiting" | "time" | "makers" | "suppliers" | "register";

const VERDICT: Record<MakerRow["verdict"], "destructive" | "success" | "default" | "outline"> = {
  WORSE: "destructive", BETTER: "success", SIMILAR: "default", ONLY: "outline", TOO_FEW: "outline",
};

/** Parts and suppliers: what is waiting, how long replacement takes, and which makers, suppliers and contractors serve us well. */
export function Supplies({ user }: { user: User }) {
  const [params, setParams] = useSearchParams();
  const focus = params.get("item") ?? "";
  const tab = (params.get("view") as Tab) || "waiting";
  const setTab = (next: Tab) => { const copy = new URLSearchParams(params); copy.set("view", next); copy.delete("item"); setParams(copy, { replace: true }); };
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    tabsRef.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [tab]);
  const overview = useQuery({ queryKey: ["procurement", "overview"], queryFn: () => api<Overview>("/api/v1/procurement/overview") });
  const data = overview.data;
  const waiting = data?.open.length ?? 0;
  const options: Array<{ value: Tab; label: string; hint: string }> = [
    { value: "waiting", label: `Waiting${data ? ` (${waiting})` : ""}`, hint: "Parts on their way" },
    { value: "time", label: "Time to replace", hint: "Where the days go" },
    { value: "makers", label: "Makers", hint: "Whose equipment lasts" },
    { value: "suppliers", label: "Suppliers & contractors", hint: "Who serves us well" },
    ...(can(user, "supplies.register") ? [{ value: "register" as Tab, label: "Register", hint: "Add a company" }] : []),
  ];
  return (
    <Page>
      <PageHeader eyebrow={`${user.access.level} · ${user.access.scope}`} title={user.access.home === "supplies" ? user.access.home_title : "Parts & suppliers"}
        description="From a fault to the new part fitted: who asked, who approved, who supplied it, and how long each step took. The records then show which makers, suppliers and contractors serve KPC well." />
      {/* One row on a phone, swiped sideways; the chosen view is scrolled into sight. */}
      <div ref={tabsRef}>
        <ChoiceButtons label="Which view" options={options} value={tab} onChange={setTab}
          className="mb-4 flex-nowrap overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible [&>button]:shrink-0" />
      </div>
      {overview.isError && <Alert variant="destructive" className="mb-4">{errorMessage(overview.error, "Not available.")}</Alert>}
      {tab === "waiting" && <Waiting data={data} loading={overview.isLoading} focus={focus} />}
      {tab === "time" && data && <TimeToReplace data={data} />}
      {tab === "makers" && <Makers />}
      {tab === "suppliers" && <Suppliers />}
      {tab === "register" && <RegisterView />}
    </Page>
  );
}

function Waiting({ data, loading, focus }: { data?: Overview; loading: boolean; focus: string }) {
  const queryClient = useQueryClient();
  const done = (message: string) => { toast.success(message); void queryClient.invalidateQueries({ queryKey: ["procurement"] }); };
  useEffect(() => {
    if (focus && data) document.getElementById(`replacement-${focus}`)?.scrollIntoView({ block: "center" });
  }, [focus, data]);
  if (loading || !data) return <div className="grid gap-3" aria-busy="true"><Skeleton className="h-28" /><Skeleton className="h-28" /></div>;
  const yours = data.open.filter((row) => row.yours);
  const others = data.open.filter((row) => !row.yours);
  const focused = [...data.open, ...data.recent].find((row) => row.id === focus);
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Waiting for approval" value={data.counts.REQUESTED ?? 0} />
        <Stat label="To order" value={data.counts.APPROVED ?? 0} />
        <Stat label="Waiting for delivery" value={data.counts.ORDERED ?? 0} hint={data.open.some((row) => row.overdue_promise) ? `${data.open.filter((row) => row.overdue_promise).length} past the promised date` : undefined} />
        <Stat label="Delivered, to fit" value={data.counts.DELIVERED ?? 0} />
      </div>
      {focused && !data.open.includes(focused) && (
        <Card><CardContent className="pt-2"><ReplacementCard item={focused} can={data.can} onDone={done} open /></CardContent></Card>
      )}
      {yours.length > 0 && (
        <Card>
          <CardHeader className="pb-0"><CardTitle className="text-lg">Waiting for you ({yours.length})</CardTitle>
            <CardDescription>The longest waits first. Red means much longer than this step usually takes, or past the supplier's promised date.</CardDescription></CardHeader>
          <CardContent className="pt-0">{yours.map((row) => <ReplacementCard key={row.id} item={row} can={data.can} onDone={done} open={row.id === focus} />)}</CardContent>
        </Card>
      )}
      <Card>
        <CardHeader className="pb-0"><CardTitle className="text-lg">{yours.length ? "Waiting for someone else" : "Waiting"} ({others.length})</CardTitle>
          <CardDescription>Parts are asked for from the fault page ("Parts for this job"), or from the equipment page.</CardDescription></CardHeader>
        <CardContent className="pt-0">
          {others.length ? others.map((row) => <ReplacementCard key={row.id} item={row} can={data.can} onDone={done} open={row.id === focus} />)
            : <p className="py-4 text-sm text-muted-foreground">Nothing else is waiting.</p>}
        </CardContent>
      </Card>
      {data.recent.length > 0 && (
        <details className="rounded-xl border border-border bg-card p-4">
          <summary className="cursor-pointer font-bold">Recently finished ({data.recent.length})</summary>
          {data.recent.map((row) => <ReplacementCard key={row.id} item={row} can={data.can} onDone={done} />)}
        </details>
      )}
    </div>
  );
}

function TimeToReplace({ data }: { data: Overview }) {
  const timeline = data.timeline;
  if (!timeline.count) return <EmptyState>No replacement from a fault has been fitted in the last 12 months yet. The first ones will show here.</EmptyState>;
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_1.3fr]">
      <div className="grid content-start gap-3">
        <Stat label="From fault to the new part fitted (median)" value={days(timeline.median_total_days)} hint={`${plural(timeline.count, "replacement")} in the last 12 months`} />
        {timeline.slowest && (
          <Alert variant="warning">
            <AlertTriangle />
            <span><strong>Most of the wait is {timeline.slowest.label.toLowerCase()}:</strong> {timeline.slowest.description.toLowerCase()}, usually {days(timeline.slowest.median_days)} ({Math.round(timeline.slowest.share * 100)}% of the steps). That is the step to improve first.</span>
          </Alert>
        )}
        {timeline.too_few && <Alert>Fewer than five replacements: a first look, not yet a pattern.</Alert>}
        <p className="m-0 text-xs text-muted-foreground">{timeline.rule}</p>
      </div>
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-lg">Where the days go</CardTitle>
          <CardDescription>Usual (median) days at each step, in order.</CardDescription></CardHeader>
        <CardContent>
          <RankedBars title="Median days at each step" sort={false} labelWidth={120}
            data={timeline.stages.map((stage) => ({ label: stage.label, value: stage.median_days }))} format={(value) => days(value)} />
        </CardContent>
      </Card>
    </div>
  );
}

function useScorecards() {
  return useQuery({ queryKey: ["procurement", "scorecards"], queryFn: () => api<Scorecards>("/api/v1/procurement/scorecards") });
}

function Makers() {
  const query = useScorecards();
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.isError || !query.data) return <Alert variant="destructive">{errorMessage(query.error, "Not available.")}</Alert>;
  const { rows, rule } = query.data.makers;
  // Types with more than one maker can be compared; the rest are listed compactly underneath.
  const counts = rows.reduce<Record<string, number>>((all, row) => ({ ...all, [row.type_name]: (all[row.type_name] ?? 0) + 1 }), {});
  const types = [...new Set(rows.map((row) => row.type_name))].filter((type) => counts[type] > 1).sort();
  const single = rows.filter((row) => counts[row.type_name] === 1).sort((a, b) => a.type_name.localeCompare(b.type_name));
  return (
    <div className="grid gap-4">
      <Alert><span><strong>Fair comparison:</strong> each maker is compared only with other makers of the same type of equipment, per year of service. {rule}</span></Alert>
      {!rows.length && <EmptyState>No equipment has its maker recorded yet. Add it on each equipment page under "Where it came from".</EmptyState>}
      {types.length > 0 && <h3 className="m-0 text-lg">Compared with other makers</h3>}
      <div className="grid gap-4 lg:grid-cols-2">
        {types.map((type) => (
          <Card key={type}>
            <CardHeader className="pb-2"><CardTitle className="text-base">{type}</CardTitle></CardHeader>
            <CardContent className="grid gap-3 pt-0 text-sm">
              {rows.filter((row) => row.type_name === type).map((row) => (
                <div key={row.maker_id} className="grid gap-1 border-b border-border pb-3 last:border-0 last:pb-0">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <strong>{row.maker}</strong>
                    <Badge variant={VERDICT[row.verdict]} className="normal-case">{row.verdict_words}</Badge>
                  </div>
                  <span className="text-muted-foreground">
                    {plural(row.units, "unit")}, {row.unit_years} years of service · <strong className="text-foreground">{row.failures}</strong> {row.failures === 1 ? "failure" : "failures"} from the equipment itself
                    {row.failures ? ` · about one every ${row.mtbf_years} unit-years` : ""}
                    {row.others_per_unit_year != null && (row.failures > 0 || row.others_per_unit_year > 0) ? ` · ${row.per_unit_year} a year per unit, against ${row.others_per_unit_year} for other makers` : ""}
                  </span>
                  {(row.early_failures > 0 || row.in_warranty_failures > 0) && (
                    <span className="text-warning">{row.early_failures} in the first year after fitting · {row.in_warranty_failures} while under warranty (could have been claimed)</span>
                  )}
                  {(row.no_cause > 0 || row.not_maker > 0) && (
                    <span className="text-xs text-muted-foreground">Not counted: {row.not_maker} with outside causes (settings, connections, power…){row.no_cause ? `, ${row.no_cause} with no cause recorded yet` : ""}.</span>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>
        ))}
      </div>
      {single.length > 0 && (
        <Card>
          <CardHeader className="pb-2"><CardTitle className="text-base">Only one maker recorded ({single.length} types)</CardTitle>
            <CardDescription>Nothing to compare with yet. Their record is still kept, ready for when a second maker's equipment is fitted.</CardDescription></CardHeader>
          <CardContent className="overflow-x-auto pt-0">
            <table className="w-full text-sm">
              <thead><tr className="border-b border-border text-left text-xs text-muted-foreground">
                <th className="py-1.5 font-semibold">Type</th><th className="font-semibold">Maker</th>
                <th className="text-right font-semibold">Units</th><th className="text-right font-semibold">Years of service</th>
                <th className="text-right font-semibold">Failures from the equipment</th><th className="text-right font-semibold">First year</th>
              </tr></thead>
              <tbody>
                {single.map((row) => (
                  <tr key={`${row.type_code}-${row.maker_id}`} className="border-b border-border last:border-0">
                    <td className="py-1.5">{row.type_name}</td><td>{row.maker}</td>
                    <td className="text-right tabular-nums">{row.units}</td><td className="text-right tabular-nums">{row.unit_years}</td>
                    <td className="text-right font-semibold tabular-nums">{row.failures}</td>
                    <td className={`text-right tabular-nums ${row.early_failures ? "font-semibold text-warning" : ""}`}>{row.early_failures}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
      <p className="m-0 text-xs text-muted-foreground">{query.data.note}</p>
    </div>
  );
}

function Suppliers() {
  const query = useScorecards();
  if (query.isLoading) return <Skeleton className="h-64" />;
  if (query.isError || !query.data) return <Alert variant="destructive">{errorMessage(query.error, "Not available.")}</Alert>;
  const { vendors, contractors, rule, note } = query.data;
  return (
    <div className="grid gap-4">
      <div className="grid gap-4 lg:grid-cols-2">
        {vendors.map((row) => (
          <Card key={row.id} aria-label={`Supplier ${row.name}`}>
            <CardHeader className="pb-2"><CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">{row.name}
              {!row.enough && <Badge variant="outline" className="normal-case">{row.note}</Badge>}
              {row.late_now > 0 && <Badge variant="destructive" className="normal-case">{row.late_now} late now</Badge>}
            </CardTitle><CardDescription>Supplier · {plural(row.orders, "order")}, {row.delivered} delivered</CardDescription></CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 pt-0 sm:grid-cols-4">
              <Stat label="Usual delivery" value={days(row.median_lead_days)} />
              <Stat label="On time" value={row.on_time_share == null ? "—" : `${Math.round(row.on_time_share * 100)}%`} hint={`${row.on_time} of ${row.with_promise} with a promised date`} />
              <Stat label="Arrived with a problem" value={row.problem_deliveries} hint="damaged, wrong or not working" />
              <Stat label="Failed soon after fitting" value={row.failed_soon} hint={`of ${row.fitted} fitted`} />
              {(row.claims_honoured + row.claims_refused) > 0 && <p className="col-span-full m-0 text-xs text-muted-foreground">Warranty claims: {row.claims_honoured} honoured, {row.claims_refused} refused.</p>}
            </CardContent>
          </Card>
        ))}
        {contractors.map((row) => (
          <Card key={row.id} aria-label={`Contractor ${row.name}`}>
            <CardHeader className="pb-2"><CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">{row.name}
              {!row.enough && <Badge variant="outline" className="normal-case">{row.note}</Badge>}</CardTitle>
              <CardDescription>Contractor · {plural(row.jobs, "job")} fitted, {plural(row.equipment_installed, "unit")} in service</CardDescription></CardHeader>
            <CardContent className="grid grid-cols-2 gap-2 pt-0">
              <Stat label="Came back within 30 days" value={row.came_back} hint={`of ${plural(row.jobs, "job")}`} />
              <Stat label="Usual time to fit after delivery" value={days(row.median_fit_days)} />
            </CardContent>
          </Card>
        ))}
      </div>
      {!vendors.length && !contractors.length && !query.data.no_orders_yet?.length && <EmptyState>No suppliers or contractors in the register yet.</EmptyState>}
      {(query.data.no_orders_yet?.length ?? 0) > 0 && (
        <p className="m-0 text-sm text-muted-foreground"><strong className="text-foreground">No orders recorded here yet:</strong> {query.data.no_orders_yet!.join(", ")}. They appear here with their first order or job recorded in this system.</p>
      )}
      <p className="m-0 text-xs text-muted-foreground">{rule} {note}</p>
    </div>
  );
}

function RegisterView() {
  const queryClient = useQueryClient();
  const register = useRegister();
  const [name, setName] = useState("");
  const [kinds, setKinds] = useState<string[]>([]);
  const [error, setError] = useState("");
  async function add() {
    setError("");
    try {
      await api("/api/v1/procurement/companies", { method: "POST", body: JSON.stringify({ name, kinds }) });
      setName(""); setKinds([]);
      toast.success("Added to the register.");
      await queryClient.invalidateQueries({ queryKey: ["procurement"] });
    } catch (reason) {
      setError(errorMessage(reason, "Not added."));
    }
  }
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-lg">Add a company</CardTitle>
          <CardDescription>One company can be a maker, a supplier and a contractor at once.</CardDescription></CardHeader>
        <CardContent className="grid gap-3">
          <Field label="Name"><Input value={name} onChange={(event) => setName(event.target.value)} /></Field>
          <div className="flex flex-wrap gap-3 text-sm" role="group" aria-label="What they are">
            {(register.data?.kinds ?? []).map((kind) => (
              <label key={kind.value} className="flex items-center gap-2 font-semibold">
                <input type="checkbox" className="size-4" checked={kinds.includes(kind.value)}
                  onChange={(event) => setKinds(event.target.checked ? [...kinds, kind.value] : kinds.filter((item) => item !== kind.value))} />
                {kind.label}
              </label>
            ))}
          </div>
          {error && <Alert variant="destructive">{error}</Alert>}
          <Button className="w-fit" disabled={name.trim().length < 2 || !kinds.length} onClick={() => void add()}>Add</Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-lg">The register ({register.data?.companies.length ?? 0})</CardTitle></CardHeader>
        <CardContent className="grid gap-1 pt-0 text-sm">
          {register.data?.companies.map((company) => (
            <div key={company.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border py-2 last:border-0">
              <strong>{company.name}</strong>
              <span className="flex gap-1">{company.kind_labels.map((label) => <Badge key={label} variant="outline" className="normal-case">{label}</Badge>)}</span>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
