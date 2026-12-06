"""Procurement: replacements from request to fitting, the supplier/maker/contractor register, and scorecards.

Standalone: orders are recorded here by hand (order reference as text). No SAP or purchasing system is
connected; that waits for ICT authorisation.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import db_dep
from app.deps import current_user
from app.models import Company, Equipment, Fault, Replacement, User, utc_datetime, utcnow
from app.services import notifications
from app.services.access import SECTION_ROLES, current_assignment, region_allows, require_equipment_scope, require_fault_scope, role_definition, role_key, user_region
from app.services.procurement import (
    CLAIMS, CONDITIONS, KINDS, OPEN_STATUSES, STAGES, add_history, companies_by_id, company_payload, equipment_origin,
    maker_scorecard, replacement_payload, supplier_scorecard, timeline, typical_stage_days,
)
from app.services.workspace import capabilities

router = APIRouter()


def abilities(user: User) -> set[str]:
    return set(capabilities(role_key(user), role_definition(user)["permissions"]))


def need(user: User, ability: str) -> set[str]:
    can = abilities(user)
    if ability not in can:
        raise HTTPException(status_code=403, detail="This role cannot do that here")
    return can


def in_scope(user: User, equipment: Equipment | None, item: Replacement | None = None) -> bool:
    """Section staff see their own section's (and region's) parts, and anything they asked for themselves."""
    if item is not None and item.requested_by_id == user.id:
        return True
    if role_key(user) not in SECTION_ROLES or equipment is None:
        return True
    return equipment.section == user.section and region_allows(user, equipment.region)


def load(db: Session, user: User, replacement_id: str) -> tuple[Replacement, Equipment]:
    item = db.get(Replacement, replacement_id)
    equipment = db.get(Equipment, item.equipment_id) if item else None
    if not item or not equipment or not in_scope(user, equipment, item):
        raise HTTPException(status_code=404, detail="Replacement not found")
    return item, equipment


def require_company(db: Session, company_id: str | None, kind: str, required: bool = False) -> str | None:
    if not company_id:
        if required:
            raise HTTPException(status_code=422, detail=f"Choose the {KINDS[kind].lower()}")
        return None
    company = db.get(Company, company_id)
    if not company or kind not in (company.kinds or "").split(","):
        raise HTTPException(status_code=422, detail=f"Choose a {KINDS[kind].lower()} from the register")
    return company.id


def people_with(db: Session, roles: tuple[str, ...], section: str | None = None, region: str | None = None) -> list[User]:
    people = db.scalars(select(User).where(User.role.in_(roles), User.active == 1)).all()
    return [person for person in people
            if (section is None or person.section == section)
            and (region is None or not user_region(person) or user_region(person) == region)]


def link(item: Replacement) -> str:
    return f"/supplies?item={item.id}"


def next_reference(db: Session) -> str:
    count = db.query(Replacement).count()
    while True:
        count += 1
        reference = f"RPL-{count:05d}"
        if not db.scalar(select(Replacement.id).where(Replacement.reference == reference)):
            return reference


def payload(db: Session, item: Replacement) -> dict:
    items = db.scalars(select(Replacement)).all()
    return replacement_payload(db, item, typical=typical_stage_days(items, db))


# --- reading ------------------------------------------------------------------------------------

@router.get("/api/v1/procurement/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """What is waiting (by step), and how long fault-to-replacement takes and where the time goes."""
    can = need(user, "supplies.view")
    items = db.scalars(select(Replacement).order_by(Replacement.requested_at.desc())).all()
    equipment = {row.id: row for row in db.scalars(select(Equipment))}
    mine = [item for item in items if in_scope(user, equipment.get(item.equipment_id), item)]
    typical = typical_stage_days(items, db)
    companies = companies_by_id(db)
    open_items = [replacement_payload(db, item, companies, typical) for item in mine if item.status in OPEN_STATUSES]
    recent = [replacement_payload(db, item, companies, typical) for item in mine if item.status not in OPEN_STATUSES][:10]
    # What this person can act on, first.
    act = {"REQUESTED": "supplies.approve", "APPROVED": "supplies.order", "ORDERED": "supplies.order", "DELIVERED": "supplies.fit"}
    for row in open_items:
        row["yours"] = act.get(row["status"], "") in can
    open_items.sort(key=lambda row: (not row["yours"], not row["slow"], -(row["days_in_stage"] or 0)))
    counts = {status: sum(1 for row in open_items if row["status"] == status) for status in OPEN_STATUSES}
    return {
        "open": open_items, "recent": recent, "counts": counts,
        "timeline": timeline(mine, db),
        "typical_days": typical,
        "stages": [{"key": key, "label": label, "description": description} for key, label, description in STAGES],
        "can": sorted(item for item in can if item.startswith("supplies.")),
    }


@router.get("/api/v1/procurement/scorecards")
def scorecards(user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.view")
    return {"makers": maker_scorecard(db), **supplier_scorecard(db),
            "note": "Illustrative: no maker, supplier or contractor in the demonstration data is a real company."}


@router.get("/api/v1/procurement/companies")
def companies(user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.view")
    rows = db.scalars(select(Company).order_by(Company.name)).all()
    return {"companies": [company_payload(row) for row in rows], "kinds": [{"value": k, "label": v} for k, v in KINDS.items()],
            "conditions": [{"value": k, "label": v} for k, v in CONDITIONS.items()],
            "claims": [{"value": k, "label": v} for k, v in CLAIMS.items()]}


@router.get("/api/v1/procurement/replacements")
def replacements(fault_id: str = "", equipment_id: str = "", user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """Parts for one fault or one piece of equipment (the fault page and the equipment page)."""
    if fault_id:
        fault = db.get(Fault, fault_id)
        if not fault:
            raise HTTPException(status_code=404, detail="Fault not found")
        require_fault_scope(user, fault)
        query = select(Replacement).where(Replacement.fault_id == fault_id)
    elif equipment_id:
        equipment = db.get(Equipment, equipment_id)
        if not equipment:
            raise HTTPException(status_code=404, detail="Equipment not found")
        require_equipment_scope(user, equipment)
        query = select(Replacement).where(Replacement.equipment_id == equipment_id)
    else:
        raise HTTPException(status_code=422, detail="Give a fault or a piece of equipment")
    items = db.scalars(select(Replacement)).all()
    typical = typical_stage_days(items, db)
    companies = companies_by_id(db)
    rows = db.scalars(query.order_by(Replacement.requested_at.desc())).all()
    return {"replacements": [replacement_payload(db, row, companies, typical) for row in rows],
            "can": sorted(item for item in abilities(user) if item.startswith("supplies."))}


@router.get("/api/v1/procurement/equipment/{equipment_id}")
def origin(equipment_id: str, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    equipment = db.get(Equipment, equipment_id)
    if not equipment:
        raise HTTPException(status_code=404, detail="Equipment not found")
    require_equipment_scope(user, equipment)
    can = abilities(user)
    can_edit = "supplies.origin" in can and (role_key(user) != "technician_ct" or equipment.section == user.section)
    return {**equipment_origin(db, equipment), "can_edit": can_edit}


# --- the register -------------------------------------------------------------------------------

class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kinds: list[str] = Field(min_length=1)
    country: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=1000)
    active: bool = True


def _check_kinds(kinds: list[str]) -> str:
    if any(kind not in KINDS for kind in kinds):
        raise HTTPException(status_code=422, detail="Choose maker, supplier or contractor")
    return ",".join(kind for kind in KINDS if kind in kinds)


@router.post("/api/v1/procurement/companies")
def add_company(body: CompanyIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.register")
    name = body.name.strip()
    if db.scalar(select(Company).where(Company.name == name)):
        raise HTTPException(status_code=409, detail="That name is already in the register")
    company = Company(id=f"CO-{uuid.uuid4().hex[:10]}", name=name, kinds=_check_kinds(body.kinds), country=body.country.strip(),
                      notes=body.notes.strip(), active=1 if body.active else 0)
    db.add(company)
    db.commit()
    return company_payload(company)


@router.patch("/api/v1/procurement/companies/{company_id}")
def edit_company(company_id: str, body: CompanyIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.register")
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Not in the register")
    name = body.name.strip()
    clash = db.scalar(select(Company).where(Company.name == name, Company.id != company_id))
    if clash:
        raise HTTPException(status_code=409, detail="That name is already in the register")
    company.name, company.kinds, company.country, company.notes = name, _check_kinds(body.kinds), body.country.strip(), body.notes.strip()
    company.active = 1 if body.active else 0
    db.commit()
    return company_payload(company)


class OriginIn(BaseModel):
    manufacturer_id: str | None = None
    model: str = Field(default="", max_length=120)
    supplier_id: str | None = None
    installer_id: str | None = None
    installed_on: date | None = None
    warranty_until: date | None = None


@router.put("/api/v1/procurement/equipment/{equipment_id}")
def set_origin(equipment_id: str, body: OriginIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """Who made, supplied and fitted this equipment, when, and until when it is under warranty."""
    need(user, "supplies.origin")
    equipment = db.get(Equipment, equipment_id)
    if not equipment:
        raise HTTPException(status_code=404, detail="Equipment not found")
    require_equipment_scope(user, equipment)
    if role_key(user) == "technician_ct" and equipment.section != user.section:
        raise HTTPException(status_code=403, detail="Only equipment your section looks after")
    if body.installed_on and body.installed_on > utcnow().date():
        raise HTTPException(status_code=422, detail="The installation date cannot be in the future")
    if body.installed_on and body.warranty_until and body.warranty_until < body.installed_on:
        raise HTTPException(status_code=422, detail="The warranty cannot end before installation")
    equipment.manufacturer_id = require_company(db, body.manufacturer_id, "MANUFACTURER")
    equipment.supplier_id = require_company(db, body.supplier_id, "VENDOR")
    equipment.installer_id = require_company(db, body.installer_id, "CONTRACTOR")
    if body.manufacturer_id:
        equipment.manufacturer = db.get(Company, body.manufacturer_id).name
    equipment.model = body.model.strip() or equipment.model
    equipment.installed_on = body.installed_on
    equipment.warranty_until = body.warranty_until
    db.commit()
    return {**equipment_origin(db, equipment), "can_edit": True}


# --- a replacement, step by step ------------------------------------------------------------------

class RequestIn(BaseModel):
    fault_id: str | None = None
    equipment_id: str | None = None
    item: str = Field(min_length=3, max_length=200)
    part_number: str = Field(default="", max_length=80)
    quantity: int = Field(default=1, ge=1, le=1000)
    whole_unit: bool = False
    reason: str = Field(default="", max_length=2000)


@router.post("/api/v1/procurement/replacements")
def request_replacement(body: RequestIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """Ask for a part (or a whole unit). Someone who may approve it gets it approved at once."""
    can = need(user, "supplies.request")
    fault = db.get(Fault, body.fault_id) if body.fault_id else None
    if body.fault_id and not fault:
        raise HTTPException(status_code=404, detail="Fault not found")
    if fault:
        require_fault_scope(user, fault)
    equipment = db.get(Equipment, fault.equipment_id if fault else (body.equipment_id or ""))
    if not equipment:
        raise HTTPException(status_code=422, detail="Choose the equipment")
    require_equipment_scope(user, equipment)
    now = utcnow()
    item = Replacement(id=f"RPL-{uuid.uuid4().hex[:12]}", reference=next_reference(db), fault_id=fault.id if fault else None,
                       equipment_id=equipment.id, item=body.item.strip(), part_number=body.part_number.strip(),
                       quantity=body.quantity, whole_unit=1 if body.whole_unit else 0, reason=body.reason.strip(),
                       status="REQUESTED", requested_by_id=user.id, requested_at=now, updated_at=now)
    add_history(item, user, "Asked for", now)
    approves_own = "supplies.approve" in can and (role_key(user) == "maintenance_manager" or equipment.section == user.section)
    if approves_own:
        item.status, item.approved_by_id, item.approved_at = "APPROVED", user.id, now
        add_history(item, user, "Approved", now)
    db.add(item)
    db.flush()
    where = f"{equipment.tag}{f' ({fault.reference})' if fault else ''}"
    if approves_own:
        notifications.notify(db, people_with(db, ("procurement_officer",)), "supplies", f"Part to order: {item.item}",
                             f"{where}. Approved by {user.display_name}.", link(item), exclude=user.id)
    else:
        approvers = people_with(db, ("technician_ct",), equipment.section, equipment.region or None)
        notifications.notify(db, approvers, "supplies", f"Part to approve: {item.item}",
                             f"{where}. Asked for by {user.display_name}.", link(item), exclude=user.id)
    db.commit()
    return payload(db, item)


class DecisionIn(BaseModel):
    note: str = Field(default="", max_length=1000)


@router.post("/api/v1/procurement/replacements/{replacement_id}/approve")
def approve(replacement_id: str, body: DecisionIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.approve")
    item, equipment = load(db, user, replacement_id)
    if role_key(user) != "maintenance_manager" and equipment.section != user.section:
        raise HTTPException(status_code=403, detail="Only parts for equipment your section looks after")
    if item.status != "REQUESTED":
        raise HTTPException(status_code=409, detail="This is no longer waiting for approval")
    now = utcnow()
    item.status, item.approved_by_id, item.approved_at, item.updated_at = "APPROVED", user.id, now, now
    add_history(item, user, "Approved" + (f": {body.note.strip()}" if body.note.strip() else ""), now)
    notifications.notify(db, [*people_with(db, ("procurement_officer",)), db.get(User, item.requested_by_id)], "supplies",
                         f"Part approved: {item.item}", f"{equipment.tag}. Approved by {user.display_name}.", link(item), exclude=user.id)
    db.commit()
    return payload(db, item)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/api/v1/procurement/replacements/{replacement_id}/cancel")
def cancel(replacement_id: str, body: CancelIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    can = abilities(user)
    item, _ = load(db, user, replacement_id)
    if item.status not in OPEN_STATUSES:
        raise HTTPException(status_code=409, detail="Already finished")
    if not (item.requested_by_id == user.id or can & {"supplies.approve", "supplies.order"}):
        raise HTTPException(status_code=403, detail="Only the person who asked, an approver or procurement")
    item.status, item.cancelled_reason, item.updated_at = "CANCELLED", body.reason.strip(), utcnow()
    add_history(item, user, f"Not needed: {body.reason.strip()}")
    notifications.notify(db, [db.get(User, item.requested_by_id)], "supplies", f"Part not needed: {item.item}", body.reason.strip(),
                         link(item), exclude=user.id)
    db.commit()
    return payload(db, item)


class OrderIn(BaseModel):
    vendor_id: str
    manufacturer_id: str | None = None
    order_reference: str = Field(default="", max_length=80)
    promised_on: date | None = None
    cost: float | None = Field(default=None, ge=0)
    warranty_months: int | None = Field(default=None, ge=0, le=240)


@router.post("/api/v1/procurement/replacements/{replacement_id}/order")
def order(replacement_id: str, body: OrderIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.order")
    item, equipment = load(db, user, replacement_id)
    if item.status != "APPROVED":
        raise HTTPException(status_code=409, detail="Only an approved part can be ordered")
    now = utcnow()
    if body.promised_on and body.promised_on < now.date():
        raise HTTPException(status_code=422, detail="The promised date cannot be in the past")
    item.vendor_id = require_company(db, body.vendor_id, "VENDOR", required=True)
    item.manufacturer_id = require_company(db, body.manufacturer_id, "MANUFACTURER")
    item.order_reference, item.promised_on, item.cost, item.warranty_months = (
        body.order_reference.strip(), body.promised_on, body.cost, body.warranty_months)
    item.status, item.ordered_by_id, item.ordered_at, item.updated_at = "ORDERED", user.id, now, now
    vendor = db.get(Company, item.vendor_id).name
    add_history(item, user, f"Ordered from {vendor}" + (f", promised by {body.promised_on.isoformat()}" if body.promised_on else ""), now)
    notifications.notify(db, [db.get(User, item.requested_by_id)], "supplies", f"Part ordered: {item.item}",
                         f"{equipment.tag}. From {vendor}" + (f", promised by {body.promised_on.isoformat()}." if body.promised_on else "."),
                         link(item), exclude=user.id)
    db.commit()
    return payload(db, item)


class DeliveryIn(BaseModel):
    condition: str
    note: str = Field(default="", max_length=1000)
    send_back: bool = False


@router.post("/api/v1/procurement/replacements/{replacement_id}/deliver")
def deliver(replacement_id: str, body: DeliveryIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """Record a delivery. If it arrived damaged, wrong or not working it can be sent back: it waits for delivery again."""
    need(user, "supplies.order")
    item, equipment = load(db, user, replacement_id)
    if item.status != "ORDERED":
        raise HTTPException(status_code=409, detail="Only an ordered part can be delivered")
    if body.condition not in CONDITIONS:
        raise HTTPException(status_code=422, detail="Say what condition it arrived in")
    now = utcnow()
    item.delivery_condition, item.updated_at = body.condition, now
    note = f": {body.note.strip()}" if body.note.strip() else ""
    if body.condition != "GOOD" and body.send_back:
        item.returns += 1
        add_history(item, user, f"{CONDITIONS[body.condition]}, sent back to the supplier{note}", now)
    else:
        item.status, item.delivered_at = "DELIVERED", now
        add_history(item, user, f"Delivered ({CONDITIONS[body.condition].lower()}){note}", now)
        fault = db.get(Fault, item.fault_id) if item.fault_id else None
        assignment = current_assignment(fault) if fault else None
        people = [db.get(User, item.requested_by_id)]
        if assignment and assignment.assigned_user_id:
            people.append(db.get(User, assignment.assigned_user_id))
        notifications.notify(db, people, "supplies", f"Part delivered: {item.item}", f"{equipment.tag}. Ready to fit.", link(item),
                             exclude=user.id)
    db.commit()
    return payload(db, item)


class FitIn(BaseModel):
    contractor_id: str | None = None
    fitted_at: datetime | None = None
    note: str = Field(default="", max_length=1000)


@router.post("/api/v1/procurement/replacements/{replacement_id}/fit")
def fit(replacement_id: str, body: FitIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    """Fitted, by us or by a contractor. A whole unit also changes where the equipment came from."""
    can = abilities(user)
    if not can & {"supplies.fit", "supplies.order"}:
        raise HTTPException(status_code=403, detail="This role cannot record fitting")
    item, equipment = load(db, user, replacement_id)
    if item.status != "DELIVERED":
        raise HTTPException(status_code=409, detail="Only a delivered part can be fitted")
    now = utcnow()
    fitted = utc_datetime(body.fitted_at or now)
    if fitted > now + timedelta(minutes=5) or (item.delivered_at and fitted < utc_datetime(item.delivered_at) - timedelta(minutes=1)):
        raise HTTPException(status_code=422, detail="The fitting time must be after delivery and not in the future")
    item.contractor_id = require_company(db, body.contractor_id, "CONTRACTOR")
    item.status, item.installed_at, item.installed_by_id, item.updated_at = "INSTALLED", fitted, user.id, now
    by = db.get(Company, item.contractor_id).name if item.contractor_id else user.display_name
    add_history(item, user, f"Fitted by {by}" + (f": {body.note.strip()}" if body.note.strip() else ""), now)
    if item.whole_unit:
        # A new unit: from now on the equipment's maker, supplier, fitter and warranty are the new ones.
        if item.manufacturer_id:
            equipment.manufacturer_id = item.manufacturer_id
            equipment.manufacturer = db.get(Company, item.manufacturer_id).name
        equipment.supplier_id = item.vendor_id or equipment.supplier_id
        equipment.installer_id = item.contractor_id
        equipment.installed_on = fitted.date()
        equipment.warranty_until = (fitted + timedelta(days=round(30.44 * item.warranty_months))).date() if item.warranty_months else None
    db.commit()
    return payload(db, item)


class ClaimIn(BaseModel):
    claim: str
    note: str = Field(default="", max_length=1000)


@router.post("/api/v1/procurement/replacements/{replacement_id}/warranty")
def warranty(replacement_id: str, body: ClaimIn, user: User = Depends(current_user), db: Session = Depends(db_dep)):
    need(user, "supplies.warranty")
    item, _ = load(db, user, replacement_id)
    if body.claim not in CLAIMS:
        raise HTTPException(status_code=422, detail="Choose claimed, honoured or refused")
    if not item.vendor_id:
        raise HTTPException(status_code=409, detail="Only an ordered part has a supplier to claim from")
    item.warranty_claim, item.updated_at = body.claim, utcnow()
    add_history(item, user, CLAIMS[body.claim] + (f": {body.note.strip()}" if body.note.strip() else ""))
    db.commit()
    return payload(db, item)
