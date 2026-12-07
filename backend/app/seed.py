from __future__ import annotations

from datetime import timedelta
from sqlalchemy import select
import bcrypt
import uuid

from app.core.config import settings
from app.db import SessionLocal
from app.models import (
    Award, Diagnosis, Drawing, DrawingDifference, DrawingEquipment, Equipment, ExpertAnswer, ExpertQuestion, ExpertSession,
    Fault, FaultAssignment, FaultEvent, Intervention, KnowledgeEntry, KnowledgeReuse, KnowledgeReuseOutcome, ProcedureReview,
    ProcedureUpdate, User, utcnow,
)
from app.services.access import REGIONAL_ROLES, ROLE_DEFINITIONS, SECTIONS, STATION_REGIONS
from app.services.audit import add_event

# (tag, name, aliases, station, location). Index % 4 gives the owning section:
# 0 and 3 Systems Automation (it now includes Instrumentation and Control), 1 Mechanical, 2 Electrical.
# Tags follow KPC's shape: <station>-<TYPE>-<number>, the first digit of the number being the line
# (10-P-401A: station 10, line 4, pump 01, unit A). Most equipment is at Nairobi Terminal, whose areas are
# separate station numbers: PS10 Line 1 reception, PS10A Line 5 reception, PS11 shippers' pump station,
# PS11A the new Line 5 tank farm, PS21A Line 2 to Western, PS21B Line 4 to Western. A little is at PS1
# Mombasa (Coast) and PS27 Eldoret Depot (Western) so every region has some. Equipment is illustrative.
ILLUSTRATIVE_EQUIPMENT = [
    ("11A-PLC-501", "Line 5 tank farm control PLC", "plc tank farm controller line 5 new tank farm", "PS11A", "Nairobi Terminal, Line 5 tank farm control room"),
    ("1-P-101A", "Booster pump A", "booster pump a p101 p101a", "PS1", "Mombasa, pump house"),
    ("1-VFD-101A", "Booster pump A drive", "pump a vfd variable speed drive", "PS1", "Mombasa, MCC room"),
    ("27-LT-301", "Tank 301 level transmitter", "t301 level gauge lt", "PS27", "Eldoret Depot, tank farm"),
    ("10A-RTU-501", "Line 5 reception RTU", "rtu line 5 reception remote terminal unit telemetry ps10a", "PS10A", "Nairobi Terminal, Line 5 reception telemetry room"),
    ("11A-STR-601", "Tank 601 inlet strainer", "strainer filter t601 inlet", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("1-MOV-201", "Tank 201 inlet valve", "t201 inlet mov motorised valve actuator", "PS1", "Mombasa, tank farm"),
    ("1-PT-101A", "Booster pump A discharge pressure", "pressure transmitter pump a discharge pt", "PS1", "Mombasa, pump house"),
    ("10-FC-101", "Line 1 reception flow computer", "flow computer metering skid line 1 reception", "PS10", "Nairobi Terminal, Line 1 reception metering skid"),
    ("1-P-101B", "Booster pump B", "booster pump b p102 p101b", "PS1", "Mombasa, pump house"),
    ("1-VFD-101B", "Booster pump B drive", "pump b vfd variable speed drive", "PS1", "Mombasa, MCC room"),
    ("1-FT-101", "Line 1 flow meter", "flowmeter ft line 1 meter", "PS1", "Mombasa, metering skid"),
    ("10A-RAD-501", "Line 5 reception telemetry radio", "radio link telemetry line 5 reception", "PS10A", "Nairobi Terminal, Line 5 reception telemetry room"),
    ("11A-P-601", "Tank 601 transfer pump", "transfer pump t601", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("11A-MOV-601", "Tank 601 inlet valve", "t601 inlet mov motorised valve actuator", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("11A-LT-601", "Tank 601 level transmitter", "t601 level gauge lt", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("21A-PLC-201", "Line 2 pump station control PLC", "plc line 2 station controller western", "PS21A", "Nairobi Terminal, Line 2 pump station control room"),
    ("11-STR-501", "Tank 501 inlet strainer", "strainer filter t501 inlet", "PS11", "Nairobi Terminal, shippers' pump station"),
    ("11-MOV-501", "Tank 501 inlet valve", "t501 inlet mov motorised valve actuator", "PS11", "Nairobi Terminal, shippers' pump station"),
    ("11-LT-501", "Tank 501 level transmitter", "t501 level gauge lt", "PS11", "Nairobi Terminal, shippers' pump station"),
    ("10-HMI-01", "Terminal SCADA workstation 1", "scada hmi workstation screen control room", "PS10", "Nairobi Terminal, control room"),
    ("11-P-501", "Tank 501 transfer pump", "transfer pump t501 shippers", "PS11", "Nairobi Terminal, shippers' pump station"),
    ("21A-TX-201", "Line 2 pump station transformer", "transformer tx station supply line 2", "PS21A", "Nairobi Terminal, Line 2 substation"),
    ("11A-TT-601", "Tank 601 temperature transmitter", "t601 temperature tt", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("27-PLC-101", "Depot loading PLC", "plc loading gantry depot", "PS27", "Eldoret Depot, loading gantry"),
    ("1-CV-101", "Line 1 check valve", "non return valve nrv line 1", "PS1", "Mombasa, manifold"),
    ("11A-MOV-602", "Tank 601 outlet valve", "t601 outlet mov motorised valve actuator", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("11A-PT-601", "Tank 601 outlet pressure transmitter", "t601 outlet pressure pt", "PS11A", "Nairobi Terminal, Line 5 tank farm"),
    ("27-RTU-301", "Depot RTU", "rtu depot remote terminal unit telemetry", "PS27", "Eldoret Depot, telemetry room"),
    ("10-AC-01", "Instrument air compressor", "air compressor instrument air", "PS10", "Nairobi Terminal, utility room"),
]


# Demo fault history: the most recent faults cover every workflow stage; older ones are finished.
RECENT_FAULTS = 24
# The small sample (SEED_PROFILE=sample): one fault at each stage, a few legacy instructions.
SAMPLE_FAULTS = 8
SAMPLE_LEGACY_KNOWLEDGE = 3
# Equipment indexes (0-based, EQ-001 = 0) that fail more often than the rest in the demo history.
BAD_ACTORS = (4, 11, 19)
# Resolved faults (most recent first) that also get a procedure draft in the review workflow.
PROCEDURE_DRAFTS = 18
# Seeded causes -> (cause category, usual action) from services/catalogue.py.
CAUSE_CODES = {
    "Loose terminal connection": ("loose_connection", "tighten"),
    "Sensor drift": ("setting", "adjust"),
    "Blocked filter": ("contamination", "clean"),
    "Incorrect controller parameter": ("setting", "adjust"),
}


def demo_email(username: str) -> str:
    """Seeded accounts are visibly synthetic: demo.<name>@kpc.co.ke. No mail is ever sent to them."""
    return f"demo.{username}@kpc.co.ke"


def seed_database():
    """Load the illustrative demonstration dataset (no notifications for demo history)."""
    from app.services.notifications import quiet

    with quiet():
        _seed_database()


def _seed_database():
    """Load the illustrative demonstration dataset into an empty database.

    Safe to call repeatedly: data is only created when no users exist.
    """
    db = SessionLocal()
    if db.query(User).count() == 0:
        roles = [
            ("operations", "Operations"),
            ("automation", "Systems Automation"),
            ("electrical", "Electrical"),
            ("mechanical", "Mechanical"),
            ("supervisor", "Supervisor"),
            ("management", "Management"),
            ("admin", "System Administrator"),
        ]
        for username, role in roles:
            db.add(User(
                id=f"USER-{username}",
                username=username,
                email=demo_email(username),
                display_name=f"Demo {role} User",
                role=role,
                section=role if role in ("Electrical", "Mechanical") else "",
                password_hash=bcrypt.hashpw(b"demo123", bcrypt.gensalt()).decode(),
            ))

        categories = ["Automation", "Mechanical", "Electrical", "Automation"]
        sections = ["Systems Automation", "Mechanical", "Electrical", "Systems Automation"]
        # Illustrative registry: tags plus the plain names people use in the control room.
        # The section pattern (index % 4) is kept so seeded faults stay consistent.
        for i, (tag, name, aliases, station, location) in enumerate(ILLUSTRATIVE_EQUIPMENT):
            category = categories[i % len(categories)]
            db.add(Equipment(
                id=f"EQ-{i + 1:03d}",
                tag=tag,
                name=name,
                aliases=aliases,
                category=category,
                station=station,
                region=STATION_REGIONS.get(station, ""),
                location=location,
                section=sections[i % len(sections)],
                criticality=["Low", "Medium", "High", "Critical"][i % 4],
                description="Illustrative demonstration asset; not a real KPC operational record.",
            ))
        db.commit()

        effects = ["Stopped: Operation stopped or at risk", "Running reduced: Working, but limited", "No effect yet: Needs attention, not urgent"]
        statuses = ["REPORTED", "TRIAGED", "ASSIGNED", "ACKNOWLEDGED", "ON_SITE", "DIAGNOSED", "RESTORED", "CLOSED"]
        for i in range(SAMPLE_FAULTS if settings.sample_seed else 105):
            if i < RECENT_FAULTS:
                # The last few weeks: every stage of the workflow is represented, for the work queues.
                equipment_index = i % 30
                status_name = statuses[i % 8]
                days_ago = i
            else:
                # A year of history, mostly finished. A few "bad actor" assets fail far more often
                # than the rest, so repeats are a minority pattern worth finding, not the norm.
                older = i - RECENT_FAULTS
                equipment_index = BAD_ACTORS[older // 5 % len(BAD_ACTORS)] if older % 5 == 0 else (older * 7) % 30
                status_name = "RESTORED" if older % 9 == 0 else "CLOSED"
                days_ago = RECENT_FAULTS + older * (365 - RECENT_FAULTS) // (105 - RECENT_FAULTS)
            equipment = db.query(Equipment).filter(Equipment.id == f"EQ-{equipment_index + 1:03d}").one()
            date = utcnow() - timedelta(days=days_ago, hours=(i * 7) % 24)
            # Deterministic, varied timings so trends are not flat lines. No improvement is built in.
            ack_minutes = 8 + (i * 37) % 110
            on_site_minutes = ack_minutes + 25 + (i * 53) % 150
            diagnose_minutes = on_site_minutes + 20 + (i * 17) % 90
            # Never before the seeded fix at +2 h 45 min (see the interventions below).
            restore_minutes = max(diagnose_minutes + 30 + (i * 131) % (26 * 60), 180)
            fault = Fault(
                id=f"FAULT-{i + 1:05d}",
                reference=f"KPC-DMO-{i + 1:05d}",
                equipment_id=equipment.id,
                reporter_id="USER-operations",
                category=equipment.category,
                symptom=["Intermittent alarm", "Unexpected trip", "Unstable reading", "Failure to start"][i % 4],
                severity=["Low", "Medium", "High", "Critical"][i % 4],
                description="Synthetic demonstration fault record.",
                status=status_name,
                assigned_section=equipment.section,
                created_at=date,
                acknowledged_at=date + timedelta(minutes=ack_minutes) if i % 3 else None,
                restored_at=date + timedelta(minutes=restore_minutes) if status_name in ("RESTORED", "CLOSED") else None,
                operational_impact=effects[i % 3],
                seen_via="SCADA" if i % 3 else "SITE_WALK",
                observed_at=date - timedelta(minutes=(i * 11) % 40),
            )
            db.add(fault)
            state_rank = {
                "REPORTED": 0, "TRIAGED": 1, "ASSIGNED": 2, "ACKNOWLEDGED": 3,
                "ON_SITE": 4, "DIAGNOSED": 5, "RESTORED": 6, "CLOSED": 7,
            }[status_name]
            section_slug = equipment.section.lower().replace(" ", "-")
            add_event(db, fault.id, "FAULT_REPORTED", "USER-operations", {"severity": fault.severity}, date)
            if state_rank >= 1:
                add_event(db, fault.id, "FAULT_TRIAGED", "USER-automation", {}, date + timedelta(minutes=10))
            if state_rank >= 2:
                add_event(db, fault.id, "FAULT_ASSIGNED", "USER-automation", {
                    "assigned_section": equipment.section,
                    "suggested_section": equipment.section,
                    "repeat_routed_to_owner": i >= 30,
                }, date + timedelta(minutes=20))
            if state_rank >= 3:
                add_event(db, fault.id, "FAULT_ACKNOWLEDGE", f"USER-st-{section_slug}", {}, date + timedelta(minutes=ack_minutes))
            if state_rank >= 4:
                add_event(db, fault.id, "FAULT_ON_SITE", f"USER-st-{section_slug}", {}, date + timedelta(minutes=on_site_minutes))
            if state_rank >= 5:
                add_event(db, fault.id, "FAULT_DIAGNOSE", f"USER-pt-{section_slug}", {}, date + timedelta(minutes=diagnose_minutes))
            if state_rank >= 6:
                add_event(db, fault.id, "FAULT_RESTORE", f"USER-pt-{section_slug}", {}, date + timedelta(minutes=restore_minutes))
            if state_rank >= 7:
                add_event(db, fault.id, "FAULT_CLOSE", f"USER-ct-{section_slug}", {}, date + timedelta(minutes=restore_minutes + 60))
        db.commit()

        for i in range(SAMPLE_LEGACY_KNOWLEDGE if settings.sample_seed else 30):
            equipment = db.query(Equipment).filter(Equipment.id == f"EQ-{(i % 30) + 1:03d}").one()
            db.add(KnowledgeEntry(
                id=f"KNOW-{i + 1:04d}",
                reference=f"KN-DMO-{i + 1:04d}",
                equipment_id=equipment.id if i < 24 else None,
                title=f"Synthetic diagnostic procedure {i + 1}",
                symptom=["Intermittent alarm", "Unexpected trip", "Unstable reading", "Failure to start"][i % 4],
                confirmed_cause=["Loose terminal", "Sensor drift", "Blocked filter", "Incorrect parameter"][i % 4],
                diagnostic_procedure="Isolate the equipment under approved procedure, inspect relevant indicators and record test results.",
                corrective_action="Restore connections or replace the affected approved component.",
                safety="Follow applicable work permits, isolation and lockout procedures.",
                status="APPROVED" if i < 24 else ("SUBMITTED" if i < 28 else "REJECTED"),
                author_id="USER-electrical" if i % 2 else "USER-automation",
                version=1,
                source_type="LEGACY_PROCEDURE" if i < 24 else "FAULT_DERIVED",
                instruction_type="Legacy operating work instruction" if i < 24 else "Fault-derived work procedure",
                usage_scope=f"{equipment.tag} and approved equivalent equipment" if i < 24 else "",
                legacy_reference=f"LEGACY-REF-{i + 1:03d}" if i < 24 else "",
                step_by_step="\n".join([
                    "1. Verify the applicable work permit and isolate the equipment or tool.",
                    "2. Inspect the external indicators and compare them with the approved normal setting.",
                    "3. Follow the fault-specific test sequence and record each result.",
                    "4. Apply the approved corrective action without bypassing interlocks.",
                    "5. Return the equipment to service and verify stable operation.",
                ]) if i < 24 else "",
                review_status="LEGACY_APPROVED" if i < 24 else "DIGITAL_REVIEW",
            ))
        db.commit()

    legacy_accounts = {
        "operations": ("operations", "Operations"),
        "automation": ("systems_automation", "Systems Automation"),
        "electrical": ("technician_st", "Electrical"),
        "mechanical": ("technician_st", "Mechanical"),
        "supervisor": ("supervisor", ""),
        "management": ("general_manager_om", ""),
        "admin": ("system_administrator", ""),
    }
    for username, (role, section) in legacy_accounts.items():
        existing = db.scalar(select(User).where(User.username == username))
        if existing:
            existing.role = role
            existing.section = section
            if role in REGIONAL_ROLES and section and not existing.region:
                existing.region = "Nairobi"

    # Each section has staff in all three regions. The original demo team works in Nairobi;
    # Coast and Western have their own technicians, Chief Technician and Senior Engineer.
    # The Chief Engineer is one per section and covers every region.
    demo_accounts = [
        # The developer / owner of the standalone system: a System Administrator with developer tools.
        ("developer", "system_administrator", ""),
        ("hr", "hr_officer", ""),
        ("gm-om", "general_manager_om", ""),
        ("ceo", "managing_director", ""),
        ("maintenance-manager", "maintenance_manager", ""),
        ("procurement", "procurement_officer", ""),
    ]
    for section in SECTIONS:
        section_slug = section.lower().replace(" ", "-")
        for short, role in (
            ("st", "technician_st"),
            ("pt", "technician_pt"),
            ("ct", "technician_ct"),
            ("assistant-engineer", "assistant_engineer"),
            ("engineer", "engineer"),
            ("senior-engineer", "senior_engineer"),
            ("chief-engineer", "chief_engineer"),
        ):
            demo_accounts.append((f"{short}-{section_slug}", role, section))
        for region in ("Coast", "Western"):
            for short, role in (("st", "technician_st"), ("pt", "technician_pt"), ("ct", "technician_ct"),
                                ("senior-engineer", "senior_engineer")):
                demo_accounts.append((f"{short}-{section_slug}-{region.lower()}", role, section))

    for username, role, section in demo_accounts:
        region = ""
        if role in REGIONAL_ROLES and section:
            region = next((name for name in ("Coast", "Western") if username.endswith(f"-{name.lower()}")), "Nairobi")
        existing = db.scalar(select(User).where(User.username == username))
        if existing:
            if region and not existing.region:
                existing.region = region
            if username == "developer":
                existing.developer = 1
            continue
        label = "Developer / Owner" if username == "developer" else ROLE_DEFINITIONS[role]['label']
        where = ", ".join(item for item in (section, region) if item)
        db.add(User(
            id=f"USER-{username}",
            username=username,
            email=demo_email(username),
            display_name=f"Demo {label} ({where})" if where else f"Demo {label}",
            role=role,
            section=section,
            region=region,
            developer=1 if username == "developer" else 0,
            password_hash=bcrypt.hashpw(b"demo123", bcrypt.gensalt()).decode(),
        ))
    for section in SECTIONS:
        section_slug = section.lower().replace(" ", "-")
        placeholder_id = f"EQ-UNCONFIRMED-{section_slug}"
        if not db.get(Equipment, placeholder_id):
            db.add(Equipment(
                id=placeholder_id,
                tag=f"UNCONFIRMED-{section_slug.upper()}",
                name="Asset not yet identified",
                category="Unconfirmed",
                station="Unknown",
                location="Unknown",
                section=section,
                criticality="Unknown",
                description="Routing placeholder only; this is not an identified physical asset.",
            ))
    db.commit()

    for fault in db.scalars(select(Fault).where(Fault.id.like("FAULT-%"))).all():
        has_workflow_history = db.scalar(
            select(FaultEvent.id)
            .where(FaultEvent.fault_id == fault.id, FaultEvent.event_type != "FAULT_REPORTED")
            .limit(1)
        )
        if has_workflow_history:
            continue
        rank_by_status = {
            "REPORTED": 0, "TRIAGED": 1, "ASSIGNED": 2, "ACKNOWLEDGED": 3,
            "ON_SITE": 4, "DIAGNOSED": 5, "RESTORED": 6, "CLOSED": 7,
        }
        rank = rank_by_status.get(fault.status, 0)
        section_slug = fault.equipment.section.lower().replace(" ", "-")
        repeat_count = db.query(Fault).filter(
            Fault.equipment_id == fault.equipment_id,
            Fault.id != fault.id,
            Fault.created_at < fault.created_at,
        ).count()
        if rank >= 1:
            add_event(db, fault.id, "FAULT_TRIAGED", "USER-automation", {}, fault.created_at + timedelta(minutes=10))
        if rank >= 2:
            add_event(db, fault.id, "FAULT_ASSIGNED", "USER-automation", {
                "assigned_section": fault.assigned_section or fault.equipment.section,
                "suggested_section": fault.equipment.section,
                "repeat_count": repeat_count,
                "repeat_routed_to_owner": bool(repeat_count and fault.assigned_section == fault.equipment.section),
            }, fault.created_at + timedelta(minutes=20))
        if rank >= 3:
            add_event(db, fault.id, "FAULT_ACKNOWLEDGE", f"USER-st-{section_slug}", {}, fault.created_at + timedelta(minutes=35))
        if rank >= 4:
            add_event(db, fault.id, "FAULT_ON_SITE", f"USER-st-{section_slug}", {}, fault.created_at + timedelta(hours=1))
        if rank >= 5:
            add_event(db, fault.id, "FAULT_DIAGNOSE", f"USER-pt-{section_slug}", {}, fault.created_at + timedelta(hours=2))
        if rank >= 6:
            add_event(db, fault.id, "FAULT_RESTORE", f"USER-pt-{section_slug}", {}, fault.created_at + timedelta(hours=4))
        if rank >= 7:
            add_event(db, fault.id, "FAULT_CLOSE", f"USER-ct-{section_slug}", {}, fault.created_at + timedelta(hours=5))
    db.commit()

    if db.query(ProcedureUpdate).count() == 0:
        resolved_faults = db.scalars(
            select(Fault)
            .where(Fault.status.in_(("RESTORED", "CLOSED")))
            .order_by(Fault.created_at.desc())
        ).all()
        causes = ["Loose terminal connection", "Sensor drift", "Blocked filter", "Incorrect controller parameter"]
        authors = ("pt", "senior-engineer", "engineer", "assistant-engineer")
        for index, fault in enumerate(resolved_faults):
            if index >= PROCEDURE_DRAFTS and index % 7 == 6:
                continue  # some older restorations have no recorded cause, as in real records
            section_slug = fault.equipment.section.lower().replace(" ", "-")
            author_id = f"USER-{authors[index % len(authors)]}-{section_slug}"
            cause = causes[index % len(causes)]
            diagnosis = Diagnosis(
                id=f"DIAG-DEMO-{index + 1:04d}",
                fault_id=fault.id,
                author_id=author_id,
                possible_cause=cause,
                diagnostic_method="Compare the alarm history with safe-to-check field indications and record the measured values.",
                observations="Synthetic observation recorded during the demonstration investigation.",
                test_results="Illustrative test result; verify against site procedures before use.",
                confidence=0.8,
                verification_status="CONFIRMED",
                cause_category=CAUSE_CODES[cause][0],
                created_at=fault.created_at + timedelta(hours=2),
            )
            db.add(diagnosis)
            # These models declare foreign keys without ORM relationships, so the
            # unit of work cannot order inserts; flush parents before children.
            db.flush()
            if index % 4 == 0:
                db.add(Intervention(
                    id=f"INT-DEMO-FAILED-{index + 1:04d}",
                    fault_id=fault.id,
                    diagnosis_id=diagnosis.id,
                    actor_id=author_id,
                    corrective_action="Initial adjustment did not resolve the reported symptom.",
                    tools_materials="Approved test equipment",
                    outcome="FAILED",
                    action_type="adjust",
                    notes="Failed attempt retained in the history to prevent repeating an ineffective workaround.",
                    created_at=fault.created_at + timedelta(hours=2, minutes=20),
                ))
            db.add(Intervention(
                id=f"INT-DEMO-SUCCESS-{index + 1:04d}",
                fault_id=fault.id,
                diagnosis_id=diagnosis.id,
                actor_id=author_id,
                corrective_action="Correct the confirmed cause using the approved maintenance procedure and verify operation.",
                tools_materials="Approved tools and replacement materials, where required",
                outcome="SUCCESS",
                # Every ninth fix is a temporary one still in place (shows on the watch list).
                action_type="temporary" if index % 9 == 4 else CAUSE_CODES[cause][1],
                notes="Synthetic successful intervention; illustrative only.",
                created_at=fault.created_at + timedelta(hours=2, minutes=45),
            ))
            if index >= PROCEDURE_DRAFTS:
                continue  # procedure drafts only for the most recent resolved faults

            update_id = f"PROC-DEMO-{index + 1:04d}"
            if settings.sample_seed:
                # One published, one waiting in the review queue.
                update_status = "APPROVED" if index == 0 else "SUBMITTED"
            elif index < 9:
                update_status = "APPROVED"
            elif index < 12:
                update_status = "CHIEF_APPROVED"
            elif index < 15:
                update_status = "SUBMITTED"
            else:
                update_status = "CLARIFICATION_REQUESTED"
            update = ProcedureUpdate(
                id=update_id,
                reference=f"PU-DMO-{index + 1:04d}",
                fault_id=fault.id,
                author_id=author_id,
                section=fault.equipment.section,
                title=f"Response to {fault.symptom.lower()} on {fault.equipment.tag}",
                observed_symptom=fault.symptom,
                confirmed_cause=cause,
                diagnostic_procedure=diagnosis.diagnostic_method,
                corrective_action="Address the confirmed cause, record before-and-after checks, and verify stable operation.",
                safety="Follow the current permit, isolation and equipment-specific safety procedures.",
                version=1,
                lineage_id=update_id,
                status=update_status,
                created_at=fault.created_at + timedelta(hours=4, minutes=30),
                updated_at=fault.created_at + timedelta(hours=4, minutes=30),
            )
            db.add(update)
            db.flush()
            chief_id = f"USER-ct-{section_slug}"
            if update_status in ("CHIEF_APPROVED", "APPROVED", "CLARIFICATION_REQUESTED"):
                decision = "CLARIFICATION_REQUESTED" if update_status == "CLARIFICATION_REQUESTED" else "TECHNICAL_APPROVED"
                db.add(ProcedureReview(
                    id=f"PROC-REVIEW-CHIEF-{index + 1:04d}",
                    procedure_update_id=update_id,
                    reviewer_id=chief_id,
                    decision=decision,
                    comments="Please include the measured verification result." if decision == "CLARIFICATION_REQUESTED" else "Technical review complete.",
                    created_at=update.created_at + timedelta(minutes=10),
                ))
            if update_status == "APPROVED":
                db.add(ProcedureReview(
                    id=f"PROC-REVIEW-SUPERVISOR-{index + 1:04d}",
                    procedure_update_id=update_id,
                    reviewer_id="USER-supervisor",
                    decision="SUPERVISOR_APPROVED",
                    comments="Published after technical review.",
                    created_at=update.created_at + timedelta(minutes=20),
                ))

            if update_status == "APPROVED":
                reuse_fault = db.scalar(
                    select(Fault)
                    .where(Fault.equipment_id == fault.equipment_id, Fault.id != fault.id)
                    .order_by(Fault.created_at.desc())
                )
                if reuse_fault:
                    reuse_id = f"REUSE-DEMO-{index + 1:04d}"
                    db.add(KnowledgeReuse(
                        id=reuse_id,
                        procedure_update_id=update_id,
                        fault_id=reuse_fault.id,
                        actor_id=f"USER-st-{section_slug}",
                        used_at=reuse_fault.created_at + timedelta(minutes=30),
                    ))
                    db.flush()
                    if index % 3 != 0:
                        db.add(KnowledgeReuseOutcome(
                            reuse_id=reuse_id,
                            actor_id=f"USER-st-{section_slug}",
                            outcome="SUCCESS",
                            comments="The documented check helped resolve the repeat fault.",
                            confirmed_at=reuse_fault.created_at + timedelta(hours=4),
                        ))
        db.commit()
    migration_actor_id = db.scalar(select(User.id).where(User.username == "admin").limit(1))
    for fault in db.scalars(select(Fault).where(Fault.status.notin_(("RESTORED", "CLOSED")))).all():
        if fault.assignments or not fault.assigned_section and not fault.equipment:
            continue
        equipment_section = fault.equipment.section if fault.equipment else ""
        section = fault.assigned_section if fault.assigned_section in SECTIONS else equipment_section
        if section not in SECTIONS:
            continue
        db.add(FaultAssignment(
            id=str(uuid.uuid4()),
            fault_id=fault.id,
            section=section,
            assigned_by_id=migration_actor_id or fault.reporter_id,
            reason="Migrated active breakdown to section assignment",
        ))
        fault.assigned_section = section
    db.commit()
    seed_knowledge_capture(db)
    ensure_extra_equipment(db)
    from app.seed_systems import seed_systems
    seed_systems(db)  # equipment that works together (related equipment); legacy system pages
    from app.seed_library import seed_library
    seed_library(db)  # worked cases and procedures for the types that fail most; knowledge owners
    from app.demo_content import fill_demo_answers, refresh_generic_demo
    refresh_generic_demo(db)
    fill_demo_answers(db)  # the follow-up answers reporters would have given (queryable JSONB)  # type-appropriate wording instead of the same four generic causes everywhere
    from app.seed_procurement import seed_procurement
    seed_procurement(db)  # makers, suppliers, a contractor; where equipment came from; replacements at each step
    from app.seed_repeat_story import seed_repeat_story
    seed_repeat_story(db)  # the Tank 601 inlet valve fixed six days ago: the repeat-fault story
    db.close()


# Equipment added after the first demo data load; created on any database that lacks it (also on Render).
# (tag, name, aliases, station, location, section, category, criticality). Illustrative only.
EXTRA_EQUIPMENT = [
    ("21B-P-401A", "Line 4 main pump A (pump 401A)", "line 4 pump a line4 pump a pump 401 401a main pump line 4 p401 western", "PS21B",
     "Nairobi Terminal, Line 4 pump house", "Mechanical", "Mechanical", "Critical"),
    ("21B-VFD-401A", "Line 4 pump A variable speed drive", "line 4 pump a vfd drive panel 4 p401 vfd", "PS21B",
     "Nairobi Terminal, Line 4 MCC room, panel 4", "Electrical", "Electrical", "High"),
    ("21B-LOP-401A", "Line 4 pump A lube oil pumps panel", "lop panel line 4 lube oil pumps lop pump 401 panel 4", "PS21B",
     "Nairobi Terminal, Line 4 MCC room", "Electrical", "Electrical", "High"),
    ("21B-VMS-401A", "Line 4 pump A vibration monitor (Bentley Nevada)", "bentley nevada bn hmi vibration monitor pump 401 line 4", "PS21B",
     "Nairobi Terminal, Line 4 control room", "Systems Automation", "Automation", "High"),
    ("21B-RTU-401", "Line 4 station RTU and local workstation", "line 4 workstation local scada station 4 rtu", "PS21B",
     "Nairobi Terminal, Line 4 control room", "Systems Automation", "Automation", "High"),
    # PS10, Line 1 reception at Nairobi Terminal: where the product from Mombasa arrives, is metered and goes to tank.
    # In the metering numbers the hundreds are the stream (10-PT-201: metering stream 1).
    ("10-PIG-101", "Line 1 pig receiver", "pig trap receiver scraper line 1 arrival", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Mechanical", "Mechanical", "High"),
    ("10-STR-101A", "Line 1 reception filter A", "filter strainer a line 1 reception basket", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Mechanical", "Mechanical", "Medium"),
    ("10-STR-101B", "Line 1 reception filter B", "filter strainer b line 1 reception basket standby", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Mechanical", "Mechanical", "Medium"),
    ("10-PSV-101", "Line 1 surge relief valve", "relief valve psv surge line 1 arrival", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Mechanical", "Mechanical", "Critical"),
    ("10-P-101A", "Reception booster pump A", "booster pump a reception line 1 tank transfer", "PS10",
     "Nairobi Terminal, Line 1 reception pump house", "Mechanical", "Mechanical", "High"),
    ("10-P-101B", "Reception booster pump B", "booster pump b reception line 1 tank transfer standby", "PS10",
     "Nairobi Terminal, Line 1 reception pump house", "Mechanical", "Mechanical", "High"),
    ("10-PT-101", "Line 1 arrival pressure transmitter", "arrival pressure pt line 1 inlet", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Systems Automation", "Automation", "High"),
    ("10-PCV-101", "Line 1 back-pressure control valve", "back pressure control valve pcv line 1 arrival", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Systems Automation", "Automation", "Critical"),
    ("10-FT-201", "Metering stream 1 flow meter", "meter stream 1 flowmeter ft metering run 1", "PS10",
     "Nairobi Terminal, Line 1 reception metering skid", "Systems Automation", "Automation", "Critical"),
    ("10-FT-202", "Metering stream 2 flow meter", "meter stream 2 flowmeter ft metering run 2", "PS10",
     "Nairobi Terminal, Line 1 reception metering skid", "Systems Automation", "Automation", "Critical"),
    ("10-PT-201", "Metering stream 1 pressure transmitter", "stream 1 pressure pt metering run 1", "PS10",
     "Nairobi Terminal, Line 1 reception metering skid", "Systems Automation", "Automation", "High"),
    ("10-TT-201", "Metering stream 1 temperature transmitter", "stream 1 temperature tt metering run 1", "PS10",
     "Nairobi Terminal, Line 1 reception metering skid", "Systems Automation", "Automation", "High"),
    ("10-DT-201", "Metering density meter", "density meter densitometer metering skid product", "PS10",
     "Nairobi Terminal, Line 1 reception metering skid", "Systems Automation", "Automation", "High"),
    ("10-PLC-101", "Line 1 reception PLC", "plc reception line 1 station controller", "PS10",
     "Nairobi Terminal, control room", "Systems Automation", "Automation", "High"),
    ("10-LT-701", "Tank 701 level transmitter", "t701 level gauge lt radar receiving tank", "PS10",
     "Nairobi Terminal, Line 1 receiving tanks", "Systems Automation", "Automation", "High"),
    ("10-MOV-101", "Line 1 reception inlet valve", "line 1 inlet mov motorised valve actuator arrival", "PS10",
     "Nairobi Terminal, Line 1 reception manifold", "Electrical", "Electrical", "Critical"),
    ("10-MOV-701", "Tank 701 inlet valve", "t701 inlet mov motorised valve actuator receiving tank", "PS10",
     "Nairobi Terminal, Line 1 receiving tanks", "Electrical", "Electrical", "High"),
    ("10-MOV-702", "Tank 702 inlet valve", "t702 inlet mov motorised valve actuator receiving tank", "PS10",
     "Nairobi Terminal, Line 1 receiving tanks", "Electrical", "Electrical", "High"),
    ("10-MCC-01", "Line 1 reception motor control centre", "mcc motor control centre reception pumps valves", "PS10",
     "Nairobi Terminal, Line 1 reception MCC room", "Electrical", "Electrical", "High"),
    ("10-TX-101", "Line 1 reception transformer", "transformer tx reception supply", "PS10",
     "Nairobi Terminal, Line 1 reception substation", "Electrical", "Electrical", "High"),
    ("10-UPS-01", "Control room UPS", "ups uninterruptible power supply control room batteries", "PS10",
     "Nairobi Terminal, control room", "Electrical", "Electrical", "High"),
]


def ensure_extra_equipment(db) -> None:
    for tag, name, aliases, station, location, section, category, criticality in EXTRA_EQUIPMENT:
        if db.scalar(select(Equipment).where(Equipment.tag == tag)):
            continue
        db.add(Equipment(
            id=f"EQ-{tag}", tag=tag, name=name, aliases=aliases, station=station, region=STATION_REGIONS.get(station, ""),
            location=location, section=section,
            category=category, criticality=criticality,
            description="Illustrative demonstration asset; not a real KPC operational record.",
        ))
    db.commit()


def _slug(section: str) -> str:
    return section.lower().replace(" ", "-")


def seed_knowledge_capture(db) -> None:
    """Illustrative drawings, drawing differences, an expert session, a question and an award."""
    if db.query(Drawing).count():
        return
    now = utcnow()
    by_tag = {item.tag: item for item in db.scalars(select(Equipment))}

    # Placeholder drawing register: paper drawings awaiting KPC's digitisation.
    drawings = [
        ("ILL-PS11A-E-0412", "Tank 601 inlet valve: actuator control wiring", "C", "Electrical", ["11A-MOV-601"]),
        ("ILL-PS11A-E-0413", "Tank 601 outlet valve: actuator control wiring", "B", "Electrical", ["11A-MOV-602"]),
        ("ILL-PS11-E-0388", "Tank 501 inlet valve: actuator control wiring", "D", "Electrical", ["11-MOV-501"]),
        ("ILL-PS10A-C-0101", "Line 5 reception RTU: I/O and communications", "F", "Control", ["10A-RTU-501", "10A-RAD-501"]),
        ("ILL-PS21A-C-0102", "Line 2 pump station PLC: panel layout and I/O", "E", "Control", ["21A-PLC-201"]),
        ("ILL-PS11-I-0207", "Tank 501 instruments: loop diagrams", "B", "Systems Automation", ["11-LT-501"]),
        ("ILL-PS11A-I-0208", "Tank 601 instruments: loop diagrams", "C", "Systems Automation", ["11A-LT-601", "11A-TT-601", "11A-PT-601"]),
        ("ILL-PS11-M-0310", "Tank 501 transfer pump: general arrangement", "A", "Mechanical", ["11-P-501"]),
        ("ILL-PS1-E-0120", "Booster pumps: drive power and control", "G", "Electrical", ["1-VFD-101A", "1-VFD-101B"]),
        ("ILL-PS1-I-0150", "Line 1 metering: instrument loops", "D", "Systems Automation", ["1-FT-101", "1-PT-101A"]),
        ("ILL-PS21A-E-0001", "Line 2 pump station: single-line diagram", "H", "Electrical", ["21A-TX-201"]),
    ]
    if settings.sample_seed:
        drawings = [item for item in drawings if item[0] in ("ILL-PS11A-E-0412", "ILL-PS10A-C-0101")]
    numbers = {}
    for number, title, revision, discipline, tags in drawings:
        drawing = Drawing(id=f"DWG-{number}", number=number, title=title, revision=revision, discipline=discipline,
                          status="PAPER", source="Illustrative register (awaiting KPC digitisation)", created_at=now)
        db.add(drawing)
        db.flush()
        numbers[number] = drawing.id
        for tag in tags:
            if tag in by_tag:
                db.add(DrawingEquipment(drawing_id=drawing.id, equipment_id=by_tag[tag].id))
    db.flush()

    differences = [
        ("11A-MOV-601", "ILL-PS11A-E-0412", "Close limit switch is wired to terminal X5; the drawing shows X3 (changed when the actuator was replaced).",
         "PERMANENT", "VERIFIED", 40),
        ("11-P-501", "ILL-PS11-M-0310", "Temporary bypass link fitted on the low-flow trip after the switch failed; to be removed when the new switch arrives.",
         "TEMPORARY", "VERIFIED", 20),
        ("10A-RTU-501", "ILL-PS10A-C-0101", "Radio link moved to spare serial port COM3; the drawing shows COM1.", "PERMANENT", "REPORTED", 6),
    ]
    if settings.sample_seed:
        differences = [item for item in differences if item[0] == "10A-RTU-501"]  # one waiting to be verified
    for index, (tag, number, text, permanence, status, days_ago) in enumerate(differences):
        equipment = by_tag.get(tag)
        if not equipment:
            continue
        slug = _slug(equipment.section)
        reported = now - timedelta(days=days_ago)
        db.add(DrawingDifference(
            id=f"DIFF-DEMO-{index + 1:03d}", equipment_id=equipment.id, drawing_id=numbers.get(number), drawing_number_text=number,
            description=text, permanence=permanence, reported_by_id=f"USER-st-{slug}", reported_at=reported, status=status,
            verified_by_id=f"USER-ct-{slug}" if status == "VERIFIED" else None,
            verified_at=reported + timedelta(days=1) if status == "VERIFIED" else None,
        ))

    # An approved expert session from an experienced colleague, written up by a junior colleague.
    rtu = by_tag.get("10A-RTU-501")
    if rtu:
        slug = _slug(rtu.section)
        expert = "USER-pt-systems-automation" if rtu.section == "Systems Automation" else f"USER-senior-engineer-{slug}"
        db.add(ExpertSession(
            id="EXPERT-DEMO-001", expert_id=expert, scribe_id=f"USER-st-{slug}", equipment_type="RTU", section=rtu.section,
            title="RTUs: why they drop off SCADA and what to check first",
            how_it_fails="Most often the radio or serial link, not the RTU itself. Second: the 24 V supply sagging when the battery is old.",
            first_checks="1. Link LED on the radio. 2. Battery voltage under load (should stay above 24 V). 3. Serial cable seated at both ends.",
            what_fools_people="The RTU shows healthy locally while SCADA says offline: that is the link, not the RTU. Do not reload the configuration first.",
            tricks="Power-cycle the radio before the RTU; it recovers in two minutes. Keep a spare serial cable in the panel.",
            parts="Serial cable, radio fuse, 24 V battery pack.",
            safety="Panel is live; follow the isolation procedure before touching terminals.",
            status="APPROVED", reviewer_id=f"USER-ct-{slug}", created_at=now - timedelta(days=12), decided_at=now - timedelta(days=11),
        ))

    # Ask the expert: a question with an accepted answer.
    level = by_tag.get("11-LT-501")
    if level:
        slug = _slug(level.section)
        db.add(ExpertQuestion(id="QUESTION-DEMO-001", equipment_type="LT", section=level.section, asked_by_id=f"USER-st-{slug}",
                              text="Tank 501 level reading creeps up at night with no transfer running. What should I check first?",
                              status="ANSWERED", created_at=now - timedelta(days=9)))
        db.flush()
        db.add(ExpertAnswer(id="ANSWER-DEMO-001", question_id="QUESTION-DEMO-001", author_id=f"USER-senior-engineer-{slug}",
                            text="Check for condensation in the transmitter housing first: it shows as a slow rise when it cools at night. "
                                 "Dry it, replace the gland seal, and compare with a manual dip before recalibrating.",
                            accepted=1, accepted_by_id=f"USER-st-{slug}", accepted_at=now - timedelta(days=8),
                            created_at=now - timedelta(days=8, hours=6)))

    # One past award, so the awards wall is not empty (illustrative).
    month = (now.replace(day=1) - timedelta(days=1)).replace(day=1) - timedelta(days=1)
    db.add(Award(id="AWARD-DEMO-001", award_type="MONTH", period_key=month.strftime("%Y-%m"), scope="Overall",
                 user_id="USER-senior-engineer-systems-automation",
                 citation="Wrote the level transmitter procedures that colleagues used to fix four repeat faults first time.",
                 prize="Certificate and voucher (illustrative)", decided_by_id="USER-hr", created_at=now - timedelta(days=20)))
    db.commit()
