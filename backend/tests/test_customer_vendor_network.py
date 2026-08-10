"""Backend tests for Customer Vendor Network (Partners public listing, contact OTP, leads, admin, reviews)."""
import os
import pytest
import requests

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
API = f"{BASE}/api"


# ---------- fixtures ----------
@pytest.fixture(scope="module")
def s():
    return requests.Session()


@pytest.fixture(scope="module")
def admin_token(s):
    r = s.post(f"{API}/partner/auth/login", json={"email": "admin@nirmantra.ai", "password": "Admin@2026"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_h(admin_token):
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture(scope="module")
def directory(s):
    r = s.get(f"{API}/partner/public/directory")
    assert r.status_code == 200
    return r.json()


# ---------- Public listing ----------
class TestPublicDirectory:
    def test_directory_returns_live_verified(self, directory):
        assert isinstance(directory, list)
        assert len(directory) > 0, "Expected demo vendors migrated to live+verified"
        for v in directory:
            assert v.get("verified") is True
            # phone must NOT be exposed on listing
            for k in ("phone", "mobile"):
                assert k not in v, f"Card leaks {k}"

    def test_directory_filter_city(self, s, directory):
        # pick a city from any card
        city = None
        for v in directory:
            sc = v.get("service_cities") or ""
            if sc:
                city = sc.split(",")[0].strip(); break
        assert city
        r = s.get(f"{API}/partner/public/directory", params={"city": city})
        assert r.status_code == 200
        data = r.json()
        assert len(data) > 0
        for v in data:
            assert city.lower() in (v.get("service_cities", "") or "").lower()

    def test_directory_filter_category(self, s, directory):
        cat = None
        for v in directory:
            if v.get("categories"): cat = v["categories"][0]; break
        assert cat
        r = s.get(f"{API}/partner/public/directory", params={"category": cat})
        assert r.status_code == 200
        for v in r.json():
            assert cat in v.get("categories", [])

    def test_cities_endpoint(self, s):
        r = s.get(f"{API}/partner/public/cities")
        assert r.status_code == 200
        assert isinstance(r.json(), list)


class TestPublicVendorDetail:
    def test_public_profile_no_phone(self, s, directory):
        vid = directory[0]["id"]
        r = s.get(f"{API}/partner/public/vendor/{vid}")
        assert r.status_code == 200
        d = r.json()
        assert d["id"] == vid
        assert d.get("verified") is True
        assert d.get("email"), "Business email should be shown"
        for k in ("phone", "mobile"):
            assert k not in d, f"Profile leaks {k}"

    def test_non_public_vendor_404(self, s, admin_h, directory):
        # Remove a vendor then try public detail — but keep test isolated: pick a vendor, mark removed, revert
        vid = directory[-1]["id"]
        # Remove
        rm = s.delete(f"{API}/partner/manage/vendors/{vid}", headers=admin_h)
        assert rm.status_code == 200
        try:
            r = s.get(f"{API}/partner/public/vendor/{vid}")
            assert r.status_code == 404
        finally:
            # Restore live+verified
            s.put(f"{API}/partner/manage/vendors/{vid}/status", headers=admin_h, json={"status": "live"})
            s.put(f"{API}/partner/manage/vendors/{vid}/verify", headers=admin_h, json={"verified": True})


# ---------- Customer OTP + Contact flow ----------
@pytest.fixture(scope="module")
def customer(s):
    import time
    mobile = f"98765{int(time.time()) % 100000:05d}"
    r = s.post(f"{API}/customer/otp/request", json={"mobile": mobile})
    assert r.status_code == 200, r.text
    code = r.json()["demo_code"]
    r2 = s.post(f"{API}/customer/otp/verify", json={"mobile": mobile, "code": code, "name": "TEST_Customer"})
    assert r2.status_code == 200, r2.text
    return {"token": r2.json()["token"], "mobile": mobile, "id": r2.json()["customer"]["id"]}


class TestContactFlow:
    def test_contact_requires_auth(self, s, directory):
        vid = directory[0]["id"]
        r = requests.post(f"{API}/partner/public/vendor/{vid}/contact",
                          json={"project_requirement": "Test", "city": "Delhi", "category": "Interior"})
        assert r.status_code == 401

    def test_contact_creates_lead_reveals_phone(self, s, customer, directory):
        vid = directory[0]["id"]
        h = {"Authorization": f"Bearer {customer['token']}"}
        r = requests.post(f"{API}/partner/public/vendor/{vid}/contact", headers=h,
                          json={"project_requirement": "TEST_Need 2BHK design", "city": "Delhi", "category": "Interior"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["ok"] is True
        assert d["contact"].get("phone"), "Phone should be revealed after verify"
        assert d["contact"].get("email")
        assert d.get("lead_id")

    def test_customer_me(self, customer):
        r = requests.get(f"{API}/customer/me", headers={"Authorization": f"Bearer {customer['token']}"})
        assert r.status_code == 200
        assert r.json()["mobile"] == customer["mobile"]


# ---------- Reviews ----------
class TestReviews:
    def test_new_lead_not_eligible(self, customer, directory):
        vid = directory[0]["id"]
        h = {"Authorization": f"Bearer {customer['token']}"}
        r = requests.get(f"{API}/partner/public/vendor/{vid}/can-review", headers=h)
        assert r.status_code == 200
        assert r.json()["eligible"] is False

    def test_review_forbidden_without_completed_lead(self, customer, directory):
        vid = directory[0]["id"]
        h = {"Authorization": f"Bearer {customer['token']}"}
        r = requests.post(f"{API}/partner/public/vendor/{vid}/review", headers=h,
                          json={"rating": 5, "review": "great"})
        assert r.status_code == 403

    def test_review_allowed_after_admin_marks_converted(self, s, admin_h, customer, directory):
        vid = directory[0]["id"]
        # Find latest lead for this customer/vendor
        leads = s.get(f"{API}/partner/manage/leads", headers=admin_h, params={"vendor_id": vid}).json()["leads"]
        lead = next((l for l in leads if l["customer_id"] == customer["id"]), None)
        assert lead is not None, "Lead should exist from earlier contact test"
        r = s.put(f"{API}/partner/manage/leads/{lead['id']}/status", headers=admin_h, json={"status": "converted"})
        assert r.status_code == 200
        # now eligible
        h = {"Authorization": f"Bearer {customer['token']}"}
        er = requests.get(f"{API}/partner/public/vendor/{vid}/can-review", headers=h)
        assert er.json()["eligible"] is True
        rv = requests.post(f"{API}/partner/public/vendor/{vid}/review", headers=h,
                           json={"rating": 5, "review": "TEST_excellent"})
        assert rv.status_code == 200


# ---------- Vendor login + leads ----------
@pytest.fixture(scope="module")
def vendor_token():
    # use a fresh session so the vendor cookie doesn't override admin session `s`
    vs = requests.Session()
    mob = "9000000000"
    r = vs.post(f"{API}/partner/vendor/otp/request", json={"mobile": mob})
    assert r.status_code == 200, r.text
    code = r.json()["demo_code"]
    r2 = vs.post(f"{API}/partner/vendor/otp/verify", json={"mobile": mob, "code": code, "name": "Demo Vendor", "email": "demo@vendor.com"})
    assert r2.status_code == 200, r2.text
    return r2.json()["token"]


class TestVendorLeads:
    def test_vendor_leads_no_customer_id(self, vendor_token):
        r = requests.get(f"{API}/partner/vendor/leads", headers={"Authorization": f"Bearer {vendor_token}"})
        assert r.status_code == 200
        d = r.json()
        for f in ("total", "new", "contacted", "pending", "closed", "converted"):
            assert f in d
        for l in d["leads"]:
            assert "customer_id" not in l


# ---------- Admin leads ----------
class TestAdminLeads:
    def test_manage_leads_aggregate(self, s, admin_h):
        r = s.get(f"{API}/partner/manage/leads", headers=admin_h)
        assert r.status_code == 200
        d = r.json()
        assert "leads" in d and isinstance(d["leads"], list)
        for k in ("total", "new", "contacted", "pending", "closed", "converted"):
            assert k in d

    def test_manage_leads_export_xlsx(self, s, admin_h):
        r = s.get(f"{API}/partner/manage/leads/export.xlsx", headers=admin_h)
        assert r.status_code == 200
        ct = r.headers.get("content-type", "")
        assert "spreadsheet" in ct or "xlsx" in ct
        # XLSX is a zip -> starts with 'PK'
        assert r.content[:2] == b"PK"


# ---------- Admin verify/live/remove trust rule ----------
class TestTrustRule:
    def test_unverified_hidden_from_public(self, s, admin_h, directory):
        vid = directory[-2]["id"]
        s.put(f"{API}/partner/manage/vendors/{vid}/verify", headers=admin_h, json={"verified": False})
        try:
            listing = s.get(f"{API}/partner/public/directory").json()
            assert not any(v["id"] == vid for v in listing)
            detail = s.get(f"{API}/partner/public/vendor/{vid}")
            assert detail.status_code == 404
        finally:
            s.put(f"{API}/partner/manage/vendors/{vid}/verify", headers=admin_h, json={"verified": True})
