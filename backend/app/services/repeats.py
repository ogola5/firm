"""Repeat faults: is this breakdown one we have seen before, and what happened last time?

For a fault on confirmed equipment, looking only at OTHER faults reported before it:
1. same_fault: same equipment, same symptom, within 90 days.
2. same_equipment: same equipment, a different symptom, within 90 days.
3. same_system: other equipment in the same system, within 30 days.
4. linked: faults a person said are the same problem ("same as" link), either direction, any age.
Unconfirmed equipment: only the links. Everything is filtered to faults the person may see.

Links are FaultEvent rows ("LINKED_AS_REPEAT" on the later fault); learned names go into Equipment.aliases.
No new tables.
"""
from __future__ import annotations

import json
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Diagnosis, Equipment, Fault, FaultAssignment, FaultEvent, Intervention, ProcedureUpdate, System, User,
    utc_datetime, utcnow,
)
from app.services.access import TECHNICAL_ROLES, require_equipment_scope, require_fault_scope, require_roles
from app.services.assistant import ATTENDED_EVENTS, DONE, PLAIN_STATUS, _may_see, _people, _visible_equipment
from app.services.audit import add_event
from app.services.equipment_search import STOP_WORDS, SYNONYMS, _terms, _words, match_score, rank_equipment
from app.services.wording import plural, times

LINK_EVENT = "LINKED_AS_REPEAT"
CHECKED_EVENT = "REPEAT_CHECKED"
EQUIPMENT_DAYS = 90
SYSTEM_DAYS = 30
CAME_BACK_DAYS = 30
LABELS = {
    "same_fault": "Same fault on this equipment, last 90 days",
    "same_equipment": "Other faults on this equipment, last 90 days",
    "same_system": "Same system, last 30 days",
    "linked": "Linked by a person as the same problem",
}
ALIAS_MAX = 60
ALIASES_TOTAL = 300
TAG_LIKE = re.compile(r"\b\d+[a-z]?-[a-z]+-\d+[a-z]?\b")


# ---------------------------------------------------------------- small helpers

def _ago(days: int) -> str:
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"


def _days_between(later, earlier) -> int:
    return max(0, int((utc_datetime(later) - utc_datetime(earlier)).total_seconds() // 86400))


def _payload(event: FaultEvent) -> dict:
    try:
        value = json.loads(event.payload or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _equipment(fault: Fault) -> Equipment | None:
    return fault.equipment if fault.equipment_confirmed and fault.equipment else None


def earlier_fault(fault: Fault, why: str = "") -> dict:
    """One fault as shown in a repeat list (EarlierFault)."""
    equipment = _equipment(fault)
    return {
        "id": fault.id,
        "reference": fault.reference,
        "equipment_tag": equipment.tag if equipment else "",
        "equipment_name": equipment.name if equipment else (fault.reported_equipment_text or "equipment not identified"),
        "symptom": fault.symptom,
        "reported_at": utc_datetime(fault.created_at).isoformat(),
        "days_ago": _days_between(utcnow(), fault.created_at),
        "status": PLAIN_STATUS.get(fault.status, "being worked on"),
        "why": why,
    }


def _taken_ids(db: Session, fault: Fault) -> list[str]:
    """Who took the job: from the job, its section assignments, or its history (the sample data has only the history)."""
    ids = [item.assigned_user_id for item in db.scalars(
        select(FaultAssignment).where(FaultAssignment.fault_id == fault.id).order_by(FaultAssignment.created_at))]
    ids += [fault.assigned_user_id, *db.scalars(select(FaultEvent.actor_id).where(
        FaultEvent.fault_id == fault.id, FaultEvent.event_type.in_(ATTENDED_EVENTS)).order_by(FaultEvent.created_at))]
    return [item for item in dict.fromkeys(ids) if item]


def _named(db: Session, ids: list[str]) -> tuple[list[str], list[str]]:
    """(ids, names) in the same order, people that exist only."""
    ids = [item for item in dict.fromkeys(ids) if item]
    people = {person.id: person.display_name for person in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    kept = [item for item in ids if item in people]
    return kept, [people[item] for item in kept]


def _fixer_ids(db: Session, fault: Fault) -> list[str]:
    worked = [*db.scalars(select(Intervention.actor_id).where(
        Intervention.fault_id == fault.id, Intervention.outcome == "SUCCESS").order_by(Intervention.created_at))]
    if worked:
        return worked
    return _taken_ids(db, fault) if fault.restored_at or fault.status in DONE else []


def fixed_by_name(db: Session, fault: Fault) -> str:
    return ", ".join(_named(db, _fixer_ids(db, fault))[1])


# ---------------------------------------------------------------- links

def _link_events(db: Session, fault_id: str) -> list[tuple[FaultEvent, str, str]]:
    """Every link touching this fault: (event, later fault id, earlier fault id)."""
    found = []
    for event in db.scalars(select(FaultEvent).where(FaultEvent.event_type == LINK_EVENT).order_by(FaultEvent.created_at)):
        earlier_id = str(_payload(event).get("earlier_fault_id") or "")
        if event.fault_id == fault_id or earlier_id == fault_id:
            found.append((event, event.fault_id, earlier_id))
    return found


def is_linked(db: Session, one_id: str, other_id: str) -> bool:
    return any({later, earlier} == {one_id, other_id} for _, later, earlier in _link_events(db, one_id))


def add_link(db: Session, actor: User, later: Fault, earlier: Fault, note: str) -> None:
    """Record "the later fault is the same as the earlier one" (no permission checks: the callers do them)."""
    add_event(db, later.id, LINK_EVENT, actor.id, {
        "earlier_fault_id": earlier.id, "earlier_reference": earlier.reference,
        "linked_by": actor.display_name, "note": note.strip()[:300],
    })
    db.flush()


# ---------------------------------------------------------------- the layers

def layers(db: Session, user: User, fault: Fault) -> list[dict]:
    """The non-empty repeat layers for this fault, in contract order, each fault newest first."""
    created = utc_datetime(fault.created_at)
    equipment = _equipment(fault)
    system = db.get(System, equipment.system_id) if equipment and equipment.system_id else None

    linked: list[dict] = []
    linked_ids: set[str] = set()
    for event, later_id, earlier_id in _link_events(db, fault.id):
        other_id = earlier_id if later_id == fault.id else later_id
        other = db.get(Fault, other_id) if other_id else None
        if not other or other.id == fault.id or other.id in linked_ids or not _may_see(user, other):
            continue
        linked_ids.add(other.id)
        payload = _payload(event)
        why = f"linked by {payload.get('linked_by')}" if payload.get("linked_by") else "linked by a person"
        other_equipment = _equipment(other)
        if system and other_equipment and other_equipment.id != equipment.id and other_equipment.system_id == system.id:
            why += f", same {system.name}"
        elif equipment and other_equipment and other_equipment.id == equipment.id:
            why += ", same equipment"
        if payload.get("note"):
            why += f": {payload['note']}"
        linked.append(earlier_fault(other, why))

    same_fault: list[dict] = []
    same_equipment: list[dict] = []
    same_system: list[dict] = []
    if equipment:
        on_equipment = db.scalars(select(Fault).where(
            Fault.equipment_id == equipment.id, Fault.equipment_confirmed == 1, Fault.id != fault.id,
            Fault.created_at < fault.created_at, Fault.created_at >= created - timedelta(days=EQUIPMENT_DAYS),
        ).order_by(Fault.created_at.desc())).all()
        symptom = (fault.symptom or "").strip().lower()
        for other in on_equipment:
            if not _may_see(user, other):
                continue
            if (other.symptom or "").strip().lower() == symptom:
                same_fault.append(earlier_fault(other, "same equipment, same fault"))
            else:
                same_equipment.append(earlier_fault(other, "same equipment"))
        if system:
            neighbours = [item.id for item in db.scalars(select(Equipment).where(
                Equipment.system_id == system.id, Equipment.id != equipment.id))]
            if neighbours:
                for other in db.scalars(select(Fault).where(
                    Fault.equipment_id.in_(neighbours), Fault.equipment_confirmed == 1, Fault.id != fault.id,
                    Fault.created_at < fault.created_at, Fault.created_at >= created - timedelta(days=SYSTEM_DAYS),
                ).order_by(Fault.created_at.desc())):
                    if _may_see(user, other):
                        same_system.append(earlier_fault(other, f"same {system.name}"))

    rows = [("same_fault", same_fault), ("same_equipment", same_equipment), ("same_system", same_system), ("linked", linked)]
    result = []
    for kind, faults in rows:
        if not faults:
            continue
        label = f"Same system ({system.name}), last 30 days" if kind == "same_system" and system else LABELS[kind]
        result.append({"kind": kind, "label": label, "faults": faults})
    return result


def came_back_after_fix(db: Session, user: User, fault: Fault) -> dict | None:
    """The latest earlier fault on the same equipment that was working again, if this one came within 30 days of it."""
    equipment = _equipment(fault)
    if not equipment:
        return None
    for other in db.scalars(select(Fault).where(
        Fault.equipment_id == equipment.id, Fault.equipment_confirmed == 1, Fault.id != fault.id,
        Fault.created_at < fault.created_at, Fault.restored_at.is_not(None),
    ).order_by(Fault.restored_at.desc())):
        restored = utc_datetime(other.restored_at)
        if restored > utc_datetime(fault.created_at):
            continue  # restored after this one was reported: not "came back"
        if not _may_see(user, other):
            continue
        # Whole days, rounded: back 5 days 20 hours after the fix reads "6 days".
        days = round((utc_datetime(fault.created_at) - restored).total_seconds() / 86400)
        if days > CAME_BACK_DAYS:
            return None
        return {"days": days, "fixed_by": fixed_by_name(db, other), "reference": other.reference}
    return None


def last_time(db: Session, user: User, fault: Fault, found: list[dict] | None = None) -> dict | None:
    """The single most useful earlier fault, in full: who fixed it, what worked, what did not."""
    found = layers(db, user, fault) if found is None else found
    by_kind = {layer["kind"]: layer["faults"] for layer in found}
    created = utc_datetime(fault.created_at)
    earlier: list[tuple[Fault, str]] = []
    for kind in ("same_fault", "linked", "same_equipment"):
        for item in by_kind.get(kind, []):
            other = db.get(Fault, item["id"])
            if other and utc_datetime(other.created_at) < created:
                earlier.append((other, item["why"]))
    # The most useful: the first (in layer order) that someone fixed; a job still open teaches nothing yet.
    pick, why = next(((other, why) for other, why in earlier if _fixer_ids(db, other)), (None, ""))
    if not pick:
        pick, why = _top_similar_with_fix(db, user, fault)
    if not pick and earlier:
        pick, why = earlier[0]
    return last_time_of(db, pick, why) if pick else None


def _top_similar_with_fix(db: Session, user: User, fault: Fault) -> tuple[Fault | None, str]:
    from app.services.analytics.facts import load_facts
    from app.services.analytics.similarity import similar_faults

    facts = load_facts(db)
    target = next((item for item in facts if item.id == fault.id), None)
    if not target:
        return None, ""
    for item in similar_faults(target, facts, utcnow(), 5):
        if not item["worked"]:
            continue
        other = db.get(Fault, item["fault_id"])
        if other and _may_see(user, other):
            reasons = item.get("reasons") or []
            why = "similar: " + ", ".join(str(reason) for reason in reasons[:2]) if reasons else "similar fault"
            return other, why
        break  # only the top similar fault with a fix that worked
    return None, ""


def last_time_of(db: Session, fault: Fault, why: str = "") -> dict:
    diagnoses = db.scalars(select(Diagnosis).where(Diagnosis.fault_id == fault.id).order_by(Diagnosis.created_at)).all()
    attempts = db.scalars(select(Intervention).where(Intervention.fault_id == fault.id).order_by(Intervention.created_at)).all()
    ids, names = _named(db, _fixer_ids(db, fault))
    people = _people(db, fault)
    procedure = db.scalars(select(ProcedureUpdate).where(
        ProcedureUpdate.fault_id == fault.id, ProcedureUpdate.status == "APPROVED",
    ).order_by(ProcedureUpdate.version.desc())).first()
    hours = None
    if fault.restored_at:
        hours = round((utc_datetime(fault.restored_at) - utc_datetime(fault.created_at)).total_seconds() / 3600, 1)
    return {
        **earlier_fault(fault, why),
        "fixed_by": names,
        "fixed_by_ids": ids,
        "helpers": [name for name in people["helpers"] if name not in names],
        "cause": "; ".join(dict.fromkeys(item.possible_cause for item in diagnoses if item.possible_cause))[:300],
        "worked": list(dict.fromkeys(item.corrective_action for item in attempts if item.outcome == "SUCCESS"))[:5],
        "did_not_work": list(dict.fromkeys(item.corrective_action for item in attempts if item.outcome == "FAILED"))[:5],
        "hours_to_restore": hours,
        "procedure": {"id": procedure.id, "reference": procedure.reference, "title": procedure.title} if procedure else None,
    }


def _headline(came_back: dict | None, found: list[dict]) -> str:
    by_kind = {layer["kind"]: layer["faults"] for layer in found}
    if came_back:
        days = came_back["days"]
        when = "the same day" if days == 0 else f"{plural(days, 'day')} after"
        who = f"{came_back['fixed_by']} fixed it" if came_back["fixed_by"] else "it was fixed"
        return f"Came back {when} {who}"
    if by_kind.get("same_fault"):
        return f"Same fault {times(len(by_kind['same_fault']) + 1)} in 90 days"
    if by_kind.get("same_equipment"):
        return f"Seen before on this equipment: {times(len(by_kind['same_equipment']))} in 90 days"
    if by_kind.get("linked"):
        item = by_kind["linked"][0]
        what = item["equipment_tag"] or item["reference"]
        line = f"Linked: {what} {item['symptom'].lower()} {_ago(item['days_ago'])}"
        system = re.search(r", same (.+?)(?::|$)", item["why"])
        if system and system.group(1) != "equipment":
            line += f", same {system.group(1)}"
        return line
    if by_kind.get("same_system"):
        items = by_kind["same_system"]
        line = f"Same system: {items[0]['equipment_tag']} {items[0]['symptom'].lower()}, {_ago(items[0]['days_ago'])}"
        if len(items) > 1:
            line += f" (and {plural(len(items) - 1, 'other fault')})"
        return line
    return ""


def repeat_payload(db: Session, user: User, fault: Fault) -> dict:
    """GET /api/v1/faults/{id}/repeat."""
    found = layers(db, user, fault)
    came_back = came_back_after_fix(db, user, fault)
    return {
        "is_repeat": bool(found),
        "headline": _headline(came_back, found),
        "came_back_after_fix": came_back,
        "layers": found,
        "last_time": last_time(db, user, fault, found),
    }


# ---------------------------------------------------------------- "is it the same as ...?" while reporting

def _meaningful(text: str) -> set[str]:
    return {word for word in _terms(text) if word not in STOP_WORDS and (len(word) >= 3 or word.isdigit())}


def possible_repeats(db: Session, user: User, q: str, equipment_id: str | None = None, limit: int = 3) -> list[dict]:
    q = " ".join((q or "").split())
    if len(q) < 3:
        return []
    since = utcnow() - timedelta(days=EQUIPMENT_DAYS)
    scored: dict[str, tuple[float, str]] = {}

    def offer(fault: Fault, score: float, why: str) -> None:
        # A fault someone fixed carries the lesson: it ranks above open reports on the same equipment
        # (so a few new reports on the valve never push last week's fix out of the three cards).
        # Less than the 100 between equipment ranks: the best-matching equipment still comes first.
        if fault.restored_at or fault.status in DONE:
            score += 50
        if fault.id not in scored or scored[fault.id][0] < score:
            scored[fault.id] = (score, why)

    def recent_on(equipment_ids: list[str]) -> list[Fault]:
        return list(db.scalars(select(Fault).where(
            Fault.equipment_id.in_(equipment_ids), Fault.equipment_confirmed == 1, Fault.created_at >= since,
        ).order_by(Fault.created_at.desc()).limit(10)))

    if equipment_id:
        chosen = db.get(Equipment, equipment_id)
        if chosen:
            require_equipment_scope(user, chosen)
            for fault in recent_on([chosen.id]):
                offer(fault, 1000, "same equipment")
    asked = _meaningful(q)
    for rank, item in enumerate(rank_equipment(_visible_equipment(db, user), q)[:3]):
        words = set(_words(" ".join((item.tag, item.name, item.aliases or ""))))
        shared = [word for word in _terms(q) if ({word} | SYNONYMS.get(word, set())) & words]
        why = "matches your words: " + ", ".join(dict.fromkeys(shared)) if shared else "matches your words"
        for fault in recent_on([item.id]):
            offer(fault, 500 - rank * 100, why)
    if len(asked) >= 2:
        for fault in db.scalars(select(Fault).where(Fault.created_at >= since).order_by(Fault.created_at.desc()).limit(300)):
            text = " ".join((fault.description or "", fault.reported_equipment_text or ""))
            shared = sorted(asked & set(_words(text)), key=lambda word: q.lower().find(word))
            if len(shared) >= 2:
                offer(fault, 10 * len(shared), "matches your words: " + ", ".join(shared))
    ranked = sorted(scored.items(), key=lambda entry: -entry[1][0])
    rows = []
    for fault_id, (score, why) in ranked:
        fault = db.get(Fault, fault_id)
        if not fault or not _may_see(user, fault):
            continue
        rows.append({**earlier_fault(fault, why), "equipment_id": fault.equipment_id if fault.equipment_confirmed else "",
                     "fixed_by": fixed_by_name(db, fault)})
        if len(rows) >= limit:
            break
    # Best first; equal scores newest first.
    return rows


# ---------------------------------------------------------------- "same as" from the fault page

def link(db: Session, user: User, fault_id: str, earlier_fault_id: str, note: str = "") -> dict:
    """POST /api/v1/faults/{id}/same-as. The caller commits."""
    require_roles(user, *TECHNICAL_ROLES)
    later = db.get(Fault, fault_id)
    earlier = db.get(Fault, earlier_fault_id) if earlier_fault_id else None
    if not later or not earlier:
        raise HTTPException(status_code=404, detail="Fault not found")
    require_fault_scope(user, later)
    require_fault_scope(user, earlier)
    if later.id == earlier.id:
        raise HTTPException(status_code=422, detail="A fault cannot be the same as itself")
    if utc_datetime(earlier.created_at) >= utc_datetime(later.created_at):
        raise HTTPException(status_code=422, detail="Pick a fault reported before this one")
    if is_linked(db, later.id, earlier.id):
        raise HTTPException(status_code=409, detail="These faults are already linked")
    # Equipment is never changed here, even when the later fault's equipment is not confirmed yet.
    add_link(db, user, later, earlier, note)
    return repeat_payload(db, user, later)


def link_from_report(db: Session, user: User, fault: Fault, earlier_fault_id: str) -> bool:
    """The reporter said "yes, same one": link it if they may see it (never fails the report)."""
    earlier = db.get(Fault, earlier_fault_id) if earlier_fault_id else None
    if not earlier or earlier.id == fault.id or not _may_see(user, earlier):
        return False
    if is_linked(db, fault.id, earlier.id):
        return False
    add_link(db, user, fault, earlier, f"Reporter said it is the same as {earlier.reference}")
    return True


# ---------------------------------------------------------------- learning the names people use

def _clean(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9\- ]+", " ", (text or "").lower()).split())


def learn_alias(db: Session, equipment: Equipment | None, text: str) -> bool:
    """Remember what someone called this equipment, if it is not already how it is known."""
    if not equipment or equipment.tag.startswith("UNCONFIRMED-"):
        return False
    cleaned = _clean(text)
    if len(cleaned) < 3:
        return False
    if any(tag != equipment.tag.lower() for tag in TAG_LIKE.findall(cleaned)):
        return False  # names another tag (e.g. a suggestion that turned out wrong)
    if match_score(equipment, cleaned) >= 1000:
        return False
    known = set(_words(" ".join((equipment.tag, equipment.name, equipment.aliases or ""))))
    terms = [word for word in _terms(cleaned) if word not in STOP_WORDS]
    if not terms or all(word in known for word in terms):
        return False
    if len(cleaned) > ALIAS_MAX:
        cleaned = cleaned[:ALIAS_MAX].rsplit(" ", 1)[0].strip()
    existing = [item.strip() for item in (equipment.aliases or "").split(",") if item.strip()]
    if cleaned in {item.lower() for item in existing}:
        return False
    joined = ", ".join([*existing, cleaned])
    if len(joined) > ALIASES_TOTAL:
        return False
    equipment.aliases = joined
    db.flush()
    return True


def check_after_confirm(db: Session, user: User, fault: Fault) -> dict:
    """Equipment confirmed later: learn the name the reporter used, and note it if it is a repeat."""
    db.flush()
    learn_alias(db, _equipment(fault), fault.reported_equipment_text)
    payload = repeat_payload(db, user, fault)
    if payload["is_repeat"]:
        add_event(db, fault.id, CHECKED_EVENT, user.id, {"is_repeat": True, "headline": payload["headline"]})
    return payload
