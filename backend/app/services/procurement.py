"""Procurement: where equipment comes from, how replacements move, and who serves us well.

Three questions, each answered from the records, never from opinion:

1. Which makers' equipment works?  Failures per unit-year of service, compared only with other makers of
   the same type of equipment (a pump is never compared with a transmitter). Only failures whose recorded
   cause points at the equipment itself count against the maker (a part failed, wear, mechanical damage,
   a leak). Wrong settings, loose connections, power, communications, dirt and operating errors are not
   the maker's doing and are left out. Failures with no recorded cause are shown, not counted.
2. Which suppliers and contractors serve us well?  For suppliers: how long deliveries take, whether they
   arrive when promised, whether they arrive in working order, whether warranty claims are honoured, and
   whether what they supplied failed soon after it was fitted. For contractors: whether equipment they
   fitted came back with a fault within 30 days.
3. How long from fault to replacement, and where does the time go?  Each replacement keeps the time of
   every step, so the wait splits into: deciding a part is needed, approval, ordering, delivery, fitting.

Every figure says how many records are behind it; with too few, it says so instead of ranking anyone.
Illustrative only: no supplier, maker or contractor in the demonstration data is a real company.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from math import comb
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, Diagnosis, Equipment, Fault, Replacement, User, utc_datetime, utcnow
from app.services.catalogue import CAUSE_CATEGORIES, type_name, type_of

KINDS = {"MANUFACTURER": "Maker", "VENDOR": "Supplier", "CONTRACTOR": "Contractor"}
STATUS_LABELS = {
    "REQUESTED": "Waiting for approval", "APPROVED": "Approved: to order", "ORDERED": "Ordered: waiting for delivery",
    "DELIVERED": "Delivered: to fit", "INSTALLED": "Fitted", "CANCELLED": "Not needed",
}
OPEN_STATUSES = ("REQUESTED", "APPROVED", "ORDERED", "DELIVERED")
CONDITIONS = {
    "GOOD": "Arrived in good order", "DAMAGED": "Arrived damaged", "WRONG_ITEM": "Wrong item",
    "DEAD_ON_ARRIVAL": "Did not work when fitted",
}
CLAIMS = {"CLAIMED": "Warranty claim made", "HONOURED": "Warranty claim honoured", "REFUSED": "Warranty claim refused"}

# The wait between two steps. "diagnose" only applies when the replacement came from a fault.
STAGES = [
    ("diagnose", "Fault to request", "Finding out a part is needed"),
    ("approve", "Approval", "Waiting for approval"),
    ("order", "Ordering", "Approved, waiting for an order"),
    ("deliver", "Delivery", "Ordered, waiting for delivery"),
    ("install", "Fitting", "Delivered, waiting to be fitted"),
]
STAGE_OF_STATUS = {"REQUESTED": "approve", "APPROVED": "order", "ORDERED": "deliver", "DELIVERED": "install"}

# Causes that point at the equipment itself (count against the maker).
MAKER_CAUSES = {"component_failed", "wear", "mechanical_damage", "leak_seal"}
# Causes that point at how it was fitted or set up (count against the contractor who fitted it, soon after).
WORKMANSHIP_CAUSES = {"loose_connection", "setting"}

WINDOW_YEARS = 3
MIN_UNIT_YEARS = 3.0     # less service than this: too few to compare
MIN_FAILURES = 3         # a maker is called better or worse only with at least this many failures behind it
MIN_DELIVERIES = 3       # a supplier is judged only on at least this many deliveries
EARLY_DAYS = 365         # failure within a year of fitting: an early failure
SOON_AFTER_DAYS = 90     # a supplied part failing this soon after fitting counts against the supplier
CAME_BACK_DAYS = 30      # a contractor's work coming back this soon

SIGNIFICANCE = 0.05


def _binomial(k: int, n: int, p: float) -> float:
    return comb(n, k) * p ** k * (1 - p) ** (n - k)


def _tail_at_least(k: int, n: int, p: float) -> float:
    """Chance of this many failures or more landing on one maker, if makers did not differ."""
    return sum(_binomial(i, n, p) for i in range(k, n + 1))


def _tail_at_most(k: int, n: int, p: float) -> float:
    return sum(_binomial(i, n, p) for i in range(0, k + 1))


def _dt(value: datetime | None) -> datetime | None:
    return utc_datetime(value) if value else None


def _days(start: datetime | None, end: datetime | None) -> float | None:
    if not start or not end:
        return None
    return max((_dt(end) - _dt(start)).total_seconds() / 86400, 0.0)


def _median(values: list[float]) -> float | None:
    return round(median(values), 1) if values else None


def companies_by_id(db: Session) -> dict[str, Company]:
    return {item.id: item for item in db.scalars(select(Company))}


def kinds_of(company: Company) -> list[str]:
    return [kind for kind in (company.kinds or "").split(",") if kind]


def company_payload(company: Company) -> dict:
    kinds = kinds_of(company)
    return {"id": company.id, "name": company.name, "kinds": kinds, "kind_labels": [KINDS[k] for k in kinds if k in KINDS],
            "country": company.country, "notes": company.notes, "active": bool(company.active)}


def fault_causes(db: Session) -> dict[str, str]:
    """The recorded cause category of each fault (the latest diagnosis that has one)."""
    causes: dict[str, str] = {}
    rows = db.execute(select(Diagnosis.fault_id, Diagnosis.cause_category, Diagnosis.created_at).order_by(Diagnosis.created_at))
    for fault_id, cause, _ in rows:
        if cause:
            causes[fault_id] = cause
    return causes


def add_history(item: Replacement, actor: User | None, what: str, at: datetime | None = None) -> None:
    history = json.loads(item.history or "[]")
    history.append({"at": (at or utcnow()).isoformat(), "by": actor.display_name if actor else "", "what": what})
    item.history = json.dumps(history)


# --- one replacement ---------------------------------------------------------------------------

def stage_days(item: Replacement, fault: Fault | None) -> dict[str, float | None]:
    return {
        "diagnose": _days(fault.created_at, item.requested_at) if fault else None,
        "approve": _days(item.requested_at, item.approved_at),
        "order": _days(item.approved_at, item.ordered_at),
        "deliver": _days(item.ordered_at, item.delivered_at),
        "install": _days(item.delivered_at, item.installed_at),
    }


def since_in_stage(item: Replacement) -> datetime | None:
    return {"REQUESTED": item.requested_at, "APPROVED": item.approved_at, "ORDERED": item.ordered_at,
            "DELIVERED": item.delivered_at}.get(item.status)


def replacement_payload(db: Session, item: Replacement, companies: dict[str, Company] | None = None,
                        typical: dict[str, float | None] | None = None, today: date | None = None) -> dict:
    companies = companies if companies is not None else companies_by_id(db)
    today = today or utcnow().date()
    equipment = db.get(Equipment, item.equipment_id)
    fault = db.get(Fault, item.fault_id) if item.fault_id else None
    stage = STAGE_OF_STATUS.get(item.status)
    since = since_in_stage(item)
    waiting = _days(since, utcnow()) if since else None
    usual = (typical or {}).get(stage) if stage else None
    overdue_promise = bool(item.status == "ORDERED" and item.promised_on and item.promised_on < today)
    # Waiting much longer than this step usually takes (or past the supplier's promised date).
    slow = bool(overdue_promise or (waiting is not None and usual is not None and waiting > max(usual * 1.5, usual + 2)))
    name = lambda company_id: companies[company_id].name if company_id in companies else ""  # noqa: E731
    person = lambda user_id: (db.get(User, user_id).display_name if user_id and db.get(User, user_id) else "")  # noqa: E731
    total = _days(fault.created_at if fault else item.requested_at, item.installed_at)
    return {
        "id": item.id, "reference": item.reference, "status": item.status, "status_label": STATUS_LABELS.get(item.status, item.status),
        "item": item.item, "part_number": item.part_number, "quantity": item.quantity, "whole_unit": bool(item.whole_unit),
        "reason": item.reason,
        "equipment": {"id": equipment.id, "tag": equipment.tag, "name": equipment.name, "section": equipment.section,
                      "region": equipment.region} if equipment else None,
        "fault": {"id": fault.id, "reference": fault.reference, "status": fault.status} if fault else None,
        "requested_by": person(item.requested_by_id), "requested_at": item.requested_at,
        "approved_by": person(item.approved_by_id), "approved_at": item.approved_at,
        "ordered_at": item.ordered_at, "order_reference": item.order_reference,
        "vendor": name(item.vendor_id), "vendor_id": item.vendor_id,
        "manufacturer": name(item.manufacturer_id), "manufacturer_id": item.manufacturer_id,
        "promised_on": item.promised_on, "overdue_promise": overdue_promise,
        "cost": item.cost, "warranty_months": item.warranty_months,
        "delivered_at": item.delivered_at, "delivery_condition": item.delivery_condition,
        "delivery_condition_label": CONDITIONS.get(item.delivery_condition, ""), "returns": item.returns,
        "installed_at": item.installed_at, "installed_by": person(item.installed_by_id),
        "contractor": name(item.contractor_id),
        "warranty_claim": item.warranty_claim, "warranty_claim_label": CLAIMS.get(item.warranty_claim, ""),
        "cancelled_reason": item.cancelled_reason,
        "stage": stage, "stage_label": next((label for key, _, label in STAGES if key == stage), ""),
        "days_in_stage": round(waiting, 1) if waiting is not None else None,
        "usual_days": usual, "slow": slow,
        "total_days": round(total, 1) if total is not None and item.status == "INSTALLED" else None,
        "stage_days": {key: (round(value, 1) if value is not None else None) for key, value in stage_days(item, fault).items()},
        "history": json.loads(item.history or "[]"),
    }


# --- fault to replacement -----------------------------------------------------------------------

def timeline(items: list[Replacement], db: Session, since_days: int = 365) -> dict:
    """Fitted replacements of the last year that came from a fault: how long, and which step took the time."""
    cutoff = utcnow() - timedelta(days=since_days)
    per_stage: dict[str, list[float]] = defaultdict(list)
    totals: list[float] = []
    for item in items:
        if item.status != "INSTALLED" or not item.fault_id or not item.installed_at or _dt(item.installed_at) < cutoff:
            continue
        fault = db.get(Fault, item.fault_id)
        if not fault:
            continue
        days = stage_days(item, fault)
        if any(value is None for value in days.values()):
            continue  # an older record without every step's time
        for key, value in days.items():
            per_stage[key].append(value)
        totals.append(_days(fault.created_at, item.installed_at) or 0.0)
    stages = []
    for key, label, description in STAGES:
        value = _median(per_stage[key])
        stages.append({"key": key, "label": label, "description": description, "median_days": value})
    stage_sum = sum(item["median_days"] or 0 for item in stages)
    for item in stages:
        item["share"] = round((item["median_days"] or 0) / stage_sum, 3) if stage_sum else 0
    slowest = max(stages, key=lambda item: item["median_days"] or 0) if totals else None
    return {
        "count": len(totals),
        "median_total_days": _median(totals),
        "stages": stages,
        "slowest": {"key": slowest["key"], "label": slowest["label"], "description": slowest["description"],
                    "median_days": slowest["median_days"], "share": slowest["share"]} if slowest else None,
        "too_few": len(totals) < 5,
        "rule": "Fitted replacements of the last 12 months that came from a fault. Medians, so one very late order does not "
                "hide the usual picture. The clock stops when the part is fitted; the equipment may have been working "
                "again earlier on a temporary fix.",
    }


def typical_stage_days(items: list[Replacement], db: Session) -> dict[str, float | None]:
    per_stage: dict[str, list[float]] = defaultdict(list)
    for item in items:
        if item.status != "INSTALLED":
            continue
        fault = db.get(Fault, item.fault_id) if item.fault_id else None
        for key, value in stage_days(item, fault).items():
            if value is not None:
                per_stage[key].append(value)
    return {key: _median(per_stage[key]) for key, _, _ in STAGES}


# --- makers -------------------------------------------------------------------------------------

def maker_scorecard(db: Session, today: date | None = None) -> dict:
    today = today or utcnow().date()
    window_start = today - timedelta(days=round(365.25 * WINDOW_YEARS))
    companies = companies_by_id(db)
    causes = fault_causes(db)
    faults_by_equipment: dict[str, list[Fault]] = defaultdict(list)
    for fault in db.scalars(select(Fault).where(Fault.created_at >= datetime.combine(window_start, datetime.min.time()))):
        faults_by_equipment[fault.equipment_id].append(fault)

    # (type, maker) -> totals
    cells: dict[tuple[str, str], dict] = defaultdict(lambda: {"units": 0, "unit_years": 0.0, "failures": 0, "early": 0,
                                                             "in_warranty": 0, "no_cause": 0, "not_maker": 0})
    for equipment in db.scalars(select(Equipment).where(Equipment.manufacturer_id.is_not(None))):
        if equipment.manufacturer_id not in companies:
            continue
        start = max(equipment.installed_on or window_start, window_start)
        years = (today - start).days / 365.25
        if years <= 0:
            continue
        cell = cells[(type_of(equipment.tag), equipment.manufacturer_id)]
        cell["units"] += 1
        cell["unit_years"] += years
        for fault in faults_by_equipment.get(equipment.id, []):
            when = _dt(fault.created_at).date()
            if when < start:
                continue
            cause = causes.get(fault.id, "")
            if not cause or cause == "not_found":
                cell["no_cause"] += 1
                continue
            if cause not in MAKER_CAUSES:
                cell["not_maker"] += 1
                continue
            cell["failures"] += 1
            if equipment.installed_on and (when - equipment.installed_on).days <= EARLY_DAYS:
                cell["early"] += 1
            if equipment.warranty_until and when <= equipment.warranty_until:
                cell["in_warranty"] += 1

    by_type: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for (type_code, maker_id), cell in cells.items():
        by_type[type_code].append((maker_id, cell))

    rows = []
    for type_code, makers in by_type.items():
        type_failures = sum(cell["failures"] for _, cell in makers)
        type_years = sum(cell["unit_years"] for _, cell in makers)
        for maker_id, cell in makers:
            rate = cell["failures"] / cell["unit_years"] if cell["unit_years"] else 0.0
            others_failures = type_failures - cell["failures"]
            others_years = type_years - cell["unit_years"]
            others_rate = others_failures / others_years if others_years > 0 else None
            ratio = round(rate / others_rate, 2) if others_rate else None
            # If makers did not differ, each failure would land on this maker with probability = its share of the
            # service years. Called better or worse only when the actual split would be unlikely by chance (< 5%).
            total = cell["failures"] + others_failures
            share = cell["unit_years"] / type_years if type_years else 0
            if cell["unit_years"] < MIN_UNIT_YEARS:
                verdict, words = "TOO_FEW", "Too little service yet to compare"
            elif len(makers) == 1:
                verdict, words = "ONLY", "The only maker of this type here: nothing to compare with"
            elif others_years < MIN_UNIT_YEARS:
                verdict, words = "TOO_FEW", "Too little service from other makers to compare"
            elif cell["failures"] >= MIN_FAILURES and _tail_at_least(cell["failures"], total, share) < SIGNIFICANCE:
                verdict, words = "WORSE", "Fails more often than other makers of this type"
            elif total >= MIN_FAILURES and _tail_at_most(cell["failures"], total, share) < SIGNIFICANCE:
                verdict, words = "BETTER", "Fails less often than other makers of this type"
            else:
                verdict, words = "SIMILAR", "No clear difference from other makers yet"
            rows.append({
                "type_code": type_code, "type_name": type_name(type_code),
                "maker_id": maker_id, "maker": companies[maker_id].name,
                "units": cell["units"], "unit_years": round(cell["unit_years"], 1),
                "failures": cell["failures"], "per_unit_year": round(rate, 2),
                "others_per_unit_year": round(others_rate, 2) if others_rate is not None else None,
                "ratio": ratio,
                "mtbf_years": round(cell["unit_years"] / cell["failures"], 1) if cell["failures"] else None,
                "early_failures": cell["early"], "in_warranty_failures": cell["in_warranty"],
                "no_cause": cell["no_cause"], "not_maker": cell["not_maker"],
                "verdict": verdict, "verdict_words": words,
            })
    order = {"WORSE": 0, "BETTER": 1, "SIMILAR": 2, "ONLY": 3, "TOO_FEW": 4}
    rows.sort(key=lambda row: (order[row["verdict"]], row["type_name"], -row["per_unit_year"]))
    return {
        "rows": rows,
        "window_years": WINDOW_YEARS,
        "counted_causes": [CAUSE_CATEGORIES[key] for key in sorted(MAKER_CAUSES)],
        "rule": (f"Last {WINDOW_YEARS} years. Failures per unit-year of service, compared only with other makers of the same "
                 "type. Counted against the maker: " + ", ".join(CAUSE_CATEGORIES[key].lower() for key in sorted(MAKER_CAUSES))
                 + ". Not counted: settings, connections, power, communications, dirt and operating errors. "
                 f"Called better or worse only with at least {MIN_FAILURES} failures and {MIN_UNIT_YEARS:g} unit-years behind it, "
                 "and only when the difference is very unlikely to be chance (less than 1 in 20). "
                 f"An early failure is within {EARLY_DAYS} days of fitting."),
    }


# --- suppliers and contractors -----------------------------------------------------------------

def _failed_soon(db: Session, equipment_id: str, after: datetime, days: int, causes: dict[str, str], counted: set[str] | None) -> bool:
    end = _dt(after) + timedelta(days=days)
    for fault in db.scalars(select(Fault).where(Fault.equipment_id == equipment_id)):
        when = _dt(fault.created_at)
        if _dt(after) < when <= end:
            cause = causes.get(fault.id, "")
            if counted is None:
                if cause != "external":
                    return True
            elif cause in counted:
                return True
    return False


def supplier_scorecard(db: Session, today: date | None = None) -> dict:
    today = today or utcnow().date()
    companies = companies_by_id(db)
    causes = fault_causes(db)
    items = db.scalars(select(Replacement).where(Replacement.status != "CANCELLED")).all()
    vendors = []
    contractors = []
    unused = []  # registered, nothing ordered from or fitted by them yet: named once, not shown as empty cards
    for company in companies.values():
        kinds = kinds_of(company)
        if "VENDOR" in kinds:
            mine = [item for item in items if item.vendor_id == company.id and item.ordered_at]
            delivered = [item for item in mine if item.delivered_at]
            leads = [_days(item.ordered_at, item.delivered_at) for item in delivered]
            promised = [item for item in delivered if item.promised_on]
            on_time = [item for item in promised if _dt(item.delivered_at).date() <= item.promised_on]
            problems = [item for item in delivered if item.returns or item.delivery_condition not in ("", "GOOD")]
            fitted = [item for item in mine if item.installed_at]
            failed_soon = [item for item in fitted
                           if _failed_soon(db, item.equipment_id, item.installed_at, SOON_AFTER_DAYS, causes, MAKER_CAUSES)]
            claims = [item for item in mine if item.warranty_claim in ("HONOURED", "REFUSED")]
            late_now = [item for item in mine if item.status == "ORDERED" and item.promised_on and item.promised_on < today]
            enough = len(delivered) >= MIN_DELIVERIES
            if not mine:
                if "CONTRACTOR" not in kinds:
                    unused.append(company.name)
                continue
            vendors.append({
                "id": company.id, "name": company.name, "orders": len(mine), "delivered": len(delivered),
                "median_lead_days": _median([value for value in leads if value is not None]),
                "on_time": len(on_time), "with_promise": len(promised),
                "on_time_share": round(len(on_time) / len(promised), 2) if promised else None,
                "problem_deliveries": len(problems),
                "failed_soon": len(failed_soon), "fitted": len(fitted),
                "claims_honoured": sum(1 for item in claims if item.warranty_claim == "HONOURED"),
                "claims_refused": sum(1 for item in claims if item.warranty_claim == "REFUSED"),
                "late_now": len(late_now),
                "enough": enough,
                "note": "" if enough else ("Nothing delivered yet" if not delivered
                                           else f"Only {_count(len(delivered), 'delivery', 'deliveries')}: too few to judge"),
            })
        if "CONTRACTOR" in kinds:
            mine = [item for item in items if item.contractor_id == company.id and item.installed_at]
            came_back = [item for item in mine
                         if _failed_soon(db, item.equipment_id, item.installed_at, CAME_BACK_DAYS, causes, None)]
            fit_days = [_days(item.delivered_at, item.installed_at) for item in mine if item.delivered_at]
            units = db.query(Equipment).filter(Equipment.installer_id == company.id).count()
            enough = len(mine) >= MIN_DELIVERIES
            if not mine and not units:
                unused.append(company.name)
                continue
            contractors.append({
                "id": company.id, "name": company.name, "jobs": len(mine), "came_back": len(came_back),
                "median_fit_days": _median([value for value in fit_days if value is not None]),
                "equipment_installed": units, "enough": enough,
                "note": "" if enough else ("No jobs recorded yet" if not mine else f"Only {_count(len(mine), 'job')}: too few to judge"),
            })
    vendors.sort(key=lambda row: (not row["enough"], -(row["on_time_share"] or 0), row["name"]))
    contractors.sort(key=lambda row: (not row["enough"], row["came_back"], row["name"]))
    return {
        "vendors": vendors, "contractors": contractors, "no_orders_yet": sorted(set(unused)),
        "rule": (f"Suppliers: delivery time from order to arrival; on time means by the date they promised; problems are "
                 f"deliveries that arrived damaged, wrong or not working; 'failed soon' means the part they supplied failed "
                 f"within {SOON_AFTER_DAYS} days of fitting from a cause in the equipment itself. Contractors: equipment they "
                 f"fitted that had a fault within {CAME_BACK_DAYS} days (operating errors not counted). "
                 f"Judged only with at least {MIN_DELIVERIES} records."),
    }


def _count(number: int, one: str, many: str | None = None) -> str:
    return f"{number} {one if number == 1 else (many or one + 's')}"


def equipment_origin(db: Session, equipment: Equipment, today: date | None = None) -> dict:
    today = today or utcnow().date()
    companies = companies_by_id(db)
    name = lambda company_id: companies[company_id].name if company_id in companies else ""  # noqa: E731
    in_warranty = bool(equipment.warranty_until and equipment.warranty_until >= today)
    return {
        "manufacturer_id": equipment.manufacturer_id, "manufacturer": name(equipment.manufacturer_id) or "",
        "model": equipment.model if equipment.model != "Demo Model" else "",
        "supplier_id": equipment.supplier_id, "supplier": name(equipment.supplier_id),
        "installer_id": equipment.installer_id, "installer": name(equipment.installer_id),
        "installed_on": equipment.installed_on, "warranty_until": equipment.warranty_until, "in_warranty": in_warranty,
        "age_years": round((today - equipment.installed_on).days / 365.25, 1) if equipment.installed_on else None,
    }
