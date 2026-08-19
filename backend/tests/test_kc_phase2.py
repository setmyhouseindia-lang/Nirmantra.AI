"""KC Phase 2 backend tests: multi-agent routing, documents ingestion, agents registry."""
import os, io, json, uuid, requests, pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL").rstrip("/")
ADMIN = {"email": "admin@nirmantra.ai", "password": "Admin@2026"}


@pytest.fixture(scope="module")
def admin_token():
    r = requests.post(f"{BASE_URL}/api/partner/auth/login", json=ADMIN, timeout=15)
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _h(t): return {"Authorization": f"Bearer {t}"}


def _stream_chat(msg):
    session = f"test_sess_{uuid.uuid4().hex[:8]}"
    text = ""
    with requests.post(f"{BASE_URL}/api/public/chat",
                       json={"session_id": session, "message": msg},
                       stream=True, timeout=180) as r:
        assert r.status_code == 200, r.text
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
    return text


# ---------- Agents registry Phase 2 ----------
class TestAgentsRegistry:
    def test_agents_include_all_phase2_active_with_keywords(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/kc/agents", headers=_h(admin_token), timeout=15)
        assert r.status_code == 200
        agents = {a["code"]: a for a in r.json()}
        for code in ("MIA", "DIA", "QIA", "BYLAW"):
            assert code in agents, f"missing agent {code}"
            assert agents[code].get("active") is True, f"{code} not active"
            kws = agents[code].get("keywords") or []
            assert len(kws) > 0, f"{code} has no keywords"


# ---------- Document ingestion ----------
class TestDocumentIngestion:
    created_ids = []

    def test_upload_txt_creates_draft(self, admin_token):
        content = (b"TEST_ PHASE2 DOC\n"
                   b"Cement should be stored on wooden planks 150mm above floor.\n"
                   b"Curing of RCC slabs must be at least 14 days by ponding.\n")
        files = {"file": ("test_phase2.txt", content, "text/plain")}
        data = {"domain": "MIA", "title": "TEST_ Phase2 Doc", "source": "TEST_ upload"}
        r = requests.post(f"{BASE_URL}/api/kc/documents", headers=_h(admin_token),
                          files=files, data=data, timeout=30)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert body["extracted_chars"] > 20
        assert "curing" in (body.get("preview") or "").lower()
        did = body["id"]
        TestDocumentIngestion.created_ids.append(did)

        # verify DRAFT (must NOT auto-publish) and persisted with chosen domain
        g = requests.get(f"{BASE_URL}/api/kc/knowledge/{did}", headers=_h(admin_token), timeout=15)
        assert g.status_code == 200
        rec = g.json()
        assert rec["status"] == "draft"
        assert rec["domain"] == "MIA"
        assert rec["type"] == "document"

    def test_publish_document(self, admin_token):
        did = TestDocumentIngestion.created_ids[0]
        r = requests.post(f"{BASE_URL}/api/kc/knowledge/{did}/status",
                          headers=_h(admin_token), json={"status": "published"}, timeout=15)
        assert r.status_code == 200
        g = requests.get(f"{BASE_URL}/api/kc/knowledge/{did}", headers=_h(admin_token), timeout=10)
        assert g.json()["status"] == "published"

    @classmethod
    def teardown_class(cls):
        try:
            tok = requests.post(f"{BASE_URL}/api/partner/auth/login", json=ADMIN, timeout=15).json()["token"]
            for did in cls.created_ids:
                requests.delete(f"{BASE_URL}/api/kc/knowledge/{did}",
                                headers={"Authorization": f"Bearer {tok}"}, timeout=10)
        except Exception:
            pass


# ---------- Multi-agent NCIS routing (uses pre-seeded published records) ----------
class TestNCISRouting:
    def test_design_question_uses_dia(self):
        txt = _stream_chat("What is a good master bedroom size?")
        print("DIA answer:", txt[:400])
        low = txt.lower()
        # DIA record ~12x14 ft / 168 sq ft
        assert ("12" in txt and "14" in txt) or "168" in txt, f"expected DIA record cited: {txt[:400]}"
        assert "bedroom" in low

    def test_quantity_question_uses_qia(self):
        txt = _stream_chat("How do I estimate how many floor tiles I need?")
        print("QIA answer:", txt[:400])
        low = txt.lower()
        # QIA wastage ~8%
        assert "8" in txt and ("%" in txt or "percent" in low or "wastage" in low), \
            f"expected QIA wastage cited: {txt[:400]}"

    def test_bylaw_question_uses_bylaw_with_qualification(self):
        txt = _stream_chat("Can I build G+3 on my plot in Greater Noida?")
        print("BYLAW answer:", txt[:500])
        low = txt.lower()
        # Should mention G+2 GNIDA and include a qualification
        assert "g+2" in low or "g + 2" in low or "ground + 2" in low, f"expected G+2 cited: {txt[:400]}"
        qualifiers = ["verify", "current regulation", "not legal", "not a legal", "confirm",
                      "sanction", "authority", "consult", "check with", "gnida"]
        assert any(q in low for q in qualifiers), f"expected qualification: {txt[:400]}"

    def test_multi_agent_combines_design_and_quantity(self):
        txt = _stream_chat("For my house in Noida what flooring should I choose and roughly how much will tiles cost?")
        print("MULTI answer:", txt[:600])
        low = txt.lower()
        # should touch multiple domains: material/design/quantity signals
        signals = 0
        for kw in ["tile", "floor", "cement", "425", "wastage", "8%", "bedroom", "living",
                   "vitrified", "ceramic", "sq ft", "sqft", "per sq", "quantity"]:
            if kw in low:
                signals += 1
        assert signals >= 3, f"expected multi-domain signals, got {signals}: {txt[:500]}"

    def test_mia_regression_noida_cement(self):
        txt = _stream_chat("What is the current cement price in Noida?")
        print("MIA regression:", txt[:400])
        low = txt.lower()
        assert "425" in txt, f"expected Rs 425 cited: {txt[:400]}"
        assert ("as of" in low) or ("verified" in low) or ("source" in low), \
            f"expected verified/as-of language: {txt[:400]}"

    def test_fallback_chennai_declines(self):
        txt = _stream_chat("What is the current cement price in Chennai?")
        print("Chennai fallback:", txt[:400])
        low = txt.lower()
        # Must NOT invent a specific current Chennai number
        declines = ["don't have verified", "do not have verified", "no verified", "cannot confirm",
                    "unable to confirm", "not have current", "vary", "range", "check with",
                    "confirm locally", "verified current", "don't have current"]
        assert any(k in low for k in declines), f"expected decline for Chennai: {txt[:400]}"
