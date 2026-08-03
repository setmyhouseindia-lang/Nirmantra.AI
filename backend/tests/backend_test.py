"""BuildGuard backend API tests.

Covers: auth guard, projects CRUD, document upload/list/delete, consultation booking,
AI Construction Health Report (Claude), AI chat SSE streaming.

Each test class creates its own project because pytest-xdist loadscope splits
classes across workers.
"""
import json
import os
import uuid
from datetime import datetime, timezone, timedelta

import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', 'https://buildguard-preview.preview.emergentagent.com').rstrip('/')
MONGO_URL = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
DB_NAME = os.environ.get('DB_NAME', 'test_database')


# ------------------ Session-scoped fixtures ------------------
@pytest.fixture(scope="session")
def mongo():
    client = MongoClient(MONGO_URL)
    yield client[DB_NAME]
    client.close()


@pytest.fixture(scope="session")
def session_token(mongo):
    """Create a fresh test user + session directly in Mongo."""
    user_id = f"user_test_{uuid.uuid4().hex[:8]}"
    token = f"test_session_{uuid.uuid4().hex[:16]}"
    mongo.users.insert_one({
        "user_id": user_id, "email": f"TEST_{uuid.uuid4().hex[:6]}@example.com",
        "name": "TEST User", "picture": "https://via.placeholder.com/150",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    mongo.user_sessions.insert_one({
        "user_id": user_id, "session_token": token,
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    yield {"user_id": user_id, "token": token}
    mongo.users.delete_one({"user_id": user_id})
    mongo.user_sessions.delete_one({"session_token": token})
    mongo.projects.delete_many({"user_id": user_id})
    mongo.documents.delete_many({"user_id": user_id})
    mongo.chat_messages.delete_many({"user_id": user_id})
    mongo.consultations.delete_many({"user_id": user_id})


@pytest.fixture(scope="class")
def auth_client(session_token):
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {session_token['token']}"})
    return s


@pytest.fixture(scope="class")
def project(auth_client):
    """Create a project per test class (xdist loadscope isolates classes to workers)."""
    payload = {
        "name": f"TEST_Villa_{uuid.uuid4().hex[:6]}", "city": "Bengaluru",
        "plot_area": 1500, "plot_unit": "sqft", "floors": 2,
        "budget": 5000000, "construction_type": "villa", "notes": "TEST project"
    }
    r = auth_client.post(f"{BASE_URL}/api/projects", json=payload, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------ Auth ------------------
class TestAuth:
    def test_me_unauth_returns_401(self):
        r = requests.get(f"{BASE_URL}/api/auth/me", timeout=15)
        assert r.status_code == 401

    def test_me_with_bearer(self, auth_client, session_token):
        r = auth_client.get(f"{BASE_URL}/api/auth/me", timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert data["user_id"] == session_token["user_id"]
        assert "email" in data

    def test_projects_requires_auth(self):
        r = requests.get(f"{BASE_URL}/api/projects", timeout=15)
        assert r.status_code == 401


# ------------------ Projects CRUD ------------------
class TestProjects:
    def test_create_and_get_and_list(self, auth_client, project):
        # Create verified by fixture. Now GET it.
        pid = project["id"]
        r = auth_client.get(f"{BASE_URL}/api/projects/{pid}", timeout=15)
        assert r.status_code == 200
        d = r.json()
        assert d["id"] == pid
        assert d["name"] == project["name"]
        assert d["budget"] == 5000000

        # Appears in list
        r2 = auth_client.get(f"{BASE_URL}/api/projects", timeout=15)
        assert r2.status_code == 200
        assert pid in [p["id"] for p in r2.json()]

    def test_get_project_not_found(self, auth_client):
        r = auth_client.get(f"{BASE_URL}/api/projects/nonexistent-xyz", timeout=15)
        assert r.status_code == 404


# ------------------ Documents ------------------
class TestDocuments:
    def test_upload_list_download_delete(self, auth_client, project):
        pid = project["id"]
        csv = b"item,qty,rate\nCement,500,400\nSteel,2000,80\n"
        files = {"file": ("TEST_boq.csv", csv, "text/csv")}
        r = auth_client.post(f"{BASE_URL}/api/projects/{pid}/documents",
                             files=files, data={"category": "boq"}, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["original_filename"] == "TEST_boq.csv"
        assert d["category"] == "boq"
        doc_id = d["id"]

        # List
        r2 = auth_client.get(f"{BASE_URL}/api/projects/{pid}/documents", timeout=15)
        assert r2.status_code == 200
        assert doc_id in [x["id"] for x in r2.json()]

        # Download
        r3 = auth_client.get(f"{BASE_URL}/api/documents/{doc_id}/download", timeout=60)
        assert r3.status_code == 200
        assert b"Cement" in r3.content

        # Delete (soft)
        r4 = auth_client.delete(f"{BASE_URL}/api/documents/{doc_id}", timeout=15)
        assert r4.status_code == 200
        r5 = auth_client.get(f"{BASE_URL}/api/projects/{pid}/documents", timeout=15)
        assert doc_id not in [x["id"] for x in r5.json()]


# ------------------ AI Report (Claude) ------------------
class TestReport:
    def test_generate_report(self, auth_client, project):
        pid = project["id"]
        r = auth_client.post(f"{BASE_URL}/api/projects/{pid}/generate-report", timeout=180)
        assert r.status_code == 200, r.text
        report = r.json()
        for key in ("overall_score", "score_label", "summary", "estimated_cost",
                    "optimizations", "risks", "next_steps", "cost_breakdown"):
            assert key in report, f"missing {key}"
        assert isinstance(report["overall_score"], int)
        assert 0 <= report["overall_score"] <= 100
        assert isinstance(report["estimated_cost"]["total_inr"], int)
        assert report["estimated_cost"]["total_inr"] > 0
        assert 3 <= len(report["optimizations"]) <= 6
        assert 3 <= len(report["risks"]) <= 6
        assert 4 <= len(report["next_steps"]) <= 8
        assert 4 <= len(report["cost_breakdown"]) <= 10
        # Verify persisted
        g = auth_client.get(f"{BASE_URL}/api/projects/{pid}", timeout=15).json()
        assert g["report"] is not None
        assert g["report"]["overall_score"] == report["overall_score"]
        # Save an excerpt for report
        print(f"REPORT SCORE={report['overall_score']} COST={report['estimated_cost']['total_inr']} "
              f"OPTS={len(report['optimizations'])} RISKS={len(report['risks'])} "
              f"STEPS={len(report['next_steps'])} BREAKDOWN={len(report['cost_breakdown'])}")


# ------------------ Chat SSE ------------------
class TestChat:
    def test_chat_streams_and_persists(self, auth_client, project):
        pid = project["id"]
        r = auth_client.post(
            f"{BASE_URL}/api/chat",
            json={"project_id": pid, "message": "In one line: what is a common risk when building on black cotton soil?"},
            stream=True, timeout=120,
        )
        assert r.status_code == 200
        assembled = ""
        got_done = False
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            payload = json.loads(line[5:].strip())
            if "delta" in payload:
                assembled += payload["delta"]
            if payload.get("done"):
                got_done = True
                break
        assert got_done, "SSE done event not received"
        assert len(assembled) > 5, f"empty stream: {assembled!r}"
        assert "[error generating response]" not in assembled, f"stream errored: {assembled!r}"
        print(f"CHAT REPLY EXCERPT: {assembled[:200]!r}")
        # History persisted
        h = auth_client.get(f"{BASE_URL}/api/projects/{pid}/chat", timeout=15).json()
        assert any(m["role"] == "user" for m in h)
        assert any(m["role"] == "assistant" and m["content"] for m in h)


# ------------------ Consultations ------------------
class TestConsultations:
    def test_create_and_list_consultation(self, auth_client, project):
        pid = project["id"]
        payload = {
            "project_id": pid, "mode": "online",
            "preferred_date": "2026-02-15", "phone": "+91 9876543210",
            "message": "TEST consultation booking"
        }
        r = auth_client.post(f"{BASE_URL}/api/consultations", json=payload, timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["mode"] == "online"
        assert d["status"] == "requested"
        assert d["phone"] == payload["phone"]

        r2 = auth_client.get(f"{BASE_URL}/api/consultations", timeout=15)
        assert r2.status_code == 200
        assert any(c["mode"] == "online" and c["phone"] == payload["phone"] for c in r2.json())


# ------------------ Contact (NEW) ------------------
class TestContact:
    def test_contact_submit_no_auth(self, mongo):
        payload = {
            "name": "TEST Contact",
            "email": f"TEST_{uuid.uuid4().hex[:6]}@example.com",
            "phone": "+91 9000000000",
            "message": "TEST contact message from automated tests",
        }
        r = requests.post(f"{BASE_URL}/api/contact", json=payload, timeout=15)
        assert r.status_code == 200, r.text
        assert r.json() == {"ok": True}
        # Verify persisted
        doc = mongo.contacts.find_one({"email": payload["email"]})
        assert doc is not None
        assert doc["name"] == payload["name"]
        assert doc["message"] == payload["message"]
        mongo.contacts.delete_one({"email": payload["email"]})

    def test_contact_missing_field_422(self):
        r = requests.post(f"{BASE_URL}/api/contact", json={"name": "x"}, timeout=15)
        assert r.status_code == 422


# ------------------ Consultation Pricing / Availability / Checkout (Stripe Flow B) ------------------
class TestConsultCheckout:
    """Cover: /consultations/pricing, /consultations/availability, /consultations/checkout,
    promo rules, slot conflict, and /payments/status/{id}."""

    def test_pricing(self):
        r = requests.get(f"{BASE_URL}/api/consultations/pricing", timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert "tiers" in data and "slots" in data
        tiers = {t["id"]: t for t in data["tiers"]}
        assert set(tiers.keys()) == {"online_30", "online_60", "onsite"}
        assert tiers["online_30"]["amount"] == 199
        assert tiers["online_60"]["amount"] == 499
        assert tiers["onsite"]["amount"] == 1999
        assert tiers["onsite"]["discountable"] is False
        assert tiers["online_60"]["discountable"] is True
        slot_ids = {s["id"] for s in data["slots"]}
        assert slot_ids == {"slot_12", "slot_16"}

    def test_availability_default_both_available(self, auth_client):
        # Use a far-future date very unlikely to be already booked in test_database
        future = (datetime.now(timezone.utc) + timedelta(days=400)).date().isoformat()
        r = auth_client.get(f"{BASE_URL}/api/consultations/availability?date={future}", timeout=15)
        assert r.status_code == 200
        slots = {s["id"]: s["available"] for s in r.json()["slots"]}
        assert slots["slot_12"] is True and slots["slot_16"] is True

    def test_checkout_online_60_creates_session_and_records(self, auth_client, project, mongo, session_token):
        pid = project["id"]
        future = (datetime.now(timezone.utc) + timedelta(days=410)).date().isoformat()
        payload = {
            "project_id": pid, "tier": "online_60", "preferred_date": future,
            "slot": "slot_12", "phone": "+91 9998887771", "message": "TEST checkout",
            "promo_code": "", "origin_url": BASE_URL,
        }
        r = auth_client.post(f"{BASE_URL}/api/consultations/checkout", json=payload, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["checkout_url"].startswith("http")
        assert d["session_id"].startswith("cs_test_") or d["session_id"].startswith("cs_")
        session_id = d["session_id"]

        # payment_transactions row
        txn = mongo.payment_transactions.find_one({"session_id": session_id})
        assert txn is not None
        assert txn["payment_status"] == "pending"
        assert txn["amount"] == 499.0
        assert txn["currency"] == "inr"
        assert txn["user_id"] == session_token["user_id"]

        # consultation row
        consult = mongo.consultations.find_one({"id": txn["consultation_id"]})
        assert consult is not None
        assert consult["status"] == "pending_payment"
        assert consult["tier"] == "online_60"
        assert consult["slot"] == "slot_12"
        assert consult["preferred_date"] == future

        # payments/status endpoint should return pending initially
        rs = requests.get(f"{BASE_URL}/api/payments/status/{session_id}", timeout=15)
        assert rs.status_code == 200
        js = rs.json()
        assert js["session_id"] == session_id
        assert js["payment_status"] in ("pending", "paid")  # unpaid unless we complete the browser flow

        # Cleanup this row so subsequent slot tests aren't polluted
        mongo.payment_transactions.delete_one({"session_id": session_id})
        mongo.consultations.delete_one({"id": consult["id"]})

    def test_promo_launch99_applies_to_online_60(self, auth_client, project, mongo):
        pid = project["id"]
        future = (datetime.now(timezone.utc) + timedelta(days=411)).date().isoformat()
        payload = {
            "project_id": pid, "tier": "online_60", "preferred_date": future,
            "slot": "slot_16", "phone": "+91 9998887772",
            "promo_code": "LAUNCH99", "origin_url": BASE_URL,
        }
        r = auth_client.post(f"{BASE_URL}/api/consultations/checkout", json=payload, timeout=30)
        assert r.status_code == 200, r.text
        session_id = r.json()["session_id"]
        txn = mongo.payment_transactions.find_one({"session_id": session_id})
        assert txn["amount"] == 99.0
        consult = mongo.consultations.find_one({"id": txn["consultation_id"]})
        assert consult["promo_code"] == "LAUNCH99"
        assert consult["amount"] == 99.0
        # Cleanup
        mongo.payment_transactions.delete_one({"session_id": session_id})
        mongo.consultations.delete_one({"id": consult["id"]})

    def test_promo_rejected_on_onsite(self, auth_client, project):
        pid = project["id"]
        future = (datetime.now(timezone.utc) + timedelta(days=412)).date().isoformat()
        r = auth_client.post(f"{BASE_URL}/api/consultations/checkout", json={
            "project_id": pid, "tier": "onsite", "preferred_date": future,
            "slot": "slot_12", "phone": "+91 9998887773",
            "promo_code": "LAUNCH99", "origin_url": BASE_URL,
        }, timeout=30)
        assert r.status_code == 400
        assert "on-site" in r.json()["detail"].lower() or "onsite" in r.json()["detail"].lower()

    def test_invalid_promo_returns_400(self, auth_client, project):
        pid = project["id"]
        future = (datetime.now(timezone.utc) + timedelta(days=413)).date().isoformat()
        r = auth_client.post(f"{BASE_URL}/api/consultations/checkout", json={
            "project_id": pid, "tier": "online_30", "preferred_date": future,
            "slot": "slot_12", "phone": "+91 9998887774",
            "promo_code": "BOGUS", "origin_url": BASE_URL,
        }, timeout=30)
        assert r.status_code == 400
        assert "invalid" in r.json()["detail"].lower()

    def test_slot_conflict_returns_409(self, auth_client, project, mongo, session_token):
        """Seed a paid_confirmed consultation to occupy a slot, then verify availability and 409."""
        pid = project["id"]
        future = (datetime.now(timezone.utc) + timedelta(days=414)).date().isoformat()
        # Directly seed a paid_confirmed consultation to occupy slot_12
        seeded_id = f"TEST_seed_{uuid.uuid4().hex[:8]}"
        mongo.consultations.insert_one({
            "id": seeded_id, "user_id": session_token["user_id"], "project_id": pid,
            "tier": "online_60", "tier_label": "60m", "mode": "online", "duration": 60,
            "preferred_date": future, "slot": "slot_12", "slot_label": "12:00 PM – 1:00 PM",
            "phone": "+91 8888888888", "message": "TEST seeded", "amount": 499.0, "promo_code": None,
            "status": "paid_confirmed", "created_at": datetime.now(timezone.utc).isoformat(),
        })
        try:
            # Availability should now say slot_12 unavailable, slot_16 available
            r = auth_client.get(f"{BASE_URL}/api/consultations/availability?date={future}", timeout=15)
            assert r.status_code == 200
            slots = {s["id"]: s["available"] for s in r.json()["slots"]}
            assert slots["slot_12"] is False, slots
            assert slots["slot_16"] is True, slots

            # Second checkout on same date+slot must return 409
            r2 = auth_client.post(f"{BASE_URL}/api/consultations/checkout", json={
                "project_id": pid, "tier": "online_60", "preferred_date": future,
                "slot": "slot_12", "phone": "+91 9998887775", "origin_url": BASE_URL,
            }, timeout=30)
            assert r2.status_code == 409, r2.text
        finally:
            mongo.consultations.delete_one({"id": seeded_id})

    def test_payment_status_not_found(self):
        r = requests.get(f"{BASE_URL}/api/payments/status/cs_test_nonexistent_xyz", timeout=15)
        assert r.status_code == 404
