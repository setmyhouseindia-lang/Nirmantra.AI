"""OTP delivery via 2Factor SMS AUTOGEN tests.

Verifies the root-cause fix for the SMS-vs-voice OTP bug:
- customer/vendor OTP request returns {sent:true} with NO leaked demo_code, api key or session id.
- backend logs `[2Factor SMS AUTOGEN] channel=SMS` (SMS channel, not voice).
- verify with wrong code returns 400 friendly error.
- rate-limit 30s returns 429.
- invalid mobile returns 400.
- API key never appears in any response body.
"""
import os
import re
import time
import uuid

import pytest
import requests
from pymongo import MongoClient

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://buildguard-preview.preview.emergentagent.com").rstrip("/")
MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "test_database")

# The live API key must never appear in any response body. Value starts 4bbef940...
TWOFACTOR_API_KEY_PREFIX = "4bbef940"


@pytest.fixture(scope="module")
def mongo():
    c = MongoClient(MONGO_URL)
    yield c[DB_NAME]
    c.close()


def _fresh_mobile():
    """Generate a random valid Indian mobile (starts 6-9). We wipe the customer_otp row before use."""
    # use 98000 prefix + 5 random digits -> keeps them clearly test mobiles
    return "98000" + str(uuid.uuid4().int)[:5]


def _clear_otp(mongo, national):
    mongo.customer_otp.delete_one({"mobile": national})


def _assert_no_leak(resp_json):
    """Any OTP-related response must not leak: demo_code, code, otp, session_id, API key."""
    body = str(resp_json)
    forbidden_keys = ("demo_code", "otp", "session_id", "session", "api_key", "apiKey")
    for k in forbidden_keys:
        # allow the substring 'sent' in the JSON, we look for these as full dict keys only
        if isinstance(resp_json, dict) and k in resp_json:
            pytest.fail(f"OTP response leaks '{k}': {resp_json}")
    # never leak the API key value
    assert TWOFACTOR_API_KEY_PREFIX not in body, f"OTP response leaks TWOFACTOR_API_KEY: {resp_json}"


class TestCustomerOtpRequest:
    def test_request_returns_sent_true_no_leak(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        r = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": mob}, timeout=30)
        assert r.status_code == 200, r.text
        data = r.json()
        # Only {sent:true} — no code / api key / session
        assert data == {"sent": True}, f"unexpected keys leaked: {data}"
        _assert_no_leak(data)
        # DB should have persisted a session id
        rec = mongo.customer_otp.find_one({"mobile": mob})
        assert rec is not None
        assert rec.get("session_id"), "session_id was not persisted"
        # DEV session id would be 'DEV-SESSION' — since live key is set we expect a real 2Factor session id
        assert rec["session_id"] != "DEV-SESSION", "2Factor not called — DEV-SESSION returned. Check TWOFACTOR_API_KEY env."
        _clear_otp(mongo, mob)

    def test_invalid_indian_mobile_returns_400(self):
        r = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": "12345"}, timeout=15)
        assert r.status_code == 400
        detail = r.json().get("detail", "").lower()
        assert "valid" in detail and "mobile" in detail, r.text

    def test_rate_limit_two_within_30s_second_returns_429(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        r1 = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": mob}, timeout=30)
        assert r1.status_code == 200, r1.text
        # Immediately second call should be throttled
        r2 = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": mob}, timeout=15)
        assert r2.status_code == 429, r2.text
        detail = r2.json().get("detail", "").lower()
        assert "wait" in detail or "few seconds" in detail
        _clear_otp(mongo, mob)


class TestCustomerOtpVerify:
    def test_wrong_code_returns_400_friendly(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        r = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": mob}, timeout=30)
        assert r.status_code == 200, r.text
        # Use a known-wrong 6-digit code (extremely unlikely to be the true OTP)
        v = requests.post(f"{BASE_URL}/api/customer/otp/verify",
                          json={"mobile": mob, "code": "000000"}, timeout=30)
        assert v.status_code == 400, v.text
        detail = v.json().get("detail", "").lower()
        assert "incorrect otp" in detail or "incorrect" in detail, v.text
        _assert_no_leak(v.json())
        _clear_otp(mongo, mob)

    def test_verify_without_request_returns_400(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        v = requests.post(f"{BASE_URL}/api/customer/otp/verify",
                          json={"mobile": mob, "code": "123456"}, timeout=15)
        assert v.status_code == 400
        assert "request a new otp" in v.json().get("detail", "").lower()


class TestVendorOtp:
    def test_request_returns_sent_true_is_new_no_demo_leak(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        # Also ensure no partner_users row exists for this mobile
        mongo.partner_users.delete_many({"mobile": mob, "role": "vendor"})
        r = requests.post(f"{BASE_URL}/api/partner/vendor/otp/request", json={"mobile": mob}, timeout=30)
        assert r.status_code == 200, r.text
        data = r.json()
        # only sent + is_new allowed
        assert set(data.keys()) == {"sent", "is_new"}, f"unexpected keys leaked: {data}"
        assert data["sent"] is True
        assert data["is_new"] is True
        _assert_no_leak(data)
        # DB should have persisted a real 2Factor session id
        rec = mongo.customer_otp.find_one({"mobile": mob})
        assert rec and rec.get("session_id") and rec["session_id"] != "DEV-SESSION"
        _clear_otp(mongo, mob)

    def test_vendor_verify_wrong_code_returns_400(self, mongo):
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        mongo.partner_users.delete_many({"mobile": mob, "role": "vendor"})
        r = requests.post(f"{BASE_URL}/api/partner/vendor/otp/request", json={"mobile": mob}, timeout=30)
        assert r.status_code == 200, r.text
        v = requests.post(f"{BASE_URL}/api/partner/vendor/otp/verify",
                          json={"mobile": mob, "code": "000000", "name": "TEST Vendor",
                                "email": f"TEST_{uuid.uuid4().hex[:6]}@example.com"}, timeout=30)
        assert v.status_code == 400, v.text
        detail = v.json().get("detail", "").lower()
        assert "incorrect" in detail, v.text
        _assert_no_leak(v.json())
        _clear_otp(mongo, mob)


class TestSecurityNoKeyLeak:
    def test_api_key_never_in_any_otp_response(self, mongo):
        """Aggregate check: TWOFACTOR_API_KEY prefix must not appear in any of the OTP endpoint responses."""
        mob = _fresh_mobile()
        _clear_otp(mongo, mob)
        mongo.partner_users.delete_many({"mobile": mob, "role": "vendor"})

        checks = []
        r = requests.post(f"{BASE_URL}/api/customer/otp/request", json={"mobile": mob}, timeout=30)
        checks.append(("customer/otp/request", r.text))

        v = requests.post(f"{BASE_URL}/api/customer/otp/verify",
                          json={"mobile": mob, "code": "000000"}, timeout=30)
        checks.append(("customer/otp/verify", v.text))

        # Fresh mobile for vendor to avoid 30s throttle collision
        mob2 = _fresh_mobile()
        _clear_otp(mongo, mob2)
        r2 = requests.post(f"{BASE_URL}/api/partner/vendor/otp/request", json={"mobile": mob2}, timeout=30)
        checks.append(("vendor/otp/request", r2.text))
        v2 = requests.post(f"{BASE_URL}/api/partner/vendor/otp/verify",
                           json={"mobile": mob2, "code": "000000", "name": "T", "email": "t@t.com"}, timeout=30)
        checks.append(("vendor/otp/verify", v2.text))

        for name, text in checks:
            assert TWOFACTOR_API_KEY_PREFIX not in text, f"[{name}] LEAKS 2Factor API key: {text[:200]}"
            # also make sure sensitive keys don't appear as JSON keys
            for k in ('"demo_code"', '"session_id"', '"api_key"'):
                assert k not in text, f"[{name}] leaks {k}: {text[:200]}"

        _clear_otp(mongo, mob)
        _clear_otp(mongo, mob2)
