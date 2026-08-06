"""Material Intelligence & Upgrade Engine (Estimate Studio) backend tests.

All tests kept in ONE class so pytest-xdist loadscope pins them to a single worker
and can share the saved_estimate_id state.

Covers:
- GET /api/estimate/confidence/{project_id}   -> score/band + has_* flags
- POST /api/estimate/save                     -> ties estimate to project
- GET  /api/estimate/list?project_id=         -> lists user's estimates
- POST /api/estimate/recommendation           -> Claude JSON {why, alternatives, verdict}
- POST /api/estimate/boq/generate             -> 402 until boq_paid=True; then real BOQ
- POST /api/estimate/boq/checkout             -> creates Stripe session
- GET  /api/estimate/{id}/download            -> PDF+Excel for estimate & BOQ (with gating)
"""
import os
import uuid
from datetime import datetime, timezone

import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get('REACT_APP_BACKEND_URL',
    'https://buildguard-preview.preview.emergentagent.com').rstrip('/')
MONGO_URL = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
DB_NAME = os.environ.get('DB_NAME', 'test_database')

SESSION_TOKEN = "test_sess_es"
USER_ID = "user_test_es"
PROJECT_ID = "proj_test_es"


@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(MONGO_URL)
    yield c[DB_NAME]
    c.close()


@pytest.fixture(scope="module")
def client():
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {SESSION_TOKEN}"})
    return s


def _selections():
    return [
        {"package": "Foundation & Excavation", "brand": "Standard PCC + Ambuja", "base": 800000, "current": 800000},
        {"package": "Flooring", "brand": "Kajaria Premium Vitrified", "base": 400000, "current": 640000},
        {"package": "Kitchen", "brand": "Hettich Modular", "base": 250000, "current": 375000},
    ]


def _totals():
    return {"baseTotal": 3390000, "upgradeTotal": 365000, "foundationAdj": 0,
            "plinthAdj": 0, "basementCost": 0, "total": 3755000}


def _inputs():
    return {"city": "Noida", "bua": 3600, "floors": 2, "plot_area": 1800,
            "plot_unit": "sqft", "base_rate_id": "standard"}


def _options():
    return {"smart": 3390000, "recommended": 3755000, "premium": 4400000}


class TestEstimateStudio:
    """End-to-end estimate studio tests (ordered by name to keep loadscope happy)."""

    saved_estimate_id: str = None  # set in test_02

    # ---------- confidence ----------
    def test_01_confidence_arch_plus_soil(self, client):
        r = client.get(f"{BASE_URL}/api/estimate/confidence/{PROJECT_ID}", timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d == {**d, "score": 88, "band": "Good",
                     "has_architectural": True, "has_soil": True, "has_structural": False}
        assert "Structural Drawing" in d["missing"]

    def test_01b_confidence_requires_auth(self):
        r = requests.get(f"{BASE_URL}/api/estimate/confidence/{PROJECT_ID}", timeout=15)
        assert r.status_code == 401

    def test_01c_confidence_project_not_found(self, client):
        r = client.get(f"{BASE_URL}/api/estimate/confidence/does-not-exist", timeout=15)
        assert r.status_code == 404

    def test_01d_confidence_assumed_when_no_docs(self, client, mongo):
        pid = f"TEST_proj_{uuid.uuid4().hex[:8]}"
        mongo.projects.insert_one({
            "id": pid, "user_id": USER_ID, "name": "TEST Bare", "city": "Delhi",
            "plot_area": 1000, "plot_unit": "sqft", "floors": 1, "budget": 2000000,
            "construction_type": "villa",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        try:
            r = client.get(f"{BASE_URL}/api/estimate/confidence/{pid}", timeout=15)
            assert r.status_code == 200
            d = r.json()
            assert d["score"] == 68 and d["band"] == "Assumed"
            assert d["has_architectural"] is False
            assert set(d["missing"]) == {"Architectural / Floor Plan", "Structural Drawing", "Soil Report"}
        finally:
            mongo.projects.delete_one({"id": pid})

    # ---------- save / list ----------
    def test_02_save_estimate(self, client, mongo):
        payload = {"project_id": PROJECT_ID, "inputs": _inputs(), "selections": _selections(),
                   "totals": _totals(), "options": _options()}
        r = client.post(f"{BASE_URL}/api/estimate/save", json=payload, timeout=30)
        assert r.status_code == 200, r.text
        est = r.json()
        assert est["project_id"] == PROJECT_ID
        assert est["user_id"] == USER_ID
        assert est["project_name"] == "Test Villa"
        assert est["boq_paid"] is False and est["boq"] is None
        assert est["confidence"]["score"] == 88
        assert est["totals"]["total"] == 3755000
        assert isinstance(est["id"], str) and len(est["id"]) > 8
        # persisted
        assert mongo.estimates.find_one({"id": est["id"]}) is not None
        TestEstimateStudio.saved_estimate_id = est["id"]

    def test_03_list_estimates_by_project(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        assert eid, "save first"
        r = client.get(f"{BASE_URL}/api/estimate/list?project_id={PROJECT_ID}", timeout=15)
        assert r.status_code == 200
        items = r.json()
        assert isinstance(items, list) and any(i["id"] == eid for i in items)
        # boq excluded from list projection
        for i in items:
            assert "boq" not in i

    def test_03b_save_rejects_foreign_project(self, client):
        r = client.post(f"{BASE_URL}/api/estimate/save",
                        json={"project_id": "not-my-project", "inputs": {}, "selections": [],
                              "totals": {}, "options": {}}, timeout=15)
        assert r.status_code == 404

    def test_03c_save_requires_auth(self):
        r = requests.post(f"{BASE_URL}/api/estimate/save",
                          json={"project_id": PROJECT_ID, "inputs": {}, "selections": [],
                                "totals": {}, "options": {}}, timeout=15)
        assert r.status_code == 401

    # ---------- AI recommendation (real Claude) ----------
    def test_04_recommendation_json_and_persist(self, client, mongo):
        eid = TestEstimateStudio.saved_estimate_id
        assert eid
        payload = {"selections": _selections(), "total": 3755000,
                   "base_total": 3390000, "estimate_id": eid}
        r = client.post(f"{BASE_URL}/api/estimate/recommendation", json=payload, timeout=120)
        assert r.status_code == 200, r.text
        d = r.json()
        assert isinstance(d.get("why"), str) and len(d["why"]) > 20
        assert isinstance(d.get("alternatives"), list)
        assert isinstance(d.get("verdict"), str) and len(d["verdict"]) > 5
        # Content check: reply must reference cost concept, not be an obvious echo
        low = d["why"].lower()
        assert any(t in low for t in ["cost", "brand", "premium", "budget", "material", "rate", "finish"])
        # persisted
        doc = mongo.estimates.find_one({"id": eid}, {"_id": 0, "recommendation": 1})
        assert doc["recommendation"]["verdict"] == d["verdict"]
        print(f"REC WHY: {d['why'][:180]!r} | alts={len(d['alternatives'])} | verdict={d['verdict']!r}")

    # ---------- BOQ gating ----------
    def test_05_boq_generate_402_when_unpaid(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.post(f"{BASE_URL}/api/estimate/boq/generate",
                        json={"estimate_id": eid}, timeout=30)
        assert r.status_code == 402, r.text

    def test_05b_boq_download_402_when_unpaid(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.get(f"{BASE_URL}/api/estimate/{eid}/download?kind=boq&fmt=pdf", timeout=30)
        assert r.status_code == 402

    def test_06_boq_checkout_creates_stripe_session(self, client, mongo):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.post(f"{BASE_URL}/api/estimate/boq/checkout",
                        json={"estimate_id": eid, "origin_url": BASE_URL}, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d.get("checkout_url", "").startswith("http")
        assert d.get("session_id", "").startswith("cs_")
        txn = mongo.payment_transactions.find_one({"session_id": d["session_id"]})
        assert txn is not None
        assert txn["purpose"] == "boq" and txn["estimate_id"] == eid
        assert txn["amount"] == 199.0 and txn["currency"] == "inr"
        # cleanup
        mongo.payment_transactions.delete_one({"session_id": d["session_id"]})

    def test_07_boq_generate_after_paid_flag(self, client, mongo):
        eid = TestEstimateStudio.saved_estimate_id
        mongo.estimates.update_one({"id": eid},
            {"$set": {"boq_paid": True,
                      "boq_paid_at": datetime.now(timezone.utc).isoformat(),
                      "boq": None}})  # clear cached boq in case
        # Preview ingress (Cloudflare) intermittently returns 502 on ~50-70s Claude calls.
        # Per ai-testing-core: retry via localhost inside the pod.
        r = client.post(f"{BASE_URL}/api/estimate/boq/generate",
                        json={"estimate_id": eid}, timeout=180)
        if r.status_code == 502:
            print(f"BOQ generate 502 via public URL, retrying via localhost")
            r = requests.post("http://localhost:8001/api/estimate/boq/generate",
                              json={"estimate_id": eid},
                              headers={"Authorization": f"Bearer {SESSION_TOKEN}"},
                              timeout=180)
        assert r.status_code == 200, r.text[:400]
        boq = r.json()
        assert isinstance(boq.get("sections"), list) and len(boq["sections"]) >= 6
        assert isinstance(boq.get("grand_total"), (int, float)) and boq["grand_total"] > 0
        assert isinstance(boq.get("assumptions"), list) and boq["assumptions"]
        total_items = 0
        for sec in boq["sections"]:
            assert sec.get("title")
            assert isinstance(sec.get("items"), list) and sec["items"]
            for it in sec["items"]:
                assert it.get("description") and "amount" in it
                total_items += 1
        assert total_items >= 12
        assert mongo.estimates.find_one({"id": eid})["boq"]["grand_total"] == boq["grand_total"]
        print(f"BOQ SECTIONS={len(boq['sections'])} ITEMS={total_items} GRAND={boq['grand_total']}")

    # ---------- downloads ----------
    def test_08_estimate_pdf_download(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.get(f"{BASE_URL}/api/estimate/{eid}/download?kind=estimate&fmt=pdf",
                       timeout=60)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        assert r.content[:4] == b"%PDF"
        assert len(r.content) > 1500
        print(f"EST PDF bytes={len(r.content)}")

    def test_08b_estimate_excel_download(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.get(f"{BASE_URL}/api/estimate/{eid}/download?kind=estimate&fmt=excel",
                       timeout=60)
        assert r.status_code == 200
        assert r.content[:2] == b"PK"
        assert len(r.content) > 3000
        print(f"EST XLSX bytes={len(r.content)}")

    def test_09_boq_pdf_download_after_paid(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.get(f"{BASE_URL}/api/estimate/{eid}/download?kind=boq&fmt=pdf", timeout=60)
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"
        assert len(r.content) > 3000
        print(f"BOQ PDF bytes={len(r.content)}")

    def test_09b_boq_excel_download_after_paid(self, client):
        eid = TestEstimateStudio.saved_estimate_id
        r = client.get(f"{BASE_URL}/api/estimate/{eid}/download?kind=boq&fmt=excel", timeout=60)
        assert r.status_code == 200
        assert r.content[:2] == b"PK"
        assert len(r.content) > 3000
        print(f"BOQ XLSX bytes={len(r.content)}")

    def test_09c_download_estimate_not_found(self, client):
        r = client.get(f"{BASE_URL}/api/estimate/nonexistent-eid/download?kind=estimate&fmt=pdf",
                       timeout=15)
        assert r.status_code == 404

    # ---------- cleanup ----------
    def test_zz_cleanup(self, mongo):
        eid = TestEstimateStudio.saved_estimate_id
        if eid:
            mongo.estimates.delete_one({"id": eid})
