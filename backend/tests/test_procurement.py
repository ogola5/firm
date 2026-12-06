"""Procurement: a replacement from request to fitting, who may do each step, and honest scorecards."""
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.services.procurement import MAKER_CAUSES

client = TestClient(app)


def headers(username: str) -> dict:
    response = client.post("/api/v1/auth/login", json={"email": f"demo.{username}@kpc.co.ke", "password": "demo123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_procurement_officer_has_a_home_and_the_right_abilities():
    me = client.get("/api/v1/auth/me", headers=headers("procurement")).json()
    assert me["access"]["home"] == "supplies"
    assert me["access"]["level"] == "PROC"
    assert {"supplies.view", "supplies.order", "supplies.register", "supplies.warranty"} <= set(me["access"]["can"])
    assert "supplies.approve" not in me["access"]["can"]
    tech = client.get("/api/v1/auth/me", headers=headers("st-electrical")).json()
    assert {"supplies.view", "supplies.request", "supplies.fit"} <= set(tech["access"]["can"])
    assert "supplies.order" not in tech["access"]["can"]
    assert any(item["key"] == "supplies" for item in tech["access"]["menu"])
    # HR and the CEO see nothing of it.
    assert client.get("/api/v1/procurement/overview", headers=headers("hr")).status_code == 403
    assert client.get("/api/v1/procurement/overview", headers=headers("ceo")).status_code == 403


def test_a_replacement_from_request_to_fitting_keeps_every_step_and_updates_the_equipment():
    tech = headers("st-electrical")
    equipment_id = "EQ-023"  # 21A-TX-201: Electrical, Line 2 pump station, Nairobi Terminal, like this technician
    asked = client.post("/api/v1/procurement/replacements", headers=tech, json={
        "equipment_id": equipment_id, "item": "Drive (complete unit)", "whole_unit": True, "reason": "Power stage failed"})
    assert asked.status_code == 200, asked.text
    item = asked.json()
    assert item["status"] == "REQUESTED" and item["stage"] == "approve"

    # A technician cannot approve or order; procurement cannot approve.
    assert client.post(f"/api/v1/procurement/replacements/{item['id']}/approve", headers=tech, json={}).status_code == 403
    assert client.post(f"/api/v1/procurement/replacements/{item['id']}/approve", headers=headers("procurement"), json={}).status_code == 403
    # Another section's Chief Technician cannot approve this section's part.
    assert client.post(f"/api/v1/procurement/replacements/{item['id']}/approve", headers=headers("ct-mechanical"), json={}).status_code in (403, 404)
    approved = client.post(f"/api/v1/procurement/replacements/{item['id']}/approve", headers=headers("ct-electrical"), json={})
    assert approved.status_code == 200, approved.text

    proc = headers("procurement")
    assert client.post(f"/api/v1/procurement/replacements/{item['id']}/order", headers=proc,
                       json={"vendor_id": "CO-GAMMA"}).status_code == 422  # a maker, not a supplier
    ordered = client.post(f"/api/v1/procurement/replacements/{item['id']}/order", headers=proc, json={
        "vendor_id": "CO-COAST", "manufacturer_id": "CO-DELTA", "order_reference": "PO-TEST-1",
        "promised_on": (date.today() + timedelta(days=7)).isoformat(), "warranty_months": 24})
    assert ordered.status_code == 200, ordered.text

    # Arrived damaged and sent back: still waiting for delivery, and the return is counted.
    back = client.post(f"/api/v1/procurement/replacements/{item['id']}/deliver", headers=proc,
                       json={"condition": "DAMAGED", "send_back": True}).json()
    assert back["status"] == "ORDERED" and back["returns"] == 1
    delivered = client.post(f"/api/v1/procurement/replacements/{item['id']}/deliver", headers=proc, json={"condition": "GOOD"}).json()
    assert delivered["status"] == "DELIVERED"

    fitted = client.post(f"/api/v1/procurement/replacements/{item['id']}/fit", headers=tech, json={"contractor_id": "CO-EPSILON"})
    assert fitted.status_code == 200, fitted.text
    body = fitted.json()
    assert body["status"] == "INSTALLED" and body["contractor"].startswith("Epsilon")
    assert [step["what"].split(" ")[0] for step in body["history"]][:3] == ["Asked", "Approved", "Ordered"]
    assert all(value is not None for key, value in body["stage_days"].items() if key != "diagnose")

    # A whole unit: the equipment now has the new maker, supplier, fitter and warranty.
    origin = client.get(f"/api/v1/procurement/equipment/{equipment_id}", headers=tech).json()
    assert origin["manufacturer"].startswith("Delta") and origin["supplier"].startswith("Coastline")
    assert origin["installer"].startswith("Epsilon") and origin["installed_on"] == date.today().isoformat()
    assert origin["in_warranty"] is True


def test_a_chief_technician_asking_approves_at_once_and_a_fault_page_lists_its_parts():
    ct = headers("ct-mechanical")
    faults = client.get("/api/v1/faults?mode=history&search=21B-P-401A", headers=ct)
    equipment_id = "EQ-21B-P-401A"
    item = client.post("/api/v1/procurement/replacements", headers=ct, json={
        "equipment_id": equipment_id, "item": "Mechanical seal kit", "quantity": 2}).json()
    assert item["status"] == "APPROVED"
    listed = client.get(f"/api/v1/procurement/replacements?equipment_id={equipment_id}", headers=ct).json()
    assert any(row["id"] == item["id"] for row in listed["replacements"])
    cancelled = client.post(f"/api/v1/procurement/replacements/{item['id']}/cancel", headers=ct, json={"reason": "Found a spare in stores"})
    assert cancelled.json()["status"] == "CANCELLED"
    assert faults.status_code == 200


def test_overview_splits_the_wait_and_flags_late_deliveries():
    data = client.get("/api/v1/procurement/overview", headers=headers("maintenance-manager")).json()
    assert {stage["key"] for stage in data["timeline"]["stages"]} == {"diagnose", "approve", "order", "deliver", "install"}
    assert data["timeline"]["count"] >= 1 and data["timeline"]["slowest"]
    late = [row for row in data["open"] if row["overdue_promise"]]
    assert late and all(row["slow"] for row in late)
    # The Procurement Officer sees what they can act on first.
    officer = client.get("/api/v1/procurement/overview", headers=headers("procurement")).json()
    if officer["open"]:
        yours = [row["yours"] for row in officer["open"]]
        assert yours == sorted(yours, reverse=True)


def test_scorecards_compare_like_with_like_and_say_when_there_is_too_little():
    data = client.get("/api/v1/procurement/scorecards", headers=headers("maintenance-manager")).json()
    rows = data["makers"]["rows"]
    assert rows
    for row in rows:
        assert row["verdict"] in ("WORSE", "BETTER", "SIMILAR", "ONLY", "TOO_FEW")
        if row["verdict"] in ("WORSE", "BETTER"):
            assert row["unit_years"] >= 3
        if row["verdict"] == "WORSE":
            assert row["failures"] >= 3
        # Only makers of the same type are compared.
        same_type = [other for other in rows if other["type_code"] == row["type_code"]]
        if row["verdict"] == "ONLY":
            assert len(same_type) == 1
    assert "illustrative" in data["note"].lower()
    assert len(MAKER_CAUSES) == 4
    for vendor in data["vendors"]:
        assert vendor["enough"] == (vendor["delivered"] >= 3)
        if not vendor["enough"]:
            assert "too few" in vendor["note"]


def test_register_is_kept_by_procurement_and_the_administrator_only():
    body = {"name": "Test Valves (illustrative)", "kinds": ["MANUFACTURER", "VENDOR"]}
    assert client.post("/api/v1/procurement/companies", headers=headers("st-mechanical"), json=body).status_code == 403
    made = client.post("/api/v1/procurement/companies", headers=headers("procurement"), json=body)
    assert made.status_code == 200, made.text
    assert made.json()["kind_labels"] == ["Maker", "Supplier"]
    assert client.post("/api/v1/procurement/companies", headers=headers("admin"), json=body).status_code == 409
