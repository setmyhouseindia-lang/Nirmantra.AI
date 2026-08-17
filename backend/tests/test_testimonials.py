"""Backend tests for public + admin testimonials CRUD and security."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
assert BASE_URL, "REACT_APP_BACKEND_URL must be set"

ADMIN = {"email": "admin@nirmantra.ai", "password": "Admin@2026"}
MANAGER = {"email": "manager@nirmantra.ai", "password": "Manager@2026"}


def _login(creds):
    r = requests.post(f"{BASE_URL}/api/partner/auth/login", json=creds, timeout=15)
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text}"
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_headers():
    return {"Authorization": f"Bearer {_login(ADMIN)}"}


@pytest.fixture(scope="module")
def manager_headers():
    return {"Authorization": f"Bearer {_login(MANAGER)}"}


# --- Public endpoint ---
class TestPublicTestimonials:
    def test_public_returns_published_only(self):
        r = requests.get(f"{BASE_URL}/api/testimonials", timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)
        assert len(data) >= 3, f"expected >=3 seeded testimonials, got {len(data)}"
        # Required fields, no _id leak
        for t in data:
            assert "_id" not in t
            for k in ("id", "customer_name", "initials", "city", "customer_type", "review", "verified"):
                assert k in t
        # Sorted by display_order asc
        orders = [t.get("display_order", 0) for t in data]
        assert orders == sorted(orders)
        # Seeded Delhi-NCR names present
        names = {t["customer_name"] for t in data}
        assert any("Amit" in n for n in names)


# --- Admin CRUD ---
class TestAdminTestimonialsCRUD:
    created_id = None

    def test_admin_list(self, admin_headers):
        r = requests.get(f"{BASE_URL}/api/partner/testimonials", headers=admin_headers, timeout=15)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_manager_can_list(self, manager_headers):
        r = requests.get(f"{BASE_URL}/api/partner/testimonials", headers=manager_headers, timeout=15)
        assert r.status_code == 200

    def test_create_and_persist(self, admin_headers):
        payload = {
            "customer_name": "TEST_ Anita Verma", "initials": "AV", "city": "Noida",
            "locality": "Sector 62", "customer_type": "Homeowner",
            "review": "TEST_ automated review for pytest coverage of testimonials CRUD.",
            "project_type": "New home", "display_order": 99,
            "verified": True, "published": True,
        }
        r = requests.post(f"{BASE_URL}/api/partner/testimonials", json=payload, headers=admin_headers, timeout=15)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["customer_name"] == payload["customer_name"]
        assert body["verified"] is True
        assert "id" in body
        assert "_id" not in body
        TestAdminTestimonialsCRUD.created_id = body["id"]

        # Verify persistence via admin list
        r2 = requests.get(f"{BASE_URL}/api/partner/testimonials", headers=admin_headers, timeout=15)
        ids = [x["id"] for x in r2.json()]
        assert body["id"] in ids

        # Verify appears in PUBLIC list (published=True)
        pub = requests.get(f"{BASE_URL}/api/testimonials", timeout=15).json()
        assert body["id"] in [x["id"] for x in pub]

    def test_update_and_unpublish_hides_from_public(self, admin_headers):
        tid = TestAdminTestimonialsCRUD.created_id
        assert tid
        payload = {
            "customer_name": "TEST_ Anita Verma", "initials": "AV", "city": "Noida",
            "locality": "Sector 62", "customer_type": "Homeowner",
            "review": "TEST_ updated review text.", "project_type": "New home",
            "display_order": 99, "verified": False, "published": False,
        }
        r = requests.put(f"{BASE_URL}/api/partner/testimonials/{tid}", json=payload, headers=admin_headers, timeout=15)
        assert r.status_code == 200
        # Public no longer contains it
        pub = requests.get(f"{BASE_URL}/api/testimonials", timeout=15).json()
        assert tid not in [x["id"] for x in pub], "Draft testimonial still shown publicly"

    def test_delete(self, admin_headers):
        tid = TestAdminTestimonialsCRUD.created_id
        r = requests.delete(f"{BASE_URL}/api/partner/testimonials/{tid}", headers=admin_headers, timeout=15)
        assert r.status_code == 200
        # Confirm gone
        r2 = requests.get(f"{BASE_URL}/api/partner/testimonials", headers=admin_headers, timeout=15)
        assert tid not in [x["id"] for x in r2.json()]

    def test_update_404(self, admin_headers):
        payload = {"customer_name": "x", "review": "y"}
        r = requests.put(f"{BASE_URL}/api/partner/testimonials/does-not-exist",
                         json=payload, headers=admin_headers, timeout=15)
        assert r.status_code == 404


# --- Security ---
class TestSecurity:
    def test_no_auth_admin_list_forbidden(self):
        r = requests.get(f"{BASE_URL}/api/partner/testimonials", timeout=15)
        assert r.status_code in (401, 403)

    def test_manager_cannot_create(self, manager_headers):
        payload = {"customer_name": "TEST_ mgr", "review": "TEST_ mgr should fail"}
        r = requests.post(f"{BASE_URL}/api/partner/testimonials", json=payload,
                          headers=manager_headers, timeout=15)
        assert r.status_code in (401, 403), f"manager should not create, got {r.status_code}"

    def test_manager_cannot_delete(self, admin_headers, manager_headers):
        # Create as admin, try delete as manager
        payload = {"customer_name": "TEST_ delme", "review": "TEST_", "published": False}
        cr = requests.post(f"{BASE_URL}/api/partner/testimonials", json=payload,
                           headers=admin_headers, timeout=15)
        assert cr.status_code == 200
        tid = cr.json()["id"]
        r = requests.delete(f"{BASE_URL}/api/partner/testimonials/{tid}",
                            headers=manager_headers, timeout=15)
        assert r.status_code in (401, 403)
        # cleanup
        requests.delete(f"{BASE_URL}/api/partner/testimonials/{tid}", headers=admin_headers, timeout=15)
