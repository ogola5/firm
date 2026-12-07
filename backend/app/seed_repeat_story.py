"""Illustrative history for the repeat-fault story: the Tank 601 inlet valve was fixed six days ago.

A new report on that valve ("the valve feeding 601 won't open") is then recognised as a repeat: it came back
after a fix, and the technician sees last time's cause, what worked, what did not and who fixed it.
Safe to run on every start: adds the record only if it is missing. Synthetic demonstration content.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.models import Diagnosis, Equipment, Fault, Intervention, User, utcnow
from app.services.audit import add_event

STORY_ID = "FAULT-HIST-06"


def seed_repeat_story(db) -> None:
    if db.get(Fault, STORY_ID):
        return
    valve = db.scalar(select(Equipment).where(Equipment.tag == "11A-MOV-601"))
    if not valve:
        return
    slug = valve.section.lower().replace(" ", "-")
    who = {role: (f"USER-{role}-{slug}" if db.get(User, f"USER-{role}-{slug}") else "USER-automation") for role in ("st", "pt", "ct")}
    now = utcnow()
    reported = now - timedelta(days=6, hours=3)
    taken, on_site = reported + timedelta(minutes=14), reported + timedelta(minutes=52)
    restored = reported + timedelta(hours=3, minutes=40)
    fault = Fault(
        id=STORY_ID, reference="KPC-DMO-H0006", equipment_id=valve.id, reporter_id="USER-operations",
        category=valve.category, symptom="Won't open / close", severity="High",
        description="Tank 601 inlet valve stopped half-way on an open command from SCADA; tank 601 receipt held up.",
        status="CLOSED", assigned_section=valve.section, created_at=reported, acknowledged_at=taken, restored_at=restored,
        operational_impact="Stopped: Operation stopped or at risk", seen_via="SCADA", observed_at=reported - timedelta(minutes=5),
        assigned_user_id=who["pt"],
    )
    db.add(fault)
    db.flush()
    add_event(db, fault.id, "FAULT_REPORTED", "USER-operations", {"severity": fault.severity}, reported)
    add_event(db, fault.id, "FAULT_ACKNOWLEDGE", who["pt"], {}, taken)
    add_event(db, fault.id, "FAULT_ON_SITE", who["pt"], {}, on_site)
    add_event(db, fault.id, "FAULT_RESTORE", who["pt"], {}, restored)
    add_event(db, fault.id, "FAULT_CLOSE", "USER-operations", {}, restored + timedelta(hours=1))
    diagnosis = Diagnosis(
        id="DIAG-HIST-06", fault_id=fault.id, author_id=who["pt"],
        possible_cause="Torque switch tripped: the valve stem was dry and sticking half-way",
        diagnostic_method="Read the torque trip flag on the actuator, then stroked the valve by hand to feel where it sticks.",
        observations="Torque trip flag set. Stem dry with old grease and dust; tight at mid-travel.",
        test_results="After cleaning and greasing, two full strokes open and close with no trip; SCADA shows open and closed.",
        confidence=0.85, verification_status="CONFIRMED", cause_category="wear", created_at=on_site + timedelta(minutes=40),
    )
    db.add(diagnosis)
    db.flush()
    db.add(Intervention(
        id="INT-HIST-06A", fault_id=fault.id, diagnosis_id=diagnosis.id, actor_id=who["pt"],
        corrective_action="Raised the torque switch setting one step",
        tools_materials="Actuator setting tool", outcome="FAILED", action_type="adjust",
        notes="Valve moved a little further, then tripped again. More torque risks damaging the stem.",
        created_at=on_site + timedelta(minutes=55),
    ))
    db.add(Intervention(
        id="INT-HIST-06B", fault_id=fault.id, diagnosis_id=diagnosis.id, actor_id=who["pt"],
        corrective_action="Set the torque switch back, cleaned and greased the stem, reset the torque trip, stroked the valve fully twice",
        tools_materials="Stem grease, rags, actuator setting tool", outcome="SUCCESS", action_type="repair",
        notes="Grease is a stop-gap: the stem nut is worn. If it sticks again, plan a stem nut replacement.",
        created_at=restored,
    ))
    db.commit()
