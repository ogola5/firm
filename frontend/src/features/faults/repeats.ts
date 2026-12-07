import { api } from "../../offline/api";

/** An earlier breakdown, as the repeat check describes it (see GET /faults/{id}/repeat). */
export type EarlierFault = {
  id: string;
  reference: string;
  equipment_tag: string;
  equipment_name: string;
  symptom: string;
  reported_at: string;
  days_ago: number;
  status: string;
  why: string;
  /** Only on possible-repeats answers. */
  equipment_id?: string;
  /** Possible-repeats may say who fixed it. */
  fixed_by?: string[] | string;
};

export type LastTime = EarlierFault & {
  fixed_by: string[];
  fixed_by_ids: string[];
  helpers: string[];
  cause: string;
  worked: string[];
  did_not_work: string[];
  hours_to_restore: number | null;
  procedure: { id: string; reference: string; title: string } | null;
};

export type RepeatLayerKind = "same_fault" | "same_equipment" | "same_system" | "linked";

export type RepeatInfo = {
  is_repeat: boolean;
  headline: string;
  came_back_after_fix: { days: number; fixed_by: string; reference: string } | null;
  layers: Array<{ kind: RepeatLayerKind; label: string; faults: EarlierFault[] }>;
  last_time: LastTime | null;
};

/** The repeat check for one fault. Any failure (offline, older server) means "nothing to show". */
export async function fetchRepeat(faultId: string): Promise<RepeatInfo | null> {
  try {
    const answer = await api<RepeatInfo>(`/api/v1/faults/${encodeURIComponent(faultId)}/repeat`);
    return answer && typeof answer === "object" ? answer : null;
  } catch {
    return null;
  }
}

/** Earlier faults the words most likely describe, for the reporter to recognise. Failure means none. */
export async function fetchPossibleRepeats(words: string, equipmentId?: string | null): Promise<EarlierFault[]> {
  if (words.trim().length < 3 && !equipmentId) return [];
  const params = new URLSearchParams({ q: words.trim() });
  if (equipmentId) params.set("equipment_id", equipmentId);
  try {
    const answer = await api<EarlierFault[]>(`/api/v1/intelligence/possible-repeats?${params.toString()}`);
    return Array.isArray(answer) ? answer.slice(0, 3) : [];
  } catch {
    return [];
  }
}

/** "today", "yesterday", "5 days ago". */
export function daysAgo(days: number | null | undefined): string {
  const value = Math.max(0, Math.round(Number(days ?? 0)));
  if (value === 0) return "today";
  if (value === 1) return "yesterday";
  return `${value} days ago`;
}

/** "Demo PT", "Demo PT and Demo ST", "A, B and C". */
export function nameList(names: string[]): string {
  const clean = names.filter(Boolean);
  if (clean.length <= 1) return clean[0] ?? "";
  return `${clean.slice(0, -1).join(", ")} and ${clean[clean.length - 1]}`;
}

/** "40 minutes", "3 hours", "2 days". */
export function durationWords(hours: number | null | undefined): string {
  if (hours == null || !Number.isFinite(hours) || hours < 0) return "";
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} minutes`;
  if (hours < 48) {
    const rounded = Math.round(hours * 2) / 2;
    return `${rounded} ${rounded === 1 ? "hour" : "hours"}`;
  }
  return `${Math.round(hours / 24)} days`;
}

export function faultLink(faultId: string): string {
  return `/faults?mode=history&fault=${encodeURIComponent(faultId)}`;
}

/** Who fixed it, from either shape possible-repeats may send. */
export function fixedByWords(item: EarlierFault): string {
  const value = item.fixed_by;
  if (Array.isArray(value)) return nameList(value);
  return typeof value === "string" ? value : "";
}
