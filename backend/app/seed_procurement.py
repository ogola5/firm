"""Illustrative procurement data: makers, suppliers and a contractor (none is a real company), where each piece
of equipment came from, and replacements at every step. Safe to run on any database: it only adds what is missing
and only links to faults that exist.
"""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.models import Company, Equipment, Fault, Intervention, Replacement, utc_datetime, utcnow
from app.services.catalogue import type_of

COMPANIES = [
    ("CO-ALPHA", "Alpha Pumps (illustrative)", "MANUFACTURER,VENDOR"),
    ("CO-OMEGA", "Omega Pump Works (illustrative)", "MANUFACTURER"),
    ("CO-BETA", "Beta Valves and Actuators (illustrative)", "MANUFACTURER"),
    ("CO-GAMMA", "Gamma Instruments (illustrative)", "MANUFACTURER"),
    ("CO-ZETA", "Zeta Instruments (illustrative)", "MANUFACTURER"),
    ("CO-DELTA", "Delta Drives and Controls (illustrative)", "MANUFACTURER"),
    ("CO-COAST", "Coastline Engineering Supplies (illustrative)", "VENDOR"),
    ("CO-HIGHLAND", "Highland Industrial Supplies (illustrative)", "VENDOR"),
    ("CO-EPSILON", "Epsilon Installations (illustrative)", "CONTRACTOR"),
]

# Maker by equipment tag; anything not listed by type below.
MAKER_BY_TAG = {"11-P-601": "CO-OMEGA", "11-P-501": "CO-OMEGA", "FT-101": "CO-ZETA", "11-LT-501": "CO-ZETA"}
MAKER_BY_TYPE = {
    "PUMP": "CO-ALPHA", "MOV": "CO-BETA", "CV": "CO-BETA", "LT": "CO-GAMMA", "PT": "CO-GAMMA", "TT": "CO-GAMMA",
    "FT": "CO-GAMMA", "VFD": "CO-DELTA", "PLC": "CO-DELTA", "RTU": "CO-DELTA", "RAD": "CO-DELTA", "HMI": "CO-DELTA",
    "FC": "CO-DELTA", "VMS": "CO-DELTA",
}

# Open replacements, one at each step: (fault id, item, part number, whole unit, status, vendor, maker, days ago).
OPEN = [
    ("FAULT-00006", "Strainer basket and gasket set", "SB-150-G", False, "REQUESTED", None, None, 1),
    ("FAULT-00005", "RTU 24 V power supply module", "PSU-24-10", False, "ORDERED", "CO-HIGHLAND", "CO-DELTA", 12),
    ("FAULT-00004", "Level transmitter (complete unit)", "LT-RAD-200", True, "DELIVERED", "CO-COAST", "CO-GAMMA", 9),
]


def _history(*steps: tuple[object, str, str]) -> str:
    return json.dumps([{"at": utc_datetime(at).isoformat(), "by": by, "what": what} for at, by, what in steps])


def seed_procurement(db) -> None:
    if db.get(Company, "CO-ALPHA"):
        return
    now = utcnow()
    today = now.date()
    for company_id, name, kinds in COMPANIES:
        db.add(Company(id=company_id, name=name, kinds=kinds, country="Illustrative",
                       notes="Demonstration only; not a real company.", created_at=now))
    db.flush()

    # Where each piece of equipment came from.
    for index, equipment in enumerate(db.scalars(select(Equipment).order_by(Equipment.id))):
        if equipment.category == "Unconfirmed":
            continue
        maker = MAKER_BY_TAG.get(equipment.tag) or MAKER_BY_TYPE.get(type_of(equipment.tag))
        if not maker:
            continue  # left for someone to fill in: not every record is complete
        name = next(item[1] for item in COMPANIES if item[0] == maker)
        installed = today - timedelta(days=365 * (2 + (index * 3) % 7) + index * 11)
        equipment.manufacturer_id, equipment.manufacturer = maker, name
        equipment.supplier_id = "CO-COAST" if equipment.station in ("PS01", "DEPOT01") else ("CO-ALPHA" if maker == "CO-ALPHA" else "CO-HIGHLAND")
        equipment.installer_id = "CO-EPSILON" if index % 3 == 0 else None
        equipment.installed_on = installed
        equipment.warranty_until = installed + timedelta(days=730)
    db.flush()

    count = 0

    def reference() -> str:
        nonlocal count
        count += 1
        return f"RPL-{count:05d}"

    # Open ones, waiting at each step.
    for fault_id, item, part, whole, status, vendor, maker, days_ago in OPEN:
        fault = db.get(Fault, fault_id)
        if not fault or fault.status in ("RESTORED", "CLOSED"):
            continue
        slug = fault.equipment.section.lower().replace(" ", "-")
        asked = now - timedelta(days=days_ago)
        rpl = Replacement(id=f"RPL-DEMO-{count + 1:03d}", reference=reference(), fault_id=fault.id, equipment_id=fault.equipment_id,
                          item=item, part_number=part, quantity=1, whole_unit=1 if whole else 0,
                          reason="Found worn beyond repair during the visit." if not whole else "Unit failed; a like-for-like replacement is needed.",
                          status=status, requested_by_id=f"USER-pt-{slug}", requested_at=asked, updated_at=now)
        steps = [(asked, "Demo technician", "Asked for")]
        if status in ("ORDERED", "DELIVERED"):
            rpl.approved_by_id, rpl.approved_at = f"USER-ct-{slug}", asked + timedelta(hours=20)
            rpl.ordered_by_id, rpl.ordered_at = "USER-procurement", asked + timedelta(days=2)
            rpl.vendor_id, rpl.manufacturer_id, rpl.order_reference = vendor, maker, f"ILL-PO-{4100 + count}"
            rpl.warranty_months = 12
            steps += [(rpl.approved_at, "Demo Chief Technician", "Approved"), (rpl.ordered_at, "Demo Procurement Officer", "Ordered")]
            if status == "ORDERED":
                rpl.promised_on = (asked + timedelta(days=9)).date()  # promised three days ago: now late
            else:
                rpl.promised_on = (asked + timedelta(days=10)).date()
                rpl.delivered_at, rpl.delivery_condition = asked + timedelta(days=7), "GOOD"
                steps.append((rpl.delivered_at, "Demo Procurement Officer", "Delivered (arrived in good order)"))
        rpl.history = _history(*steps)
        db.add(rpl)
    db.flush()

    # Finished ones: parts that were replaced in past fixes, ordered from different suppliers.
    finished = db.scalars(
        select(Fault).join(Intervention, Intervention.fault_id == Fault.id)
        .where(Fault.status.in_(("RESTORED", "CLOSED")), Intervention.action_type == "replace", Intervention.outcome == "SUCCESS",
               Fault.created_at >= now - timedelta(days=340))
        .order_by(Fault.created_at.desc())
    ).unique().all()
    if not finished:
        finished = [fault for fault in (db.get(Fault, "FAULT-00007"),) if fault and fault.status in ("RESTORED", "CLOSED")]
    limit = 2 if settings.sample_seed else 16
    for k, fault in enumerate(finished[:limit]):
        equipment = fault.equipment
        slug = equipment.section.lower().replace(" ", "-")
        coast = k % 5 in (0, 2, 4)
        vendor = "CO-ALPHA" if equipment.manufacturer_id == "CO-ALPHA" and k % 2 else ("CO-COAST" if coast else "CO-HIGHLAND")
        asked = utc_datetime(fault.created_at) + timedelta(hours=3 + k % 9)
        approved = asked + timedelta(hours=10 + (k * 7) % 50)
        ordered = approved + timedelta(days=1 + (k * 3) % 5)
        lead = (6 + (k * 5) % 6) if vendor != "CO-HIGHLAND" else (14 + (k * 7) % 17)
        promised = (ordered + timedelta(days=10 if vendor != "CO-HIGHLAND" else 18)).date()
        delivered = ordered + timedelta(days=lead)
        fitted = delivered + timedelta(days=1 + k % 4, hours=3)
        if fitted > now:
            continue
        whole = k % 4 == 0
        condition = "DAMAGED" if vendor == "CO-HIGHLAND" and k % 3 == 1 else "GOOD"
        rpl = Replacement(
            id=f"RPL-DEMO-{100 + k:03d}", reference=reference(), fault_id=fault.id, equipment_id=equipment.id,
            item=f"{equipment.name} (complete unit)" if whole else "Replacement part for " + equipment.name.lower(),
            part_number=f"ILL-{type_of(equipment.tag)}-{300 + k}", quantity=1, whole_unit=1 if whole else 0,
            reason="Illustrative replacement after the fault.", status="INSTALLED",
            requested_by_id=f"USER-pt-{slug}", requested_at=asked,
            approved_by_id=f"USER-ct-{slug}", approved_at=approved,
            ordered_by_id="USER-procurement", ordered_at=ordered, order_reference=f"ILL-PO-{3000 + k}",
            vendor_id=vendor, manufacturer_id=equipment.manufacturer_id, promised_on=promised,
            cost=float(15000 + (k * 7919) % 240000), warranty_months=12,
            delivered_at=delivered, delivery_condition=condition, returns=1 if condition == "DAMAGED" else 0,
            installed_at=fitted, installed_by_id=f"USER-pt-{slug}", contractor_id="CO-EPSILON" if whole else None,
            warranty_claim="HONOURED" if k == 3 else ("REFUSED" if k == 5 and vendor == "CO-HIGHLAND" else ""),
            updated_at=fitted,
        )
        steps = [(asked, "Demo technician", "Asked for"), (approved, "Demo Chief Technician", "Approved"),
                 (ordered, "Demo Procurement Officer", f"Ordered, promised by {promised.isoformat()}")]
        if condition == "DAMAGED":
            steps.append((delivered - timedelta(days=4), "Demo Procurement Officer", "Arrived damaged, sent back to the supplier"))
        steps += [(delivered, "Demo Procurement Officer", "Delivered (arrived in good order)"),
                  (fitted, "Demo technician", "Fitted by Epsilon Installations (illustrative)" if whole else "Fitted")]
        rpl.history = _history(*steps)
        db.add(rpl)
        if whole:
            equipment.installer_id = "CO-EPSILON"
            equipment.supplier_id = vendor
            equipment.installed_on = fitted.date()
            equipment.warranty_until = fitted.date() + timedelta(days=365)
    db.commit()
