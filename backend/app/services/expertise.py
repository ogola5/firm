"""Expert knowledge: know-how held by only a few people, and how it is shared.

"Known by few" is computed from the work records only: for each equipment type in each section, who has
actually fixed it (successful interventions), how many people that is, and whether a procedure or an
expert session has been written. No personal dates or plans are used: know-how is worth sharing whatever
the reason someone might not be there (leave, a transfer, another shift, a busy day).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.wording import plural
from app.models import Equipment, ExpertSession, Fault, Intervention, ProcedureUpdate, User
from app.services.catalogue import type_name, type_of

# Fewer than this many fixes in the records is too little to say anything.
MIN_FIXES = 2


def knowledge_at_risk(db: Session, section: str | None = None, today: date | None = None) -> list[dict]:
    """Equipment types whose know-how sits with one or two people, especially where little is written down."""
    fixes: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    rows = db.execute(
        select(Intervention.actor_id, Equipment.tag, Equipment.section)
        .join(Fault, Intervention.fault_id == Fault.id).join(Equipment, Fault.equipment_id == Equipment.id)
        .where(Intervention.outcome == "SUCCESS", Fault.equipment_confirmed == 1)
    ).all()
    for actor_id, tag, equipment_section in rows:
        fixes[(equipment_section, type_of(tag))][actor_id] += 1
    procedures: dict[tuple[str, str], int] = defaultdict(int)
    for tag, equipment_section in db.execute(
        select(Equipment.tag, Equipment.section).join(Fault, Fault.equipment_id == Equipment.id)
        .join(ProcedureUpdate, ProcedureUpdate.fault_id == Fault.id).where(ProcedureUpdate.status == "APPROVED")
    ).all():
        procedures[(equipment_section, type_of(tag))] += 1
    sessions: dict[tuple[str, str], int] = defaultdict(int)
    for item in db.scalars(select(ExpertSession).where(ExpertSession.status == "APPROVED")):
        sessions[(item.section, item.equipment_type)] += 1
    names = {person.id: person.display_name for person in db.scalars(select(User))}

    results = []
    for (equipment_section, code), by_person in fixes.items():
        if section and equipment_section != section:
            continue
        total = sum(by_person.values())
        if total < MIN_FIXES:
            continue
        ranked = sorted(by_person.items(), key=lambda pair: -pair[1])
        best = [(person_id, count) for person_id, count in ranked[:2] if person_id in names]
        share = sum(count for _, count in ranked[:2]) / total
        people = len(by_person)
        written = procedures[(equipment_section, code)] + sessions[(equipment_section, code)]
        if people <= 2 and written == 0:
            level = "HIGH"
        elif people <= 2 or written == 0 or share >= 0.75:
            level = "MEDIUM"
        else:
            level = "LOW"
        who = ", ".join(names[person_id] for person_id, _ in best)
        reasons = [f"{round(share * 100)}% of successful fixes by {who}" if people > 1 else f"Only {who} has fixed one",
                   f"{plural(people, 'person', 'people')} {'has' if people == 1 else 'have'} fixed one in all",
                   f"{plural(procedures[(equipment_section, code)], 'procedure')} and {plural(sessions[(equipment_section, code)], 'expert session')} written"]
        results.append({
            "section": equipment_section, "equipment_type": code, "equipment_type_name": type_name(code),
            "level": level, "share_top": round(share * 100), "successful_fixes": total,
            "people": people, "procedures": procedures[(equipment_section, code)],
            "expert_sessions": sessions[(equipment_section, code)],
            "experts": [{"user_id": person_id, "name": names[person_id], "fixes": count} for person_id, count in best],
            "reasons": reasons,
            "suggestion": (f"Ask {who} to share what they know in an expert session, and pair a colleague with them "
                           "on the next jobs of this type." if level != "LOW" else "Well shared: keep the procedures up to date."),
        })
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    return sorted(results, key=lambda row: (order[row["level"]], -row["share_top"], row["equipment_type"]))


def equipment_types(db: Session, section: str | None = None) -> list[dict]:
    """The equipment types present (for pick-lists), with names."""
    query = select(Equipment.tag, Equipment.section).where(~Equipment.tag.like("UNCONFIRMED-%"))
    if section:
        query = query.where(Equipment.section == section)
    seen: dict[tuple[str, str], int] = defaultdict(int)
    for tag, equipment_section in db.execute(query).all():
        seen[(type_of(tag), equipment_section)] += 1
    return [{"code": code, "name": type_name(code), "section": equipment_section, "count": count}
            for (code, equipment_section), count in sorted(seen.items())]
