"""Illustrative systems: equipment that works together, and what people know about each whole.

Safe to run on every start: creates missing systems and links equipment that has no system yet.
Synthetic demonstration content, not real KPC records.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core.config import settings
from app.models import Equipment, System, SystemChange, User, utcnow

SYSTEMS: list[dict] = [
    {
        "id": "SYS-L4-PUMP-A", "name": "Line 4 pump A unit", "station": "PS21B", "legacy": True,
        "tags": ["21B-P-401A", "21B-VFD-401A", "21B-LOP-401A", "21B-VMS-401A", "21B-RTU-401"],
        "description": "Main pump 401 with its variable speed drive, lube-oil pumps panel, vibration monitor and the station RTU "
                       "with its local workstation. The vibration monitor and local workstation predate the SCADA upgrade.",
        "connects": "The vibration monitor's trip relays hold the drive's run-permit: a latched channel blocks the start even when "
                    "SCADA shows no alarm. The lube-oil panel must report pressure before the drive accepts a start. "
                    "SCADA commands go through the station RTU; local start is at the workstation in the control room.",
        "limitations": "A SCADA reset does not clear a latched vibration channel; it must be reset at the monitor. "
                       "The local workstation hides some commands until alarms are cleared there.",
        "changes": [(900, "Vibration monitor trip relays re-wired from the old protection panel to drive panel 4 (not yet on the drawing).", "senior-engineer-electrical"),
                    (420, "Lube-oil pumps panel reset button replaced; it must now be held until it clicks.", "pt-electrical")],
    },
    {
        "id": "SYS-PS10-RECEPTION", "name": "Line 1 reception and metering", "station": "PS10", "legacy": False,
        "tags": ["10-PIG-101", "10-PT-101", "10-PSV-101", "10-MOV-101", "10-STR-101A", "10-STR-101B", "10-PCV-101",
                 "10-FT-201", "10-FT-202", "10-PT-201", "10-TT-201", "10-DT-201", "10-PLC-101", "10-FC-101"],
        "description": "Where Line 1 from Mombasa arrives at Nairobi Terminal: the pig receiver, arrival pressure, surge relief, "
                       "inlet valve, duty and standby filters, back-pressure control and two metering streams with their "
                       "pressure, temperature and density, read by the flow computer and the reception PLC.",
        "connects": "The back-pressure control valve holds the line pressure up so product does not flash in the meters; if the "
                    "arrival pressure transmitter fails, the valve goes to its safe position and flow drops. A blocked duty filter "
                    "shows first as a rising pressure difference, then low flow on both meters. The flow computer needs pressure, "
                    "temperature and density from stream 1 to correct the volume: a bad reading there corrupts the custody figure "
                    "without any alarm on the meter itself.",
        "limitations": "The surge relief valve is tested only at shutdowns; its last test date is on paper at the reception office.",
        "changes": [(700, "Metering stream 2 added beside stream 1; it shares stream 1's density meter.", "senior-engineer-systems-automation")],
    },
    {
        "id": "SYS-PS1-BOOSTER-A", "name": "Booster pump A", "station": "PS1", "legacy": False,
        "tags": ["1-P-101A", "1-VFD-101A", "1-PT-101A"],
        "description": "Booster pump A with its drive and discharge pressure transmitter.",
        "connects": "The discharge pressure transmitter feeds the drive's speed control; a wrong pressure reading changes pump speed.",
        "limitations": "", "changes": [],
    },
    {
        "id": "SYS-PS1-BOOSTER-B", "name": "Booster pump B", "station": "PS1", "legacy": False,
        "tags": ["1-P-101B", "1-VFD-101B"],
        "description": "Booster pump B and its drive, the standby for pump A.", "connects": "", "limitations": "", "changes": [],
    },
    {
        "id": "SYS-PS11A-T601", "name": "Tank 601 transfer system", "station": "PS11A", "legacy": False,
        "tags": ["11A-P-601", "11A-MOV-601", "11A-MOV-602", "11A-LT-601", "11A-STR-601", "11A-PT-601", "11A-TT-601"],
        "description": "Transfer pump, inlet and outlet valves, inlet strainer and the tank's level, pressure and temperature transmitters.",
        "connects": "The pump will not start unless the outlet valve reports open. A blocked strainer shows first as low flow and "
                    "high pump current, not as a strainer alarm.",
        "limitations": "", "changes": [],
    },
    {
        "id": "SYS-PS11-T501", "name": "Tank 501 transfer system", "station": "PS11", "legacy": False,
        "tags": ["11-P-501", "11-MOV-501", "11-LT-501", "11-STR-501"],
        "description": "Transfer pump, inlet valve, inlet strainer and level transmitter for tank 501.",
        "connects": "Same arrangement as tank 601: the pump start depends on the valve position feedback.", "limitations": "", "changes": [],
    },
    {
        "id": "SYS-NRB-CONTROL", "name": "Nairobi Terminal control and telemetry", "station": "PS10", "legacy": True,
        "tags": ["21A-PLC-201", "10A-RTU-501", "10A-RAD-501", "10-HMI-01", "11A-PLC-501"],
        "description": "The Line 2 pump station PLC, the Line 5 tank farm PLC, the Line 5 reception RTU and telemetry radio, "
                       "and the terminal control room SCADA workstation. The radio link is older than the rest.",
        "connects": "The tank farm PLC talks to the station PLC over a serial link; the RTU collects both and sends them by radio. "
                    "If the radio drops, the station keeps running locally on the PLCs.",
        "limitations": "The serial link between the PLCs has no diagnostics on SCADA: if tank farm values freeze, check the link LEDs. "
                       "The radio loses signal in heavy rain if the antenna connector is not sealed.",
        "changes": [(1500, "Tank farm PLC added beside the station PLC, linked by serial cable (original drawings show one PLC).", "senior-engineer-systems-automation"),
                    (600, "Radio antenna moved to the new mast; connector weather-proofing added.", "pt-systems-automation")],
    },
    {
        "id": "SYS-NRB-UTILITIES", "name": "Nairobi Terminal power and instrument air", "station": "PS10", "legacy": False,
        "tags": ["21A-TX-201", "10-AC-01"],
        "description": "The Line 2 pump station transformer and the terminal's instrument air compressor.",
        "connects": "Valve actuators that use air stop moving if the compressor trips.", "limitations": "", "changes": [],
    },
    {
        "id": "SYS-DEPOT-LOADING", "name": "Depot loading and telemetry", "station": "PS27", "legacy": True,
        "tags": ["27-PLC-101", "27-RTU-301", "27-LT-301"],
        "description": "Loading gantry PLC, depot RTU and the tank 301 level transmitter.",
        "connects": "The gantry PLC stops loading if the tank level signal is lost.",
        "limitations": "The gantry PLC is an older model; spare cards are scarce.",
        "changes": [(1100, "Loading gantry PLC firmware updated by the contractor; settings sheet kept at the depot office.", "ct-systems-automation")],
    },
]


def _user(db, username: str) -> str:
    return db.scalar(select(User.id).where(User.username == username)) or "USER-automation"


def seed_systems(db) -> None:
    now = utcnow()
    # The small sample keeps the Line 4 pump A unit (the guided demo's legacy system) and PS10's Line 1 reception
    # (the terminal the demo centres on); the full set has all of them.
    # Also the Tank 601 transfer system: the repeat-fault story (seed_repeat_story.py) shows its "same system" layer.
    specs = [spec for spec in SYSTEMS if spec["id"] in ("SYS-L4-PUMP-A", "SYS-PS10-RECEPTION", "SYS-PS11A-T601")] if settings.sample_seed else SYSTEMS
    for spec in specs:
        system = db.get(System, spec["id"])
        if not system and db.scalar(select(System.id).where(System.name == spec["name"])):
            continue  # kept under an older id (e.g. before the stations were renumbered); a demo reset replaces it
        if not system:
            system = System(id=spec["id"], name=spec["name"], station=spec["station"], legacy=int(spec["legacy"]),
                            description=spec["description"], how_it_connects=spec["connects"],
                            known_limitations=spec["limitations"], updated_at=now - timedelta(days=30))
            db.add(system)
            db.flush()
            for days, text, who in spec["changes"]:
                db.add(SystemChange(id=str(uuid.uuid4()), system_id=system.id, changed_on=(now - timedelta(days=days)).date(),
                                    what_changed=text, recorded_by_id=_user(db, who), created_at=now - timedelta(days=days)))
        for equipment in db.scalars(select(Equipment).where(Equipment.tag.in_(spec["tags"]), Equipment.system_id.is_(None))):
            equipment.system_id = system.id
    db.commit()
