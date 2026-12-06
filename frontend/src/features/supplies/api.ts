/** Procurement shapes, as the API sends them (backend/app/services/procurement.py). */
export type Step = { at: string; by: string; what: string };

export type Replacement = {
  id: string; reference: string; status: string; status_label: string;
  item: string; part_number: string; quantity: number; whole_unit: boolean; reason: string;
  equipment: { id: string; tag: string; name: string; section: string; region: string } | null;
  fault: { id: string; reference: string; status: string } | null;
  requested_by: string; requested_at: string; approved_by: string; approved_at: string | null;
  ordered_at: string | null; order_reference: string; vendor: string; vendor_id: string | null;
  manufacturer: string; manufacturer_id: string | null; promised_on: string | null; overdue_promise: boolean;
  cost: number | null; warranty_months: number | null;
  delivered_at: string | null; delivery_condition: string; delivery_condition_label: string; returns: number;
  installed_at: string | null; installed_by: string; contractor: string;
  warranty_claim: string; warranty_claim_label: string; cancelled_reason: string;
  stage: string | null; stage_label: string; days_in_stage: number | null; usual_days: number | null; slow: boolean;
  total_days: number | null; stage_days: Record<string, number | null>; history: Step[]; yours?: boolean;
};

export type Company = { id: string; name: string; kinds: string[]; kind_labels: string[]; country: string; notes: string; active: boolean };
export type Option = { value: string; label: string };
export type Register = { companies: Company[]; kinds: Option[]; conditions: Option[]; claims: Option[] };

export type Timeline = {
  count: number; median_total_days: number | null; too_few: boolean; rule: string;
  stages: Array<{ key: string; label: string; description: string; median_days: number | null; share: number }>;
  slowest: { key: string; label: string; description: string; median_days: number | null; share: number } | null;
};

export type Overview = {
  open: Replacement[]; recent: Replacement[]; counts: Record<string, number>; timeline: Timeline;
  typical_days: Record<string, number | null>; can: string[];
  stages: Array<{ key: string; label: string; description: string }>;
};

export type MakerRow = {
  type_code: string; type_name: string; maker_id: string; maker: string; units: number; unit_years: number;
  failures: number; per_unit_year: number; others_per_unit_year: number | null; ratio: number | null; mtbf_years: number | null;
  early_failures: number; in_warranty_failures: number; no_cause: number; not_maker: number;
  verdict: "WORSE" | "BETTER" | "SIMILAR" | "ONLY" | "TOO_FEW"; verdict_words: string;
};
export type VendorRow = {
  id: string; name: string; orders: number; delivered: number; median_lead_days: number | null; on_time: number; with_promise: number;
  on_time_share: number | null; problem_deliveries: number; failed_soon: number; fitted: number; claims_honoured: number;
  claims_refused: number; late_now: number; enough: boolean; note: string;
};
export type ContractorRow = { id: string; name: string; jobs: number; came_back: number; median_fit_days: number | null; equipment_installed: number; enough: boolean; note: string };
export type Scorecards = { makers: { rows: MakerRow[]; rule: string; window_years: number }; vendors: VendorRow[]; contractors: ContractorRow[]; no_orders_yet?: string[]; rule: string; note: string };

/** "1 order", "3 orders", "1 delivery", "0 deliveries". */
export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}

export type Origin = {
  manufacturer_id: string | null; manufacturer: string; model: string; supplier_id: string | null; supplier: string;
  installer_id: string | null; installer: string; installed_on: string | null; warranty_until: string | null; in_warranty: boolean;
  age_years: number | null; can_edit: boolean;
};

export const STEPS = [
  { status: "REQUESTED", label: "Asked for" },
  { status: "APPROVED", label: "Approved" },
  { status: "ORDERED", label: "Ordered" },
  { status: "DELIVERED", label: "Delivered" },
  { status: "INSTALLED", label: "Fitted" },
];

export const days = (value: number | null | undefined) =>
  value == null ? "—" : value < 1 ? `${Math.max(Math.round(value * 24), 1)} h` : `${value.toFixed(value < 10 ? 1 : 0)} days`;

export const shortDate = (value: string | null | undefined) =>
  value ? new Date(value).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
