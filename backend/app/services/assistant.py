"""The assistant ("Ask"): answers questions from the app's own records, within the asker's permissions.

1. Find: equipment and its system named in the question, past faults (causes, what worked, what didn't),
   approved procedures and expert know-how, using the same search and the same scope rules as the screens.
   Nothing outside the asker's permissions is ever collected, so it cannot reach the answer.
2. Answer from the records alone (always available), and, when an OpenRouter key and model are set,
   have the model write it in plain words from those records only, citing their references.
3. Every question is kept with its answer and sources, for feedback and for checking quality.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter
from datetime import timedelta
from statistics import median

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.wording import plural, times
from app.core.config import settings
from app.models import (
    AssistantQuestion, Diagnosis, Equipment, ExpertSession, Fault, FaultAssignment, FaultEvent, FaultHelper, Intervention, ProcedureUpdate,
    System, SystemChange, User, utc_datetime, utcnow,
)
from app.services import text_search
from app.services.analytics.periods import local_zone
from app.services.access import region_filter, require_fault_scope, role_key
from app.services.catalogue import CAUSE_CATEGORIES, type_name, type_of
from app.services.equipment_search import rank_equipment

logger = logging.getLogger("kpc")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT_SECONDS = 45
# The most recent run of the model, for the health page.
status = {"last_ok_at": None, "last_error": "", "last_model": ""}

# Words that say what kind of question it is, not what it is about.
QUESTION_WORDS = {
    "what", "why", "how", "when", "where", "which", "who", "could", "would", "should", "can", "may", "might", "i", "we", "you",
    "me", "my", "see", "show", "tell", "give", "explain", "about", "does", "do", "did", "is", "are", "was", "were", "has", "have",
    "had", "been", "be", "it", "its", "work", "works", "working", "worked", "operation", "operate", "operates", "cause", "causes",
    "caused", "causing", "the", "of", "on", "with", "them", "their", "they", "this", "that", "these", "please", "component",
    "components", "parts", "there", "any", "if", "occurred", "happened", "before", "again", "keep", "keeps", "all", "and", "or",
    "to", "for", "in", "a", "an", "from", "so", "also", "know", "need", "want", "fix", "fixed", "repair", "repaired", "problem",
}
# Levels: who reads the answer, and how it should be written for them.
STYLE = {
    "technician": "Write for a maintenance technician: what to check first and what to do, in short numbered steps, "
                  "then what did not work before. Mention safety and isolation before any hands-on step.",
    "lead": "Write for a Chief Technician or engineer: the likely causes in order with how often each occurred, what worked "
            "and what did not, patterns across faults, and anything that needs a decision.",
    "manager": "Write for a manager: a short summary of how often it happens, the main causes, what fixes it, and what "
               "would stop it recurring. No step-by-step instructions.",
    "operations": "Write for a control-room operator: what it usually means, what to tell maintenance, and what not to try. "
                  "No technical repair steps.",
    "executive": "Write for an executive: two or three sentences on how often it happens and whether it is under control.",
}


def level(user: User) -> str:
    key = role_key(user)
    if key in ("technician_st", "technician_pt", "systems_automation", "assistant_engineer", "engineer"):
        return "technician"
    if key in ("technician_ct", "senior_engineer", "chief_engineer"):
        return "lead"
    if key == "operations":
        return "operations"
    if key == "managing_director":
        return "executive"
    return "manager"


FILLER = {"own", "itself", "themselves", "randomly", "suddenly", "sometimes", "always", "keeps", "usually", "often"}


def _singular(word: str) -> str:
    """valves -> valve, batteries -> battery; leaves tags, numbers and words like "pass" alone."""
    if len(word) <= 3 or any(char.isdigit() for char in word) or "-" in word:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _content(question: str) -> str:
    words = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", question.lower())
    return " ".join(_singular(word) for word in words if word not in QUESTION_WORDS and word not in FILLER)


def _visible_equipment(db: Session, user: User) -> list[Equipment]:
    query = select(Equipment).where(~Equipment.tag.like("UNCONFIRMED-%"))
    in_region = region_filter(user)
    if in_region is not None:
        query = query.where(in_region)
    return list(db.scalars(query))


def _may_see(user: User, fault: Fault) -> bool:
    try:
        require_fault_scope(user, fault)
        return True
    except HTTPException:
        return False


def _case(db: Session, fault: Fault) -> dict:
    diagnoses = db.scalars(select(Diagnosis).where(Diagnosis.fault_id == fault.id).order_by(Diagnosis.created_at)).all()
    attempts = db.scalars(select(Intervention).where(Intervention.fault_id == fault.id).order_by(Intervention.created_at)).all()
    equipment = fault.equipment if fault.equipment_confirmed else None
    return {
        "reference": fault.reference, "id": fault.id,
        "equipment": f"{equipment.tag} ({equipment.name})" if equipment else (fault.reported_equipment_text or "equipment not identified"),
        "date": utc_datetime(fault.created_at).date().isoformat(), "symptom": fault.symptom, "status": fault.status,
        "reported": (fault.description or "").split("\n")[0][:220],
        "cause": "; ".join(dict.fromkeys(item.possible_cause for item in diagnoses if item.possible_cause))[:240],
        "did_not_work": [item.corrective_action for item in attempts if item.outcome == "FAILED"][:3],
        "worked": [item.corrective_action for item in attempts if item.outcome == "SUCCESS"][:2],
    }


# Questions about totals, rankings or comparisons ("which section has most faults", "how many", "time saved"):
# a keyword search cannot answer them, so they also get the totals by section.
OVERVIEW_QUESTION = re.compile(
    r"\b(how many|how much|how often|most|least|fewest|count|counts|total|totals|number of|compare|comparison|rank|ranking|"
    r"trend|trends|average|median|overall|statistics|stats|saved|saving|savings|per section|by section|each section|"
    r"which (section|station|region|team|equipment|type)|(section|sections|station|stations|region|regions)\b.*\bfaults?|"
    r"faults?\b.*\b(section|sections|station|stations|region|regions))\b")
DONE = ("RESTORED", "CLOSED")


def wants_overview(question: str) -> bool:
    return bool(OVERVIEW_QUESTION.search(question.lower()))


def overview(db: Session, user: User, everything: bool = False) -> dict:
    """Fault totals by section over every fault this person may see (not a search result)."""
    faults = [fault for fault in db.scalars(select(Fault)) if everything or _may_see(user, fault)]
    year_ago = utcnow() - timedelta(days=365)
    sections: dict[str, dict] = {}
    restore: dict[str, list[float]] = {}
    repeats: Counter = Counter()
    for fault in faults:
        name = fault.assigned_section or (fault.equipment.section if fault.equipment else "") or "Not yet sent to a section"
        row = sections.setdefault(name, {"section": name, "all_faults": 0, "open_now": 0, "last_12_months": 0})
        row["all_faults"] += 1
        row["open_now"] += int(fault.status not in DONE)
        created = utc_datetime(fault.created_at)
        row["last_12_months"] += int(created >= year_ago)
        if fault.restored_at:
            restore.setdefault(name, []).append((utc_datetime(fault.restored_at) - created).total_seconds() / 3600)
        if fault.equipment_confirmed and fault.equipment and created >= year_ago:
            repeats[f"{fault.equipment.tag} ({fault.equipment.name})"] += 1
    for name, hours in restore.items():
        sections[name]["median_hours_to_restore"] = round(median(hours), 1)
        sections[name]["restored_faults_behind_that_median"] = len(hours)
    return {
        "what_this_is": "Totals over ALL faults this person may see in the whole system (not only the search matches).",
        "all_faults": len(faults),
        "open_now": sum(int(fault.status not in DONE) for fault in faults),
        "by_section": sorted(sections.values(), key=lambda row: (-row["open_now"], -row["all_faults"])),
        "equipment_with_repeat_faults_last_12_months": [{"equipment": name, "faults": count}
                                                        for name, count in repeats.most_common(5) if count >= 2],
        "time_saved": "Not measured. Time to restore is recorded for every fault, but there is no before-and-after "
                      "comparison yet, so no hours-saved figure exists. Do not estimate one.",
        "more_detail": "Analytics page (trends, restore times, repeats, with the number of faults behind each figure).",
    }


# Questions about the latest work ("who attended the last breakdown", "what happened today"): a word search
# cannot answer them, so they also get the most recent faults with who took them, helped and wrote them up.
RECENT_QUESTION = re.compile(
    r"\b(last|latest|most recent|recent|recently|newest|today|yesterday|this week|this morning|last night|"
    r"who (attended|took|takes|fixed|worked|handled|responded|repaired|came|went|is on|was on))\b")
PLAIN_STATUS = {"REPORTED": "reported, nobody has taken it yet", "TRIAGED": "sent to a section, nobody has taken it yet",
                "ASSIGNED": "sent to a section, nobody has taken it yet", "ACKNOWLEDGED": "taken, not yet on site",
                "ON_SITE": "someone is on site", "RESTORED": "working again, waiting for Operations to confirm",
                "CLOSED": "working again and confirmed"}
# History entries that show who attended in person (taking the job, arriving on site).
ATTENDED_EVENTS = ("FAULT_ACKNOWLEDGE", "FAULT_ON_SITE")


def wants_recent(question: str) -> bool:
    return bool(RECENT_QUESTION.search(question.lower()))


def _local(value) -> str:
    return utc_datetime(value).astimezone(local_zone()).strftime("%d %b %Y %H:%M") if value else ""


def _names(db: Session, ids) -> list[str]:
    ids = [item for item in dict.fromkeys(ids) if item]
    people = {person.id: person.display_name for person in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    return [people[item] for item in ids if item in people]


def recent(db: Session, user: User, equipment_ids: list[str] | None = None, limit: int = 5) -> list[dict]:
    """The latest faults this person may see (on the given equipment, if any), newest first, with who attended each."""
    rows = []
    query = select(Fault).order_by(Fault.created_at.desc()).limit(80)
    if equipment_ids:
        query = query.where(Fault.equipment_id.in_(equipment_ids), Fault.equipment_confirmed == 1)
    for fault in db.scalars(query):
        if not _may_see(user, fault):
            continue
        assignments = db.scalars(select(FaultAssignment).where(FaultAssignment.fault_id == fault.id)
                                 .order_by(FaultAssignment.created_at)).all()
        helpers = db.scalars(select(FaultHelper.user_id).where(FaultHelper.fault_id == fault.id)).all()
        writers = [*db.scalars(select(Diagnosis.author_id).where(Diagnosis.fault_id == fault.id)),
                   *db.scalars(select(Intervention.actor_id).where(Intervention.fault_id == fault.id))]
        equipment = fault.equipment if fault.equipment_confirmed else None
        rows.append({
            "reference": fault.reference, "id": fault.id,
            "equipment": f"{equipment.tag} ({equipment.name})" if equipment else (fault.reported_equipment_text or "equipment not identified"),
            "symptom": fault.symptom, "reported_at": _local(fault.created_at),
            "reported_by": (_names(db, [fault.reporter_id]) or [""])[0],
            "status": PLAIN_STATUS.get(fault.status, "being worked on"),
            "section": fault.assigned_section or "",
            "taken_by": _names(db, [item.assigned_user_id for item in assignments] + [fault.assigned_user_id] + list(db.scalars(
                select(FaultEvent.actor_id).where(FaultEvent.fault_id == fault.id, FaultEvent.event_type.in_(ATTENDED_EVENTS))
                .order_by(FaultEvent.created_at)))),
            "helpers": _names(db, helpers),
            "wrote_up": _names(db, writers),
            "working_again_at": _local(fault.restored_at),
        })
        if len(rows) >= limit:
            break
    return rows


def gather(db: Session, user: User, question: str) -> dict:
    """The records that answer the question, within this person's permissions."""
    key = role_key(user)
    content = _content(question)
    found: dict = {"equipment": [], "system": None, "faults": [], "causes": [], "procedures": [], "experts": [], "counts": {},
                   "overview": None, "recent": []}
    if key == "hr_officer":
        return found  # no maintenance records for this role
    sees_records = key != "managing_director"
    if wants_overview(question):
        found["overview"] = overview(db, user, everything=not sees_records)

    equipment = rank_equipment(_visible_equipment(db, user), content or question)[:2] if (content or question) else []
    if sees_records and wants_recent(question):
        # "Who attended the last breakdown on 21B-P-401A?" -> that equipment's latest; otherwise the latest anywhere.
        found["recent"] = recent(db, user, [item.id for item in equipment[:1]])
    if (found["overview"] or found["recent"]) and not equipment:
        # A totals or latest-work question about nothing in particular: those answer it; a word search would only add noise.
        content = ""
    found["equipment"] = [{"tag": item.tag, "name": item.name, "section": item.section, "station": item.station,
                           "location": item.location, "criticality": item.criticality, "id": item.id} for item in equipment]

    # The system the equipment belongs to: what it is, how its parts connect, its limitations and changes.
    system = db.get(System, equipment[0].system_id) if equipment and equipment[0].system_id else None
    if not system and content:
        system = next((item for item in db.scalars(select(System))
                       if all(word in item.name.lower() for word in content.split()[:2])), None)
    if system:
        parts = db.scalars(select(Equipment).where(Equipment.system_id == system.id).order_by(Equipment.tag)).all()
        changes = db.scalars(select(SystemChange).where(SystemChange.system_id == system.id)
                             .order_by(SystemChange.changed_on.desc()).limit(3)).all()
        found["system"] = {
            "id": system.id, "name": system.name, "station": system.station, "legacy": bool(system.legacy),
            "description": system.description, "how_it_connects": system.how_it_connects, "limitations": system.known_limitations,
            "parts": [{"tag": item.tag, "name": item.name, "type": type_name(type_of(item.tag)), "section": item.section} for item in parts],
            "changes": [f"{item.changed_on}: {item.what_changed}" for item in changes],
        }

    # Past faults: on the equipment named, and any whose report, cause or fix matches the question.
    candidates: list[Fault] = []
    if equipment:
        candidates += db.scalars(select(Fault).where(Fault.equipment_id.in_([item.id for item in equipment]),
                                                     Fault.equipment_confirmed == 1).order_by(Fault.created_at.desc()).limit(6)).all()
    if content:
        ids = text_search.ranked_fault_ids(db, content, limit=20)
        if not ids:  # a long question: try its words one by one and keep the faults most of them point to
            tally: Counter = Counter()
            for word in content.split()[:6]:
                tally.update(text_search.ranked_fault_ids(db, word, limit=30))
            ids = [fault_id for fault_id, hits in tally.most_common(12) if hits >= max(1, min(2, len(content.split())))]
        candidates += [fault for fault in (db.get(Fault, fault_id) for fault_id in ids) if fault]
    unique = list({fault.id: fault for fault in candidates}.values())
    # The executive gets counts only (headline figures), never the individual records.
    visible = [fault for fault in unique if _may_see(user, fault)] if sees_records else []
    counted = visible if sees_records else unique
    found["counts"] = {"note": "Faults that matched the words of the question, NOT the number of faults in the system.",
                       "faults_found": len(counted),
                       "last_year": sum(1 for fault in counted if utc_datetime(fault.created_at) >= utcnow() - timedelta(days=365))}
    if visible:
        found["faults"] = [_case(db, fault) for fault in visible[:8]]
        causes: Counter = Counter()
        for diagnosis in db.scalars(select(Diagnosis).where(Diagnosis.fault_id.in_([fault.id for fault in visible]))):
            causes[CAUSE_CATEGORIES.get(diagnosis.cause_category) or diagnosis.possible_cause] += 1
        found["causes"] = [{"cause": cause, "times": times} for cause, times in causes.most_common(5) if cause]

    # Approved procedures and expert know-how (shared across sections and regions).
    if sees_records and content:
        hits = text_search.search(db, content, ("procedure", "expert"), limit=10)
        if not hits:
            words = content.split()
            hits = [hit for word in words[:4] for hit in text_search.search(db, word, ("procedure", "expert"), limit=4)]
        types = {type_of(item.tag) for item in equipment}
        for hit in hits:
            if hit.kind == "procedure":
                update = db.get(ProcedureUpdate, hit.id)
                if update and update.status == "APPROVED" and update.reference not in {p["reference"] for p in found["procedures"]}:
                    found["procedures"].append({
                        "reference": update.reference, "version": update.version, "title": update.title,
                        "when": update.observed_symptom, "cause": update.confirmed_cause, "checks": update.diagnostic_procedure,
                        "fix": update.corrective_action, "safety": update.safety, "tools": update.tools_materials,
                        "link": f"/procedures/{update.id}/versions",
                    })
            elif hit.kind == "expert":
                session = db.get(ExpertSession, hit.id)
                if session and session.status == "APPROVED" and session.id not in {e["id"] for e in found["experts"]}:
                    expert = db.get(User, session.expert_id)
                    found["experts"].append({"id": session.id, "title": session.title, "by": expert.display_name if expert else "",
                                             "first_checks": session.first_checks, "what_fools_people": session.what_fools_people,
                                             "type": session.equipment_type, "relevant": session.equipment_type in types})
        found["procedures"] = found["procedures"][:4]
        found["experts"] = found["experts"][:2]
    return found


def sources(found: dict) -> list[dict]:
    """The records behind the answer, each with where to open it."""
    rows = [{"kind": "equipment", "label": f"{item['tag']} · {item['name']}", "link": f"/equipment/{item['id']}"} for item in found["equipment"]]
    if found["system"]:
        rows.append({"kind": "system", "label": found["system"]["name"], "link": f"/library/systems/{found['system']['id']}"})
    rows += [{"kind": "fault", "label": f"{item['reference']} · {item['equipment']}: {item['symptom']}",
              "link": f"/faults?mode=history&fault={item['id']}"} for item in found["faults"]]
    rows += [{"kind": "procedure", "label": f"{item['reference']} v{item['version']}: {item['title']}", "link": item["link"]}
             for item in found["procedures"]]
    rows += [{"kind": "expert", "label": f"Expert know-how: {item['title']}", "link": f"/library/{item['type']}"} for item in found["experts"]]
    shown = {item["id"] for item in found["faults"]}
    rows += [{"kind": "fault", "label": f"{item['reference']} · {item['equipment']}: {item['symptom']}",
              "link": f"/faults?mode=history&fault={item['id']}"} for item in found.get("recent", []) if item["id"] not in shown]
    if found.get("overview"):
        rows.append({"kind": "analytics", "label": f"Fault totals by section ({plural(found['overview']['all_faults'], 'fault')})",
                     "link": "/analytics"})
    return rows


def records_answer(found: dict, user: User) -> str:
    """The answer from the records alone, in short sections (always available, no AI)."""
    if role_key(user) == "hr_officer":
        return "The assistant answers maintenance questions from fault records, which your role does not see."
    lines: list[str] = []
    summary = found.get("overview")
    if summary:
        lines.append(f"### Faults by section ({plural(summary['all_faults'], 'fault')}, {summary['open_now']} not yet working again)")
        for row in summary["by_section"]:
            line = (f"- **{row['section']}**: {plural(row['all_faults'], 'fault')}, {row['open_now']} not yet working again, "
                    f"{row['last_12_months']} in the last 12 months")
            if "median_hours_to_restore" in row:
                line += (f"; usually working again in {row['median_hours_to_restore']} h "
                         f"(median of {row['restored_faults_behind_that_median']})")
            lines.append(line + ".")
        if summary["equipment_with_repeat_faults_last_12_months"]:
            lines.append("**Repeat faults (last 12 months):** " + "; ".join(
                f"{item['equipment']}: {plural(item['faults'], 'fault')}" for item in summary["equipment_with_repeat_faults_last_12_months"]))
        lines.append("Time saved is not measured yet: restore times are recorded, but there is no before-and-after comparison. "
                     "Analytics has the trends.")
    if role_key(user) == "managing_director":
        if summary:
            return "\n".join(lines)
        counts = found["counts"]
        if not counts.get("faults_found"):
            return "Nothing in our records matches that yet."
        return (f"Our records have {plural(counts['faults_found'], 'matching fault')}, {counts['last_year']} of them in the last year. "
                "Analytics has the trends; the detail of each fault is for maintenance staff.")
    if found.get("recent"):
        lines.append("### Most recent faults")
        for item in found["recent"]:
            who = []
            if item["taken_by"]:
                who.append("taken by " + ", ".join(item["taken_by"]))
            if item["helpers"]:
                who.append("helped by " + ", ".join(item["helpers"]))
            others = [name for name in item["wrote_up"] if name not in item["taken_by"] + item["helpers"]]
            if others:
                who.append("written up by " + ", ".join(others))
            attended = "; ".join(who)
            line = (f"- **{item['reference']}** ({item['reported_at']}, {item['equipment']}): {item['symptom']}. "
                    f"{attended[:1].upper() + attended[1:] if who else 'Nobody has taken it yet'}. Now {item['status']}"
                    f"{' (working again ' + item['working_again_at'] + ')' if item['working_again_at'] else ''}.")
            lines.append(line)
    for item in found["equipment"][:1]:
        lines.append(f"### {item['tag']} · {item['name']}")
        lines.append(f"{item['section']} section · {item['station']} · {item['location']} · criticality {item['criticality']}")
    system = found["system"]
    if system:
        lines.append(f"### Part of: {system['name']}{' (legacy system)' if system['legacy'] else ''}")
        for label, value in (("What it is", system["description"]), ("How the parts work together", system["how_it_connects"]),
                             ("Known limitations", system["limitations"])):
            if value:
                lines.append(f"**{label}:** {value}")
        if system["parts"]:
            lines.append("**Its parts:**")
            lines += [f"- {part['tag']} · {part['name']} ({part['type']}, {part['section']})" for part in system["parts"]]
        if system["changes"]:
            lines.append("**Changes over the years:** " + " ".join(system["changes"]))
    if found["causes"]:
        lines.append("### Usual causes in our records")
        lines += [f"- {item['cause']}: {times(item['times'])}" for item in found["causes"]]
    if found["faults"]:
        lines.append("### What happened before")
        for case in found["faults"][:5]:
            line = f"- **{case['reference']}** ({case['date']}, {case['equipment']}): {case['symptom']}."
            if case["cause"]:
                line += f" Found: {case['cause']}."
            if case["did_not_work"]:
                line += f" Didn't work: {'; '.join(case['did_not_work'])}."
            if case["worked"]:
                line += f" Worked: {'; '.join(case['worked'])}."
            lines.append(line)
    if found["procedures"]:
        lines.append("### Procedures")
        for item in found["procedures"]:
            lines.append(f"- **{item['reference']} v{item['version']}: {item['title']}**. Check first: {item['checks'][:300]}"
                         f"{' Safety: ' + item['safety'] if item['safety'] else ''}")
    for item in found["experts"]:
        lines.append(f"### From {item['by']}: {item['title']}")
        lines.append(f"First checks: {item['first_checks']}" + (f" What fools people: {item['what_fools_people']}" if item["what_fools_people"] else ""))
    if not lines:
        return ("I could not find anything in our records about that. Try the equipment tag (for example 21B-P-401A), "
                "its usual name (\"line 4 pump A\"), or the problem in a few words (\"valve won't close\").")
    return "\n".join(lines)


SYSTEM_PROMPT = """You are the KPC Maintenance assistant. You answer questions using ONLY the records given to you
from KPC's maintenance system (equipment, systems, past faults, causes, what worked and what did not, approved
procedures, expert know-how). This is illustrative demonstration data.

Rules:
- Use only the records. If they do not answer the question, say so plainly and suggest what to search for instead.
  Never invent equipment, causes, readings, part numbers, procedures or people.
- The equipment, faults, procedures and "counts" are SEARCH RESULTS for the words of the question, not the whole system.
  If none match, say "I found no records matching that", never that the system has no faults or no data.
- "overview", when given, holds totals over ALL faults the reader may see: use it for questions about how many, which
  section or station has most, comparisons and restore times, and give the numbers exactly as written. Hours or time
  saved are not measured: say so and do not estimate. For trends, point to the Analytics page.
- "recent", when given, lists the latest faults newest first (the first one is the last breakdown), with who took
  each job, who helped and who wrote it up. Use it for questions about the latest work and who attended; name the
  people exactly as written, with the fault reference and the time.
- Cite the fault and procedure references you rely on in square brackets, exactly as given and one per bracket,
  e.g. [KPC-DMO-00012] [PU-LIB-0001]. Refer to systems and equipment by their name or tag (e.g. "Line 4 pump A unit",
  "21B-VMS-401A"), never with made-up codes.
- Say how often a cause occurred when the records show it. Mention what did NOT work, so it is not repeated.
- Safety first: before any hands-on step, remind the reader to follow the permit, isolation and site safety procedures.
- Plain English, short sentences, no jargon a technician would not use. Use short headings or numbered steps where helpful.
- Keep it under 250 words.
"""


def _call(model: str, messages: list[dict]) -> tuple[str, str]:
    """One model on OpenRouter. Thinking models are asked to keep their reasoning short, so the answer fits."""
    response = httpx.post(OPENROUTER_URL, timeout=TIMEOUT_SECONDS, headers={
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "HTTP-Referer": settings.app_url, "X-Title": "KPC Maintenance demo",
    }, json={
        "model": model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 1800,
        "reasoning": {"effort": "low", "exclude": True},
        # OpenRouter: only providers that do not keep or train on the data.
        "provider": {"data_collection": "deny"},
    })
    response.raise_for_status()
    data = response.json()
    choice = (data.get("choices") or [{}])[0]
    text = ((choice.get("message") or {}).get("content") or "").strip()
    if not text:
        raise ValueError(f"{model} returned no answer (finish: {choice.get('finish_reason') or 'unknown'})")
    return text, str(data.get("model") or model)


def _model_answer(question: str, found: dict, user: User) -> tuple[str, str]:
    """The first model writes the answer from the records; if it fails or returns nothing, the fallback model does."""
    models = [name for name in (settings.assistant_model.strip(), settings.assistant_fallback_model.strip()) if name]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\n" + STYLE[level(user)]},
        {"role": "user", "content": f"Question from {user.display_name} ({role_key(user)}):\n{question}\n\n"
                                    f"Records (JSON):\n{json.dumps(found, ensure_ascii=False, default=str)[:24000]}"},
    ]
    problems = []
    for model in models:
        try:
            return _call(model, messages)
        except Exception as exc:  # try the next model
            problems.append(f"{model}: {type(exc).__name__}: {str(exc)[:120]}")
    raise RuntimeError(" | ".join(problems) or "No model set")


def ai_ready() -> bool:
    return bool(settings.assistant_enabled and settings.openrouter_api_key.strip() and settings.assistant_model.strip())


def ask(db: Session, user: User, question: str) -> dict:
    from app.services.system_settings import apply_saved

    apply_saved(db)
    question = " ".join(question.split())
    if not settings.assistant_enabled:
        raise HTTPException(status_code=403, detail="The assistant is switched off.")
    if not 3 <= len(question) <= 500:
        raise HTTPException(status_code=422, detail="Ask a question of up to 500 characters.")
    asked = db.scalar(select(func.count()).select_from(AssistantQuestion).where(
        AssistantQuestion.user_id == user.id, AssistantQuestion.created_at >= utcnow() - timedelta(hours=1))) or 0
    if asked >= settings.assistant_questions_per_hour:
        raise HTTPException(status_code=429, detail="That is the most questions for this hour. Try again later.")

    found = gather(db, user, question)
    answer, model, error, used_ai = records_answer(found, user), "", "", False
    has_records = any(found[key] for key in ("equipment", "system", "faults", "procedures", "experts", "overview", "recent"))
    if ai_ready() and has_records and role_key(user) != "hr_officer":
        try:
            answer, model = _model_answer(question, found, user)
            used_ai = True
            status.update(last_ok_at=utcnow().isoformat(), last_error="", last_model=model)
        except Exception as exc:  # the records answer stands in; the reason is kept for the health page
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
            status.update(last_error=error)
            logger.warning("Assistant model unavailable: %s", error)
    row = AssistantQuestion(id=str(uuid.uuid4()), user_id=user.id, question=question, answer=answer,
                            sources=json.dumps(sources(found)), used_ai=int(used_ai), model=model, error=error, created_at=utcnow())
    db.add(row)
    db.commit()
    return {
        "id": row.id, "answer": answer, "sources": sources(found), "used_ai": used_ai, "model": model,
        "note": "" if used_ai else ("Answered from our records only." if not error else "The writing model did not answer; this is from our records only."),
    }
