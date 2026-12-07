"""Repeat detection: "last time" at the top of the job, and "is it the same as ...?" when reporting.

Pins the shared contract: GET /faults/{id}/repeat, GET /intelligence/possible-repeats,
POST /faults/{id}/same-as, and the report fields same_as_fault_id / typed_equipment_text.
Every test creates its own faults; nothing depends on the order the tests run in.
"""
import json
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

LAYER_ORDER = ["same_fault", "same_equipment", "same_system", "linked"]
EARLIER_FAULT_KEYS = {"id", "reference", "equipment_tag", "equipment_name", "symptom", "reported_at", "days_ago", "status", "why"}
LAST_TIME_KEYS = EARLIER_FAULT_KEYS | {"fixed_by", "fixed_by_ids", "helpers", "cause", "worked", "did_not_work",
                                       "hours_to_restore", "procedure"}

_tokens: dict[str, dict] = {}


def headers(username: str) -> dict:
    if username not in _tokens:
        response = client.post("/api/v1/auth/login", json={"email": f"demo.{username}@kpc.co.ke", "password": "demo123"})
        assert response.status_code == 200, response.text
        _tokens[username] = {"Authorization": f"Bearer {response.json()['access_token']}"}
    return _tokens[username]


def me(username: str) -> dict:
    return client.get("/api/v1/auth/me", headers=headers(username)).json()


def equipment(tag: str, username: str = "maintenance-manager") -> dict:
    found = client.get("/api/v1/equipment", params={"search": tag}, headers=headers(username)).json()
    return next(item for item in found if item["tag"] == tag)


def report(tag: str | None, symptom: str, username: str = "operations", **extra) -> dict:
    body = {"symptom": symptom, "operational_impact": "Transfer delayed", **extra}
    if tag:
        body["equipment_id"] = equipment(tag)["id"]
    response = client.post("/api/v1/faults", headers=headers(username), json=body)
    assert response.status_code == 200, response.text
    return response.json()


def fix(fault_id: str, technician: str, cause: str, failed: str, worked: str) -> None:
    """Take the job, record the cause, a fix that did not work and one that did, then say it works again."""
    tech = headers(technician)
    assert client.post(f"/api/v1/faults/{fault_id}/action?action=acknowledge", headers=tech).status_code == 200
    diagnosis = client.post(f"/api/v1/faults/{fault_id}/diagnoses", headers=tech, json={
        "possible_cause": cause, "diagnostic_method": "Checked at the panel and the monitor",
    })
    assert diagnosis.status_code == 200, diagnosis.text
    for action, outcome in ((failed, "FAILED"), (worked, "SUCCESS")):
        attempt = client.post(f"/api/v1/faults/{fault_id}/interventions", headers=tech, json={
            "diagnosis_id": diagnosis.json()["id"], "corrective_action": action, "outcome": outcome,
        })
        assert attempt.status_code == 200, attempt.text
    restored = client.post(f"/api/v1/faults/{fault_id}/action?action=restore", headers=tech)
    assert restored.status_code == 200, restored.text


def repeat(fault_id: str, username: str = "maintenance-manager"):
    return client.get(f"/api/v1/faults/{fault_id}/repeat", headers=headers(username))


def possible(q: str, username: str = "operations", equipment_id: str | None = None):
    params = {"q": q}
    if equipment_id:
        params["equipment_id"] = equipment_id
    return client.get("/api/v1/intelligence/possible-repeats", params=params, headers=headers(username))


def layer(payload: dict, kind: str) -> dict | None:
    return next((item for item in payload["layers"] if item["kind"] == kind), None)


def layer_ids(payload: dict, kind: str) -> list[str]:
    found = layer(payload, kind)
    return [item["id"] for item in found["faults"]] if found else []


def events(fault_id: str, event_type: str) -> list[dict]:
    rows = client.get(f"/api/v1/faults/{fault_id}/timeline", headers=headers("maintenance-manager")).json()
    out = []
    for row in rows:
        if row["event_type"] == event_type:
            payload = row["payload"]
            out.append(json.loads(payload) if isinstance(payload, str) else payload)
    return out


def check_shape(payload: dict) -> None:
    assert set(payload) >= {"is_repeat", "headline", "came_back_after_fix", "layers", "last_time"}
    assert isinstance(payload["is_repeat"], bool) and isinstance(payload["headline"], str)
    kinds = [item["kind"] for item in payload["layers"]]
    assert kinds == [kind for kind in LAYER_ORDER if kind in kinds], "layers come in the fixed order"
    for item in payload["layers"]:
        assert item["faults"], "only non-empty layers are listed"
        assert isinstance(item["label"], str) and item["label"]
        for earlier in item["faults"]:
            assert set(earlier) >= EARLIER_FAULT_KEYS
            assert isinstance(earlier["days_ago"], int)
            datetime.fromisoformat(earlier["reported_at"].replace("Z", "+00:00"))
    assert payload["is_repeat"] == bool(payload["layers"])
    if payload["last_time"] is not None:
        assert set(payload["last_time"]) >= LAST_TIME_KEYS


# ---------------------------------------------------------------- GET /repeat


def test_the_demo_story_tank_601_inlet_valve_came_back_6_days_after_the_fix():
    """Seeded KPC-DMO-H0006: the valve was fixed ~6 days ago; a new report of the same fault shows last time."""
    fixer = me("pt-electrical")
    later = report("11A-MOV-601", "Won't open / close", description="Tank 601 inlet valve stopped half-way again.")
    response = repeat(later["id"], "pt-electrical")
    assert response.status_code == 200, response.text
    body = response.json()
    check_shape(body)
    assert body["is_repeat"] is True
    assert "FAULT-HIST-06" in layer_ids(body, "same_fault")

    came_back = body["came_back_after_fix"]
    assert came_back is not None
    assert body["headline"].startswith("Came back")
    if came_back["reference"] != "KPC-DMO-H0006":
        # In the full suite other test files fix faults on this valve today: the latest fix is the one that counts.
        assert came_back["days"] <= 6
        return
    assert came_back["fixed_by"] == fixer["display_name"]
    assert came_back["days"] == 6  # restored 5 d 23 h 20 min before the new report: rounded, not floored
    assert body["headline"].startswith("Came back 6 days after") and body["headline"].endswith("fixed it")

    last = body["last_time"]
    assert last["reference"] == "KPC-DMO-H0006" and last["id"] == "FAULT-HIST-06"
    assert fixer["display_name"] in last["fixed_by"] and fixer["id"] in last["fixed_by_ids"]
    assert "Torque switch tripped" in last["cause"]
    assert "Raised the torque switch setting one step" in last["did_not_work"]
    assert any(item.startswith("Set the torque switch back, cleaned and greased the stem") for item in last["worked"])
    assert last["status"] == "working again and confirmed"
    assert last["hours_to_restore"] is not None and abs(last["hours_to_restore"] - 3.67) < 0.1
    # The seeded strainer fault on the same Tank 601 transfer system is listed too, if recent.
    seeded_strainer = client.get("/api/v1/faults", headers=headers("maintenance-manager")).json()
    recent_strainer = [f for f in seeded_strainer if f.get("reference") == "KPC-DMO-00006"]
    if recent_strainer and recent_strainer[0].get("equipment_tag") == "11A-STR-601":
        assert recent_strainer[0]["id"] in layer_ids(body, "same_system")


def test_same_fault_again_shows_last_time_who_fixed_it_and_what_worked():
    fixer = me("pt-mechanical")
    earlier = report("21B-P-401A", "Won't start", description="Line 4 pump A refused to start after a trip.")
    fix(earlier["id"], "pt-mechanical",
        cause="Latched trip in the vibration monitor",
        failed="Reset from SCADA at the local workstation",
        worked="Reset the latched channel on the vibration monitor and started locally")

    later = report("21B-P-401A", "Won't start", description="Pump 401A will not start again.")
    response = repeat(later["id"], "pt-mechanical")
    assert response.status_code == 200, response.text
    body = response.json()
    check_shape(body)

    assert body["is_repeat"] is True
    assert body["headline"]
    assert earlier["id"] in layer_ids(body, "same_fault")
    assert earlier["id"] not in layer_ids(body, "same_equipment")  # same symptom is same_fault, not same_equipment
    assert later["id"] not in [f["id"] for item in body["layers"] for f in item["faults"]]  # never itself

    last = body["last_time"]
    assert last["id"] == earlier["id"]  # the latest same fault is the most useful one
    assert last["reference"] == earlier["reference"]
    assert last["equipment_tag"] == "21B-P-401A"
    assert last["symptom"] == "Won't start"
    assert fixer["display_name"] in last["fixed_by"]
    assert last["fixed_by_ids"][last["fixed_by"].index(fixer["display_name"])] == fixer["id"]
    assert "Latched trip in the vibration monitor" in last["cause"]
    assert "Reset the latched channel on the vibration monitor and started locally" in last["worked"]
    assert "Reset from SCADA at the local workstation" in last["did_not_work"]
    assert "Reset from SCADA at the local workstation" not in last["worked"]
    assert isinstance(last["hours_to_restore"], float) and last["hours_to_restore"] >= 0
    assert isinstance(last["helpers"], list)
    assert last["status"] == "working again, waiting for Operations to confirm"


def test_came_back_soon_after_a_fix_leads_the_headline():
    fixer = me("pt-mechanical")
    earlier = report("21B-P-401A", "Noise, vibration or heat", description="Drive-end bearing noisy.")
    fix(earlier["id"], "pt-mechanical",
        cause="Coupling misalignment after a seal change",
        failed="Greased the bearings",
        worked="Re-aligned the coupling with the laser kit")

    later = report("21B-P-401A", "Noise, vibration or heat")
    body = repeat(later["id"]).json()
    check_shape(body)
    came_back = body["came_back_after_fix"]
    assert came_back is not None
    assert came_back["days"] == 0  # fixed today, back today
    assert came_back["fixed_by"] == fixer["display_name"]
    assert came_back["reference"] == earlier["reference"]
    assert body["headline"].lower().startswith("came back")  # most important first
    assert fixer["display_name"] in body["headline"]


def test_a_different_symptom_on_the_same_equipment_is_same_equipment_not_same_fault():
    earlier = report("21B-P-401A", "Leaking oil at the seal")
    later = report("21B-P-401A", "Pressure too low on discharge")
    body = repeat(later["id"]).json()
    check_shape(body)
    assert earlier["id"] in layer_ids(body, "same_equipment")
    assert earlier["id"] not in layer_ids(body, "same_fault")
    # Only earlier faults count: the first report does not list the later one.
    first = repeat(earlier["id"]).json()
    assert later["id"] not in [f["id"] for item in first["layers"] for f in item["faults"]]


def test_same_system_lists_the_earlier_fault_on_other_equipment_in_the_tank_601_system():
    strainer = equipment("11A-STR-601")
    pump = equipment("11A-P-601")
    assert strainer["system_id"] == pump["system_id"] == "SYS-PS11A-T601"

    blocked = report("11A-STR-601", "Blocked or low flow", description="Low flow into tank 601; strainer DP high.")
    pump_fault = report("11A-P-601", "Pressure too low on discharge", description="Transfer pump 601 low discharge pressure.")

    body = repeat(pump_fault["id"]).json()
    check_shape(body)
    assert body["is_repeat"] is True
    same_system = layer(body, "same_system")
    assert same_system is not None
    row = next(item for item in same_system["faults"] if item["id"] == blocked["id"])
    assert row["equipment_tag"] == "11A-STR-601"
    assert row["equipment_name"] == "Tank 601 inlet strainer"
    assert row["days_ago"] == 0
    # The other equipment is never in the same-equipment layers.
    assert blocked["id"] not in layer_ids(body, "same_fault") + layer_ids(body, "same_equipment")
    # The earlier strainer fault does not see the later pump fault.
    assert pump_fault["id"] not in layer_ids(repeat(blocked["id"]).json(), "same_system")


def test_unconfirmed_equipment_has_no_equipment_layers():
    fault = report(None, "Won't open / close", reported_equipment_text="the valve by the new tanks",
                   reported_location="Line 5 tank farm")
    body = repeat(fault["id"]).json()
    check_shape(body)
    assert [item["kind"] for item in body["layers"]] == []
    assert body["is_repeat"] is False
    assert body["came_back_after_fix"] is None
    assert body["headline"] == ""


# ---------------------------------------------------- GET possible-repeats


def test_possible_repeats_for_tank_601_inlet_valve_puts_the_valve_first():
    valve = equipment("11A-MOV-601")
    recent = report("11A-MOV-601", "Opens slowly", description="Inlet valve will not open from SCADA.")

    response = possible("tank 601 inlet valve")
    assert response.status_code == 200, response.text
    rows = response.json()
    assert 1 <= len(rows) <= 3
    assert rows[0]["equipment_tag"] == "11A-MOV-601"
    assert rows[0]["equipment_id"] == valve["id"]
    # The new report shows unless fixed faults on the same valve fill the cards (they carry the lesson).
    assert recent["id"] in [row["id"] for row in rows] or all(
        row["equipment_tag"] == "11A-MOV-601" and row["fixed_by"] for row in rows
    )
    for row in rows:
        assert set(row) >= EARLIER_FAULT_KEYS | {"equipment_id"}
        assert row["days_ago"] <= 90
        assert isinstance(row["why"], str) and row["why"]

    # Worded differently (the alias "t601 inlet mov"): still the valve first.
    reworded = possible("T601 inlet MOV not opening").json()
    assert reworded and reworded[0]["equipment_tag"] == "11A-MOV-601"
    assert len(reworded) <= 3

    # The equipment picked in the form comes first, with "same equipment" as the reason.
    picked = possible("not opening", equipment_id=valve["id"]).json()
    assert picked and picked[0]["equipment_id"] == valve["id"]
    assert picked[0]["why"] == "same equipment"


def test_a_fixed_earlier_fault_stays_in_the_cards_after_several_new_reports():
    """Rehearsals or a busy week: new open reports on the valve never push last week's fix out of the three cards."""
    for _ in range(3):
        report("11A-MOV-601", "Won't open / close", description="Valve feeding 601 will not open (rehearsal).")
    cards = possible("valve feeding 601").json()
    assert "KPC-DMO-H0006" in [card["reference"] for card in cards]
    assert cards[0]["fixed_by"]  # the first card is one somebody fixed


def test_possible_repeats_needs_three_characters():
    assert possible("ta").json() == []
    assert possible("").json() == []


def test_possible_repeats_matches_words_in_the_description():
    fault = report(None, "Won't open / close", reported_equipment_text="kinglet manifold sluice",
                   description="The kinglet manifold sluice is jammed shut.", reported_location="Line 5 tank farm")
    rows = possible("kinglet sluice jammed").json()
    row = next(item for item in rows if item["id"] == fault["id"])
    assert row["why"].startswith("matches your words")
    assert "kinglet" in row["why"] and "sluice" in row["why"]


# ---------------------------------------------------------------- POST same-as


def test_same_as_links_once_and_both_faults_show_the_link():
    earlier = report("11A-MOV-601", "Stuck part-way", description="Valve stuck at 40%, torque trip.")
    later = report(None, "Valve won't open", reported_equipment_text="the big valve feeding the new tank",
                   reported_location="Line 5 tank farm")
    linker = me("pt-mechanical")

    linked = client.post(f"/api/v1/faults/{later['id']}/same-as", headers=headers("pt-mechanical"),
                         json={"earlier_fault_id": earlier["id"], "note": "Same valve, same torque trip"})
    assert linked.status_code == 200, linked.text
    body = linked.json()
    check_shape(body)  # returns the new GET /repeat payload
    assert body["is_repeat"] is True
    assert earlier["id"] in layer_ids(body, "linked")
    # Unconfirmed later fault: only the link, and its equipment is not changed by linking.
    assert [item["kind"] for item in body["layers"]] == ["linked"]
    detail = client.get(f"/api/v1/faults/{later['id']}", headers=headers("maintenance-manager")).json()
    assert detail["equipment_confirmed"] is False

    recorded = events(later["id"], "LINKED_AS_REPEAT")
    assert len(recorded) == 1
    assert recorded[0]["earlier_fault_id"] == earlier["id"]
    assert recorded[0]["linked_by"] == linker["display_name"]
    assert recorded[0]["note"] == "Same valve, same torque trip"

    shown = repeat(later["id"]).json()
    assert earlier["id"] in layer_ids(shown, "linked")
    # last_time prefers an earlier fault someone fixed; the linked one here is still open, so it is not asserted.
    # Either direction: the earlier fault shows the later one as linked too.
    assert later["id"] in layer_ids(repeat(earlier["id"]).json(), "linked")

    # A Chief Technician may link too, but not the same pair twice.
    again = client.post(f"/api/v1/faults/{later['id']}/same-as", headers=headers("ct-mechanical"),
                        json={"earlier_fault_id": earlier["id"]})
    assert again.status_code == 409, again.text


def test_same_as_rejects_the_same_fault_and_a_fault_that_is_not_earlier():
    first = report("21B-VFD-401A", "Tripped on overcurrent")
    second = report("21B-VFD-401A", "Drive fault on the display")
    tech = headers("pt-mechanical")
    same = client.post(f"/api/v1/faults/{first['id']}/same-as", headers=tech, json={"earlier_fault_id": first["id"]})
    assert same.status_code == 422, same.text
    not_earlier = client.post(f"/api/v1/faults/{first['id']}/same-as", headers=tech, json={"earlier_fault_id": second["id"]})
    assert not_earlier.status_code == 422, not_earlier.text
    assert events(first["id"], "LINKED_AS_REPEAT") == []


def test_operations_and_other_regions_cannot_link():
    earlier = report("11A-LT-601", "Wrong or no reading")
    later = report("11A-LT-601", "Reading frozen")
    operations = client.post(f"/api/v1/faults/{later['id']}/same-as", headers=headers("operations"),
                             json={"earlier_fault_id": earlier["id"]})
    assert operations.status_code == 403
    coast = client.post(f"/api/v1/faults/{later['id']}/same-as", headers=headers("st-mechanical-coast"),
                        json={"earlier_fault_id": earlier["id"]})
    assert coast.status_code in (403, 404)
    assert events(later["id"], "LINKED_AS_REPEAT") == []


# ------------------------------------------------- report: same_as + typed words


def test_report_same_as_earlier_links_returns_repeat_and_learns_the_typed_words():
    valve = equipment("11A-MOV-601")
    assert "blue wheel" not in (valve["aliases"] or "")
    earlier = report("11A-MOV-601", "Leaking at the gland", description="Inlet valve gland weeping product.")

    created = report("11A-MOV-601", "Leaking at the gland", same_as_fault_id=earlier["id"],
                     typed_equipment_text="Blue wheel by the bund gate")
    assert "repeat" in created
    check_shape(created["repeat"])
    assert created["repeat"]["is_repeat"] is True
    assert earlier["id"] in layer_ids(created["repeat"], "linked")
    assert earlier["id"] in layer_ids(created["repeat"], "same_fault")

    linked = events(created["id"], "LINKED_AS_REPEAT")
    assert len(linked) == 1
    assert linked[0]["earlier_fault_id"] == earlier["id"]
    assert linked[0]["linked_by"] == me("operations")["display_name"]
    assert linked[0]["note"] == f"Reporter said it is the same as {earlier['reference']}"

    # The words the reporter typed are now a name for the valve.
    aliases = equipment("11A-MOV-601")["aliases"]
    assert "blue wheel by the bund gate" in aliases
    assert len(aliases) <= 300
    found = client.get("/api/v1/equipment", params={"search": "blue wheel bund gate"}, headers=headers("operations")).json()
    assert found and found[0]["tag"] == "11A-MOV-601"
    rows = possible("blue wheel bund gate").json()
    assert rows and rows[0]["equipment_tag"] == "11A-MOV-601"
    assert created["id"] in [row["id"] for row in rows] or earlier["id"] in [row["id"] for row in rows]

    # Learned once only.
    report("11A-MOV-601", "Leaking at the gland", typed_equipment_text="Blue wheel by the bund gate")
    assert equipment("11A-MOV-601")["aliases"].count("blue wheel by the bund gate") == 1


def test_words_that_already_name_the_equipment_are_not_added():
    before = equipment("11A-TT-601")["aliases"]
    report("11A-TT-601", "Wrong or no reading", typed_equipment_text="Tank 601 temperature transmitter")
    report("11A-TT-601", "Wrong or no reading", typed_equipment_text="11A-TT-601")
    assert equipment("11A-TT-601")["aliases"] == before


def test_report_without_same_as_still_returns_repeat():
    created = report("11A-PT-601", "Wrong or no reading")
    assert "repeat" in created
    check_shape(created["repeat"])
    assert events(created["id"], "LINKED_AS_REPEAT") == []


# ---------------------------------------------------------------- permissions


def test_a_coast_technician_does_not_see_nairobi_faults():
    nairobi = report("11A-MOV-601", "Actuator alarm", description="Tank 601 inlet valve will not open.")
    coast_repeat = repeat(nairobi["id"], "st-mechanical-coast")
    assert coast_repeat.status_code in (403, 404)

    rows = possible("tank 601 inlet valve", "st-mechanical-coast")
    assert rows.status_code == 200
    assert nairobi["id"] not in [row["id"] for row in rows.json()]
    assert not any(row["equipment_tag"].startswith(("11A-", "21B-", "10-", "10A-", "11-", "21A-")) for row in rows.json())

    by_id = possible("not opening", "st-mechanical-coast", equipment_id=equipment("11A-MOV-601")["id"])
    if by_id.status_code == 200:
        assert nairobi["id"] not in [row["id"] for row in by_id.json()]
    else:
        assert by_id.status_code in (403, 404)

    # The same fault is visible to Nairobi's own people.
    assert repeat(nairobi["id"], "pt-electrical").status_code == 200


def test_layers_never_show_another_regions_faults_to_a_coast_technician():
    # A Coast fault the Coast technician may see; its repeat check is allowed and has only visible faults.
    booster = equipment("1-P-101A")
    assert booster["region"] != "Nairobi"
    first = client.post("/api/v1/faults", headers=headers("st-mechanical-coast"), json={
        "equipment_id": booster["id"], "symptom": "Won't start", "operational_impact": "Booster out",
    })
    assert first.status_code == 200, first.text
    second = client.post("/api/v1/faults", headers=headers("st-mechanical-coast"), json={
        "equipment_id": booster["id"], "symptom": "Won't start", "operational_impact": "Booster out again",
    })
    body = repeat(second.json()["id"], "st-mechanical-coast")
    assert body.status_code == 200, body.text
    assert first.json()["id"] in layer_ids(body.json(), "same_fault")
