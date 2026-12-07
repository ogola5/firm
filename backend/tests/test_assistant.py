"""The assistant: answers from our records within the asker's permissions; the model only writes them up."""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import assistant

client = TestClient(app)


def headers(username: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": f"demo.{username}@kpc.co.ke", "password": "demo123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def ask(username: str, question: str):
    return client.post("/api/v1/assistant/ask", headers=headers(username), json={"question": question})


def test_a_technician_gets_the_system_its_parts_past_faults_and_the_procedure_from_our_records():
    answer = ask("st-mechanical", "How does line 4 pump A work, what are its components, and why won't it start?")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["used_ai"] is False and "records only" in body["note"]  # no key in tests: from the records alone
    kinds = {source["kind"] for source in body["sources"]}
    assert {"equipment", "system", "fault"} <= kinds
    assert any(source["label"] == "Line 4 pump A unit" for source in body["sources"])
    assert "21B-VMS-401A" in body["answer"]  # a part of the system
    assert "vibration monitor" in body["answer"].lower()  # how the parts work together, and what was found before


def test_a_symptom_question_finds_causes_and_what_worked():
    body = ask("ct-electrical", "valve won't open from SCADA but works locally, what could be the cause?").json()
    assert any(source["kind"] == "fault" for source in body["sources"])
    assert "Usual causes" in body["answer"] or "What happened before" in body["answer"]


def test_the_model_writes_the_answer_from_the_records_only(monkeypatch):
    seen = {}

    def fake_model(question, found, user):
        seen.update(question=question, found=found, level=assistant.level(user))
        return "Check the vibration monitor first [KPC-LIB-0001].", "test/model"

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(settings, "assistant_model", "test/model")
    monkeypatch.setattr(assistant, "_model_answer", fake_model)
    monkeypatch.setattr("app.services.system_settings.DEFAULTS", {**__import__("app.services.system_settings", fromlist=["DEFAULTS"]).DEFAULTS,
                                                                    "assistant_model": "test/model"})
    body = ask("pt-mechanical", "line 4 pump A won't start").json()
    assert body["used_ai"] is True and body["model"] == "test/model"
    assert body["answer"].startswith("Check the vibration monitor first")
    assert seen["level"] == "technician" and seen["found"]["faults"]  # only the records were passed on


def test_when_the_model_fails_the_records_answer_stands_in(monkeypatch):
    def broken(question, found, user):
        raise TimeoutError("no answer in time")

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(assistant, "_model_answer", broken)
    monkeypatch.setattr("app.services.system_settings.DEFAULTS", {**__import__("app.services.system_settings", fromlist=["DEFAULTS"]).DEFAULTS,
                                                                    "assistant_model": "test/model"})
    body = ask("pt-mechanical", "line 4 pump A won't start").json()
    assert body["used_ai"] is False and "did not answer" in body["note"]
    assert "What happened before" in body["answer"]
    assert "TimeoutError" in client.get("/api/v1/admin/health", headers=headers("admin")).json()["assistant"]["last_error"]


def test_an_empty_answer_from_the_first_model_goes_to_the_fallback(monkeypatch):
    calls = []

    def call(model, messages):
        calls.append(model)
        if model == "first/model":
            raise ValueError("first/model returned no answer (finish: length)")
        return "From the fallback [KPC-LIB-0001].", model

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(assistant, "_call", call)
    monkeypatch.setattr("app.services.system_settings.DEFAULTS", {
        **__import__("app.services.system_settings", fromlist=["DEFAULTS"]).DEFAULTS,
        "assistant_model": "first/model", "assistant_fallback_model": "second/model"})
    body = ask("pt-mechanical", "line 4 pump A won't start").json()
    assert calls == ["first/model", "second/model"]
    assert body["used_ai"] is True and body["model"] == "second/model"


def test_answers_stay_within_each_persons_permissions():
    # Another region's technician does not get Nairobi's Line 4 records.
    coast = ask("st-mechanical-coast", "line 4 pump A won't start").json()
    assert not any(source["kind"] == "fault" and "21B-P-401A" in source["label"] for source in coast["sources"])
    # HR sees no fault records; the CEO gets counts only.
    hr = ask("hr", "why does line 4 pump A not start?").json()
    assert hr["sources"] == [] and "does not see" in hr["answer"]
    ceo = ask("ceo", "line 4 pump A won't start").json()
    assert not any(source["kind"] == "fault" for source in ceo["sources"])
    assert "Our records have" in ceo["answer"]


def test_totals_and_comparisons_get_the_totals_by_section_not_an_empty_search():
    body = ask("maintenance-manager", "which section has more faults currently").json()
    assert any(source["kind"] == "analytics" for source in body["sources"])
    assert "Faults by section" in body["answer"]
    for section in ("Mechanical", "Electrical", "Systems Automation"):
        assert f"**{section}**" in body["answer"]
    saved = ask("maintenance-manager", "based on time saved on repeated faults how much operation hours have we saved?").json()
    assert "Time saved is not measured" in saved["answer"]
    # The totals stay within each person's permissions: a Coast technician sees fewer faults than the manager.
    coast = ask("st-mechanical-coast", "how many faults per section").json()
    manager_total = int(next(s["label"] for s in body["sources"] if s["kind"] == "analytics").split("(")[1].split(" ")[0])
    coast_total = int(next(s["label"] for s in coast["sources"] if s["kind"] == "analytics").split("(")[1].split(" ")[0])
    assert coast_total < manager_total
    # A question about one problem does not get the totals.
    assert not any(source["kind"] == "analytics" for source in ask("pt-mechanical", "line 4 pump A won't start").json()["sources"])


def test_who_attended_the_last_breakdown_gets_the_latest_faults_and_who_took_them():
    body = ask("maintenance-manager", "who attended the last breakdown?").json()
    assert "could not find anything" not in body["answer"]
    assert "### Most recent faults" in body["answer"]
    latest = [line for line in body["answer"].split("### Most recent faults")[1].split("###")[0].splitlines() if line.startswith("- ")]
    assert latest and all(("Taken by" in line) or ("Nobody has taken it yet" in line) for line in latest)
    assert any(source["kind"] == "fault" for source in body["sources"])
    # Naming the equipment narrows it to that equipment's latest faults.
    pump = ask("maintenance-manager", "who attended the last breakdown on 21B-P-401A?").json()
    recent_lines = [line for line in pump["answer"].split("### Most recent faults")[1].split("###")[0].splitlines() if line.startswith("- ")]
    assert recent_lines and all("21B-P-401A" in line for line in recent_lines)
    # Another region's technician does not see Nairobi's latest jobs.
    coast = ask("st-mechanical-coast", "who attended the last breakdown?").json()
    assert "21B-P-401A" not in coast["answer"]


def _latest_fault_on(tag: str):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Equipment, Fault
    with SessionLocal() as db:
        return db.scalar(select(Fault).join(Equipment, Fault.equipment_id == Equipment.id)
                         .where(Equipment.tag == tag, Fault.equipment_confirmed == 1).order_by(Fault.created_at.desc()))


def test_who_is_attending_breakdowns_now_lists_open_jobs_and_who_is_on_them():
    body = ask("ct-mechanical", "who is attending breakdowns now?").json()
    assert "### Not yet working again" in body["answer"]
    jobs = [line for line in body["answer"].split("### Not yet working again")[1].split("###")[0].splitlines() if line.startswith("- ")]
    assert jobs and all(("Taken by" in line) or ("Nobody has taken it yet" in line) for line in jobs)
    assert not any("working again and confirmed" in line for line in jobs)


def test_asking_on_a_fault_page_means_that_fault_and_shows_who_did_it_before():
    fault = _latest_fault_on("21B-P-401A")
    page = f"/faults?mode=history&fault={fault.id}"
    response = client.post("/api/v1/assistant/ask", headers=headers("ct-mechanical"), json={"question": "who did this before?", "page": page})
    body = response.json()
    assert body["about"].startswith(fault.reference) and "21B-P-401A" in body["about"]
    assert f"### On your screen: {fault.reference}" in body["answer"]
    assert "### Who has done this before" in body["answer"]
    # "Before" means other faults: the one on screen is not listed as its own history.
    before = body["answer"].split("### What happened before")[1] if "### What happened before" in body["answer"] else ""
    assert f"**{fault.reference}**" not in before
    # Someone outside the fault's region gets nothing from the page.
    coast = client.post("/api/v1/assistant/ask", headers=headers("st-mechanical-coast"), json={"question": "who did this before?", "page": page}).json()
    assert coast["about"] == "" and fault.reference not in coast["answer"]


def test_describing_a_problem_finds_who_fixed_it_before_without_a_tag():
    body = ask("pt-mechanical", "pump tripped and won't start, who fixed this before?").json()
    assert "### Who has done this before" in body["answer"]
    assert any(source["kind"] == "fault" for source in body["sources"])


def test_asking_on_an_equipment_page_means_that_equipment():
    fault = _latest_fault_on("21B-P-401A")
    response = client.post("/api/v1/assistant/ask", headers=headers("pt-mechanical"),
                           json={"question": "what usually goes wrong here?", "page": f"/equipment/{fault.equipment_id}"})
    body = response.json()
    assert "21B-P-401A" in body["about"]
    assert any(source["kind"] == "fault" for source in body["sources"])


def test_the_model_is_told_search_results_are_not_the_whole_system(monkeypatch):
    seen = {}

    def fake_model(question, found, user):
        seen.update(found=found)
        return "Mechanical has the most faults not yet working again.", "test/model"

    monkeypatch.setattr(settings, "openrouter_api_key", "test-key")
    monkeypatch.setattr(assistant, "_model_answer", fake_model)
    monkeypatch.setattr("app.services.system_settings.DEFAULTS", {**__import__("app.services.system_settings", fromlist=["DEFAULTS"]).DEFAULTS,
                                                                    "assistant_model": "test/model"})
    body = ask("maintenance-manager", "which section has more faults currently").json()
    assert body["used_ai"] is True
    assert seen["found"]["overview"]["all_faults"] > 0 and seen["found"]["overview"]["by_section"]
    assert "NOT the number of faults in the system" in seen["found"]["counts"]["note"]
    assert "SEARCH RESULTS" in assistant.SYSTEM_PROMPT and "never that the system has no faults" in assistant.SYSTEM_PROMPT


def test_nothing_found_says_so_and_feedback_and_review_work():
    body = ask("st-electrical", "zebra crossing paint colour").json()
    assert "could not find anything" in body["answer"]
    assert client.post(f"/api/v1/assistant/{body['id']}/feedback", headers=headers("st-electrical"), json={"helpful": False}).status_code == 200
    assert client.post(f"/api/v1/assistant/{body['id']}/feedback", headers=headers("pt-electrical"), json={"helpful": True}).status_code == 404
    review = client.get("/api/v1/admin/assistant", headers=headers("admin")).json()
    row = next(item for item in review if item["id"] == body["id"])
    assert row["helpful"] is False and row["question"] == "zebra crossing paint colour"
    assert client.get("/api/v1/admin/assistant", headers=headers("st-electrical")).status_code == 403


def test_questions_per_hour_and_the_switch():
    developer = headers("developer")
    assert client.patch("/api/v1/admin/settings/assistant_questions_per_hour", headers=developer, json={"value": 1}).status_code == 200
    try:
        ask("pt-systems-automation", "rtu off scada")
        assert ask("pt-systems-automation", "rtu off scada again").status_code == 429
    finally:
        client.patch("/api/v1/admin/settings/assistant_questions_per_hour", headers=developer, json={"reset": True})
    assert client.patch("/api/v1/admin/settings/assistant_enabled", headers=developer, json={"value": False}).status_code == 200
    try:
        assert ask("st-mechanical", "pump won't start").status_code == 403
    finally:
        client.patch("/api/v1/admin/settings/assistant_enabled", headers=developer, json={"reset": True})
    health = client.get("/api/v1/admin/health", headers=headers("admin")).json()["assistant"]
    assert isinstance(health["key_set"], bool) and "openrouter_api_key" not in health  # whether it is set, never the key
    if settings.openrouter_api_key:
        assert settings.openrouter_api_key not in str(health)
