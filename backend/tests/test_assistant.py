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
