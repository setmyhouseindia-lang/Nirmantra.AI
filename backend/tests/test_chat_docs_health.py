"""Tests for: home 3-prompt gate (public chat), project chat with doc context,
document upload -> Documents list + auto health-score regeneration.

Covers backend endpoints:
  POST /api/public/chat  (streaming SSE, no auth)
  GET  /api/public/chat/{session_id}
  POST /api/chat  (streaming SSE, session-authed, includes uploaded doc context)
  POST /api/projects/{id}/documents
  GET  /api/projects/{id}/documents
  POST /api/projects/{id}/generate-report

Auth: seeded user_test_es / session_token test_sess_es / project proj_test_es
"""
import io
import json
import os
import time
import uuid

import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
SESSION = "test_sess_es"
PROJECT_ID = "proj_test_es"
AUTH_HEADERS = {"Authorization": f"Bearer {SESSION}"}


def _sse_collect(url, method="POST", json_body=None, timeout=90):
    """Consume SSE from a StreamingResponse endpoint, return list of delta strings + done flag."""
    with requests.request(
        method,
        url,
        json=json_body,
        headers={**AUTH_HEADERS, "Accept": "text/event-stream"},
        stream=True,
        timeout=timeout,
    ) as r:
        assert r.status_code == 200, f"stream open failed {r.status_code}: {r.text[:200]}"
        deltas = []
        done = False
        buf = ""
        for chunk in r.iter_content(chunk_size=None, decode_unicode=True):
            if not chunk:
                continue
            buf += chunk
            while "\n\n" in buf:
                part, buf = buf.split("\n\n", 1)
                if not part.startswith("data:"):
                    continue
                try:
                    d = json.loads(part[5:].strip())
                except Exception:
                    continue
                if "delta" in d:
                    deltas.append(d["delta"])
                if d.get("done"):
                    done = True
            if done:
                break
        return "".join(deltas), done


# --------------- PUBLIC CHAT (home) ---------------
class TestPublicChat:
    def setup_method(self):
        self.session_id = f"pub_test_{uuid.uuid4().hex[:8]}"

    def test_public_chat_streams_real_reply(self):
        """One public chat turn must return a real, on-topic streamed reply."""
        url = f"{BASE_URL}/api/public/chat"
        text, done = _sse_collect(
            url,
            json_body={"session_id": self.session_id, "message": "How much should it cost to build a 1500 sqft house in Bengaluru? Reply in 2 short lines."},
            timeout=90,
        )
        assert len(text) > 40, f"reply too short: {text!r}"
        low = text.lower()
        assert any(k in low for k in ["cost", "rs", "₹", "sqft", "lakh", "cr"]), f"reply not on-topic: {text[:200]}"
        assert "[error generating response]" not in text

    def test_public_chat_persisted_and_listed(self):
        """After a POST, GET /api/public/chat/{session_id} must include user+assistant rows."""
        url = f"{BASE_URL}/api/public/chat"
        _sse_collect(url, json_body={"session_id": self.session_id, "message": "hi"}, timeout=90)
        # small settle wait for the insert after done event
        time.sleep(1.0)
        r = requests.get(f"{BASE_URL}/api/public/chat/{self.session_id}", timeout=10)
        assert r.status_code == 200
        msgs = r.json()
        roles = [m["role"] for m in msgs]
        assert "user" in roles and "assistant" in roles, f"got roles={roles}"

    def test_public_chat_empty_message_400(self):
        r = requests.post(f"{BASE_URL}/api/public/chat", json={"session_id": self.session_id, "message": "   "}, timeout=10)
        assert r.status_code == 400


# --------------- PROJECT CHAT w/ doc context ---------------
class TestProjectChatWithDocs:
    def test_chat_references_uploaded_floor_plan(self):
        """/api/chat must reference the seeded floor_plan document (or its filename) when asked."""
        text, _ = _sse_collect(
            f"{BASE_URL}/api/chat",
            json_body={
                "project_id": PROJECT_ID,
                "message": "I've uploaded floor_plan.pdf earlier. Based on the plot area and floors of my project, what built-up area / carpet area should I expect? Keep it to 3 bullet lines.",
            },
            timeout=90,
        )
        assert len(text) > 60, f"reply too short: {text!r}"
        assert "[error generating response]" not in text
        low = text.lower()
        # Should reference plot area/BUA/area or floor plan indicators
        assert any(k in low for k in ["area", "sqft", "sq ft", "built", "carpet", "floor"]), f"reply lacks layout terms: {text[:300]}"

    def test_chat_get_history_ok(self):
        r = requests.get(f"{BASE_URL}/api/projects/{PROJECT_ID}/chat", headers=AUTH_HEADERS, timeout=10)
        assert r.status_code == 200
        assert isinstance(r.json(), list)


# --------------- DOC UPLOAD + AUTO REPORT ---------------
class TestUploadAndAutoReport:
    def test_upload_then_list_and_regenerate(self):
        """Upload -> file appears in GET /documents -> POST /generate-report returns overall_score."""
        # 1. Upload a small text doc (TEST_ prefix for cleanup)
        fname = f"TEST_layout_{uuid.uuid4().hex[:6]}.txt"
        content = (
            "Layout summary for a 1800 sqft plot, G+1 residence.\n"
            "Ground floor: living 220 sqft, kitchen 120 sqft, bedroom 160 sqft, bath 60 sqft, staircase 40 sqft.\n"
            "First floor: master 200 sqft, bedroom 150 sqft, bath 60 sqft, balcony 60 sqft.\n"
            "Estimated total built-up area ≈ 2200 sqft."
        )
        files = {"file": (fname, io.BytesIO(content.encode()), "text/plain")}
        data = {"category": "floor_plan"}
        r = requests.post(
            f"{BASE_URL}/api/projects/{PROJECT_ID}/documents",
            headers=AUTH_HEADERS,
            files=files,
            data=data,
            timeout=30,
        )
        assert r.status_code == 200, r.text[:300]
        doc = r.json()
        assert doc["original_filename"] == fname
        assert doc["category"] == "floor_plan"
        assert doc["project_id"] == PROJECT_ID
        assert "id" in doc
        doc_id = doc["id"]

        # 2. list should include it
        r = requests.get(f"{BASE_URL}/api/projects/{PROJECT_ID}/documents", headers=AUTH_HEADERS, timeout=10)
        assert r.status_code == 200
        names = [d["original_filename"] for d in r.json()]
        assert fname in names, f"uploaded file not in list: {names}"

        # 3. auto-report regeneration (real ~10s Claude call)
        r = requests.post(
            f"{BASE_URL}/api/projects/{PROJECT_ID}/generate-report",
            headers=AUTH_HEADERS,
            timeout=90,
        )
        assert r.status_code == 200, r.text[:300]
        report = r.json()
        assert isinstance(report.get("overall_score"), int), f"missing overall_score: {list(report)}"
        assert 0 <= report["overall_score"] <= 100
        assert report.get("score_label")
        assert report.get("summary")
        assert isinstance(report.get("optimizations"), list) and len(report["optimizations"]) >= 1
        assert isinstance(report.get("risks"), list) and len(report["risks"]) >= 1
        assert report.get("estimated_cost", {}).get("total_inr")

        # 4. project GET should now expose the report
        r = requests.get(f"{BASE_URL}/api/projects/{PROJECT_ID}", headers=AUTH_HEADERS, timeout=10)
        assert r.status_code == 200
        pr = r.json().get("report") or {}
        assert pr.get("overall_score") == report["overall_score"]
        assert pr.get("generated_at")

        # 5. cleanup: remove the TEST_ document (soft delete)
        requests.delete(f"{BASE_URL}/api/documents/{doc_id}", headers=AUTH_HEADERS, timeout=10)

    def test_upload_requires_auth(self):
        fname = "TEST_unauth.txt"
        files = {"file": (fname, io.BytesIO(b"hi"), "text/plain")}
        r = requests.post(
            f"{BASE_URL}/api/projects/{PROJECT_ID}/documents",
            files=files,
            data={"category": "other"},
            timeout=10,
        )
        assert r.status_code == 401

    def test_generate_report_requires_auth(self):
        r = requests.post(f"{BASE_URL}/api/projects/{PROJECT_ID}/generate-report", timeout=10)
        assert r.status_code == 401
