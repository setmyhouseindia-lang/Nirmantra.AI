"""Backend tests for Project Wizard (Phase 1 UX redesign).
Verifies POST /api/projects accepts new fields (plot_unit, ground_coverage, basement, stage, optional budget)
and returns computed est_construction_area + plot_area_sqft.
"""
import os
import time
import uuid
import pytest
import requests
from datetime import datetime, timezone, timedelta
from pymongo import MongoClient

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "test_database")


@pytest.fixture(scope="module")
def db():
    return MongoClient(MONGO_URL)[DB_NAME]


@pytest.fixture(scope="module")
def auth_headers(db):
    uid = f"user_test_{uuid.uuid4().hex[:8]}"
    token = f"test_session_{uuid.uuid4().hex}"
    db.users.insert_one({
        "user_id": uid, "email": f"{uid}@test.com", "name": "Wizard Tester",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    db.user_sessions.insert_one({
        "user_id": uid, "session_token": token,
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    yield {"Authorization": f"Bearer {token}", "user_id": uid}
    # cleanup
    db.projects.delete_many({"user_id": uid})
    db.user_sessions.delete_many({"user_id": uid})
    db.users.delete_many({"user_id": uid})


def test_create_project_new_wizard_fields(auth_headers, db):
    payload = {
        "name": "TEST_Wizard_Project", "city": "Ghaziabad",
        "plot_area": 200, "plot_unit": "sqyd",
        "ground_coverage": 60, "floors": 3, "basement": 1,
        "stage": "new", "budget": None,
    }
    r = requests.post(f"{BASE_URL}/api/projects", json=payload,
                      headers={"Authorization": auth_headers["Authorization"]}, timeout=30)
    assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
    data = r.json()
    # Compute check: 200 sqyd = 1800 sqft; 60% = 1080; x3 floors + 1080 basement = 4320
    assert data["plot_area_sqft"] == 1800, f"plot_area_sqft mismatch: {data['plot_area_sqft']}"
    assert data["est_construction_area"] == 4320, f"est_construction_area mismatch: {data['est_construction_area']}"
    assert data["ground_floor_area"] == 1080
    assert data["above_ground_area"] == 3240
    assert data["basement_area"] == 1080
    assert data["budget"] is None
    assert data["stage"] == "new"
    assert "id" in data
    pid = data["id"]

    # Verify via GET
    r2 = requests.get(f"{BASE_URL}/api/projects", headers={"Authorization": auth_headers["Authorization"]}, timeout=30)
    assert r2.status_code == 200
    projects = r2.json()
    match = next((p for p in projects if p["id"] == pid), None)
    assert match is not None, "Created project not in list"
    assert match["est_construction_area"] == 4320


def test_budget_omitted_no_422(auth_headers):
    # Budget entirely omitted (not even null in body)
    payload = {
        "name": "TEST_NoBudget", "city": "Delhi",
        "plot_area": 100, "plot_unit": "sqft",
        "ground_coverage": 100, "floors": 1, "basement": 0, "stage": "new",
    }
    r = requests.post(f"{BASE_URL}/api/projects", json=payload,
                      headers={"Authorization": auth_headers["Authorization"]}, timeout=30)
    assert r.status_code == 200, f"Expected 200 with omitted budget, got {r.status_code}: {r.text}"
    data = r.json()
    assert data.get("budget") is None
    assert data["est_construction_area"] == 100  # 100 sqft * 100% * 1 floor


def test_sqm_unit_calc(auth_headers):
    payload = {
        "name": "TEST_SqmProject", "city": "Mumbai",
        "plot_area": 100, "plot_unit": "sqm",
        "ground_coverage": 50, "floors": 2, "basement": 0, "stage": "under_construction",
    }
    r = requests.post(f"{BASE_URL}/api/projects", json=payload,
                      headers={"Authorization": auth_headers["Authorization"]}, timeout=30)
    assert r.status_code == 200
    data = r.json()
    # 100 sqm ≈ 1076 sqft; 50% = 538; x2 = 1076
    assert data["plot_area_sqft"] == 1076
    assert data["est_construction_area"] == 1076
