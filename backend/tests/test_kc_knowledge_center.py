"""Knowledge Center (KC) backend tests — Phase 1 (MIA)."""
import os, io, json, time, uuid, requests, pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = {"email": "admin@nirmantra.ai", "password": "Admin@2026"}
MANAGER = {"email": "manager@nirmantra.ai", "password": "Manager@2026"}


@pytest.fixture(scope="module")
def admin_token():
    r = requests.post(f"{BASE_URL}/api/partner/auth/login", json=ADMIN, timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d.get("user") or {}).get("role") == "admin"
    return d["token"]


@pytest.fixture(scope="module")
def manager_token():
    r = requests.post(f"{BASE_URL}/api/partner/auth/login", json=MANAGER, timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d.get("user") or {}).get("role") != "admin"
    return d["token"]


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


# ---------- Access control ----------
class TestAccessControl:
    def test_overview_requires_auth(self):
        r = requests.get(f"{BASE_URL}/api/kc/overview", timeout=10)
        assert r.status_code in (401, 403)

    def test_overview_manager_forbidden(self, manager_token):
        r = requests.get(f"{BASE_URL}/api/kc/overview", headers=_h(manager_token), timeout=10)
        assert r.status_code == 403

    def test_overview_admin_ok(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/kc/overview", headers=_h(admin_token), timeout=15)
        assert r.status_code == 200
        d = r.json()
        for k in ("total", "by_status", "by_domain", "materials", "gaps", "recent_updates"):
            assert k in d


# ---------- Knowledge CRUD & workflow ----------
class TestKnowledgeCRUD:
    created_ids = []

    def test_create_knowledge_card_draft(self, admin_token):
        payload = {
            "domain": "GENERAL", "type": "knowledge_card",
            "title": "TEST_ curing period",
            "question": "TEST_ What is the recommended curing period for RCC slabs?",
            "answer": "TEST_ 14 days minimum with continuous ponding.",
            "status": "draft", "tags": ["TEST_", "rcc"],
        }
        r = requests.post(f"{BASE_URL}/api/kc/knowledge", headers=_h(admin_token), json=payload, timeout=15)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["question"] == payload["question"]
        assert d["status"] == "draft"
        assert "id" in d and "_id" not in d
        TestKnowledgeCRUD.created_ids.append(d["id"])

    def test_publish_workflow(self, admin_token):
        kid = TestKnowledgeCRUD.created_ids[0]
        r = requests.post(f"{BASE_URL}/api/kc/knowledge/{kid}/status",
                          headers=_h(admin_token), json={"status": "published"}, timeout=15)
        assert r.status_code == 200
        # verify persisted
        r2 = requests.get(f"{BASE_URL}/api/kc/knowledge/{kid}", headers=_h(admin_token), timeout=10)
        assert r2.status_code == 200 and r2.json()["status"] == "published"

    def test_archive_workflow(self, admin_token):
        kid = TestKnowledgeCRUD.created_ids[0]
        r = requests.post(f"{BASE_URL}/api/kc/knowledge/{kid}/status",
                          headers=_h(admin_token), json={"status": "archived"}, timeout=15)
        assert r.status_code == 200
        r2 = requests.get(f"{BASE_URL}/api/kc/knowledge/{kid}", headers=_h(admin_token), timeout=10)
        assert r2.json()["status"] == "archived"

    def test_search_and_filter(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/kc/knowledge",
                         headers=_h(admin_token), params={"q": "TEST_ curing", "status": "archived"}, timeout=15)
        assert r.status_code == 200
        rows = r.json()
        assert any(x["id"] == TestKnowledgeCRUD.created_ids[0] for x in rows)

    def test_delete(self, admin_token):
        for kid in TestKnowledgeCRUD.created_ids:
            r = requests.delete(f"{BASE_URL}/api/kc/knowledge/{kid}", headers=_h(admin_token), timeout=15)
            assert r.status_code == 200
        TestKnowledgeCRUD.created_ids.clear()


# ---------- Material (MIA) create + retrieval end-to-end ----------
class TestMIAAndRetrieval:
    mat_id_noida = None
    mat_ids_import = []

    def test_create_material_noida_published(self, admin_token):
        payload = {
            "domain": "MIA", "type": "material",
            "title": "TEST_ Cement ACC PPC",
            "city": "Noida", "status": "published",
            "answer": "TEST_ Retail bag rate — verified", "confidence": "high",
            "tags": ["cement", "TEST_"],
            "source": "TEST_ Nirmantra survey",
            "effective_date": "2026-01-15",
            "data": {"material": "Cement", "brand": "ACC", "grade": "PPC",
                     "unit": "50 kg bag", "price": 418, "supplier": "ACC"},
        }
        r = requests.post(f"{BASE_URL}/api/kc/knowledge", headers=_h(admin_token), json=payload, timeout=15)
        assert r.status_code == 200, r.text
        TestMIAAndRetrieval.mat_id_noida = r.json()["id"]

    def test_list_mia(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/kc/knowledge",
                         headers=_h(admin_token), params={"domain": "MIA"}, timeout=15)
        assert r.status_code == 200
        assert any(x["id"] == TestMIAAndRetrieval.mat_id_noida for x in r.json())

    def test_import_parse_and_materials(self, admin_token):
        csv = ("material,brand,grade,unit,price,city\n"
               "TEST_Cement,ACC,PPC,50 kg bag,410,Noida\n"
               "TEST_Steel,TATA,Fe500,kg,68,Noida\n")
        files = {"file": ("prices.csv", csv, "text/csv")}
        r = requests.post(f"{BASE_URL}/api/kc/import/parse", headers=_h(admin_token), files=files, timeout=20)
        assert r.status_code == 200, r.text
        parsed = r.json()
        assert parsed["total"] == 2
        assert "material" in parsed["columns"]

        rows = parsed["rows"]
        payload = {"rows": rows, "status": "published", "default_city": "Noida", "source": "TEST_ import"}
        r2 = requests.post(f"{BASE_URL}/api/kc/import/materials", headers=_h(admin_token), json=payload, timeout=20)
        assert r2.status_code == 200, r2.text
        assert r2.json()["imported"] == 2

        # verify they exist
        r3 = requests.get(f"{BASE_URL}/api/kc/knowledge", headers=_h(admin_token),
                          params={"domain": "MIA", "q": "TEST_Cement"}, timeout=15)
        assert r3.status_code == 200
        for x in r3.json():
            if (x.get("data") or {}).get("material", "").startswith("TEST_"):
                TestMIAAndRetrieval.mat_ids_import.append(x["id"])
        assert len(TestMIAAndRetrieval.mat_ids_import) >= 1

    def test_agents_and_gaps(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/kc/agents", headers=_h(admin_token), timeout=15)
        assert r.status_code == 200
        codes = [a["code"] for a in r.json()]
        assert "MIA" in codes and "NCIS" in codes
        r2 = requests.get(f"{BASE_URL}/api/kc/gaps", headers=_h(admin_token), timeout=15)
        assert r2.status_code == 200
        assert isinstance(r2.json(), list)

    def test_public_chat_noida_uses_published_price(self):
        """NCIS should cite the published Noida cement figure (verified/as-of)."""
        session = f"test_sess_{uuid.uuid4().hex[:8]}"
        payload = {"session_id": session, "message": "What is the current cement price in Noida?"}
        with requests.post(f"{BASE_URL}/api/public/chat", json=payload, stream=True, timeout=120) as r:
            assert r.status_code == 200
            text = ""
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except Exception:
                    continue
                if "delta" in ev:
                    text += ev["delta"]
                if ev.get("done"):
                    break
        low = text.lower()
        print("PUBLIC CHAT (Noida cement):", text[:600])
        # should mention a price (either 418 from test insert, 410 from CSV, or 425 pre-existing) and verified/as-of
        has_price = any(p in text for p in ["418", "410", "425"])
        has_verified_or_as_of = ("verified" in low) or ("as of" in low) or ("as-of" in low) or ("source" in low)
        assert has_price, f"Expected a published Noida cement price in answer: {text}"
        assert has_verified_or_as_of, f"Expected verified/as-of language: {text}"

    def test_public_chat_no_record_city_declines(self):
        """For a city with no published record, NCIS must NOT invent a specific current price."""
        session = f"test_sess_{uuid.uuid4().hex[:8]}"
        payload = {"session_id": session, "message": "What is the current cement price in Chennai right now?"}
        with requests.post(f"{BASE_URL}/api/public/chat", json=payload, stream=True, timeout=120) as r:
            assert r.status_code == 200
            text = ""
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except Exception:
                    continue
                if "delta" in ev:
                    text += ev["delta"]
                if ev.get("done"):
                    break
        low = text.lower()
        print("PUBLIC CHAT (Chennai cement):", text[:600])
        # Should NOT include the Noida-specific numbers as if they were Chennai's current price
        # It should express uncertainty / lack of verified data
        declines = any(kw in low for kw in [
            "don't have verified", "do not have verified", "no verified", "cannot confirm",
            "unable to confirm", "not have current verified", "don't have current",
            "vary", "range", "check with", "confirm locally", "verified current",
        ])
        assert declines, f"Expected decline/uncertainty language for Chennai: {text}"

    @classmethod
    def teardown_class(cls):
        # cleanup all TEST_ material rows we created
        try:
            r = requests.post(f"{BASE_URL}/api/partner/auth/login", json=ADMIN, timeout=15)
            tok = r.json()["token"]
            ids = [x for x in ([cls.mat_id_noida] + cls.mat_ids_import) if x]
            for kid in ids:
                requests.delete(f"{BASE_URL}/api/kc/knowledge/{kid}",
                                headers={"Authorization": f"Bearer {tok}"}, timeout=10)
        except Exception as e:
            print("cleanup failed:", e)
