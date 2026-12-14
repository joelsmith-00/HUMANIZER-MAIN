"""Razorpay payments for the Pro plan: orders, signature checks, webhook, expiry and no double-counting."""

import hashlib
import hmac
import json
import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx
from fastapi.testclient import TestClient

import billing
import main
from plans import PlanStore, effective_plan, plan_from_metadata, plans, to_timestamp
from job_store import RecordStore

KEY_ID = "rzp_test_placeholder"
KEY_SECRET = "test-secret-placeholder"
WEBHOOK_SECRET = "webhook-secret-placeholder"
DAY = 86400


def sign(message, secret):
    return hmac.new(secret.encode(), message.encode() if isinstance(message, str) else message, hashlib.sha256).hexdigest()


class FakeRazorpay:
    """Stands in for api.razorpay.com."""

    def __init__(self):
        self.orders = {}
        self.payments = {}
        self.calls = []

    def handler(self, request):
        self.calls.append((request.method, request.url.path))
        if request.headers.get("authorization") is None:
            return httpx.Response(401, json={"error": {"description": "no auth"}})
        if request.method == "POST" and request.url.path == "/v1/orders":
            body = json.loads(request.content)
            order_id = f"order_{len(self.orders) + 1}"
            self.orders[order_id] = {"id": order_id, "amount": body["amount"], "currency": body["currency"], "notes": body["notes"], "status": "created"}
            return httpx.Response(200, json=self.orders[order_id])
        if request.method == "GET" and request.url.path.startswith("/v1/orders/"):
            order = self.orders.get(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=order) if order else httpx.Response(400, json={"error": {"description": "The id provided does not exist"}})
        if request.method == "GET" and request.url.path.startswith("/v1/payments/"):
            payment = self.payments.get(request.url.path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=payment) if payment else httpx.Response(400, json={"error": {"description": "The id provided does not exist"}})
        return httpx.Response(404, json={})

    def client(self, config, client):
        return httpx.Client(base_url=billing.API_BASE, auth=(config["key_id"], config["key_secret"]), transport=httpx.MockTransport(self.handler))

    def add_payment(
        self,
        payment_id,
        amount,
        email="s1@college.edu",
        status="captured",
        created_at=None,
        order_id="order_claim",
    ):
        self.payments[payment_id] = {
            "id": payment_id,
            "amount": amount,
            "currency": "INR",
            "status": status,
            "email": email,
            "created_at": time.time() if created_at is None else created_at,
            "order_id": order_id,
        }


class BillingHelperTests(unittest.TestCase):
    def test_signatures(self):
        good = sign("order_1|pay_1", KEY_SECRET)
        self.assertTrue(billing.payment_signature_ok("order_1", "pay_1", good, KEY_SECRET))
        self.assertFalse(billing.payment_signature_ok("order_1", "pay_2", good, KEY_SECRET))
        self.assertFalse(billing.payment_signature_ok("order_1", "pay_1", good, ""))
        body = b'{"event":"payment.captured"}'
        self.assertTrue(billing.webhook_signature_ok(body, sign(body, WEBHOOK_SECRET), WEBHOOK_SECRET))
        self.assertFalse(billing.webhook_signature_ok(body + b" ", sign(body, WEBHOOK_SECRET), WEBHOOK_SECRET))

    def test_expiry(self):
        now = time.time()
        self.assertEqual(effective_plan("pro", now + 60), "pro")
        self.assertEqual(effective_plan("pro", now - 60), "free")
        self.assertEqual(effective_plan("pro", None), "pro")
        self.assertEqual(plan_from_metadata({"plan": "pro", "pro_until": "2000-01-01T00:00:00+00:00"}), "free")
        self.assertEqual(plan_from_metadata({"plan": "pro", "pro_until": "2999-01-01T00:00:00Z"}), "pro")
        self.assertAlmostEqual(to_timestamp("1970-01-02T00:00:00Z"), DAY)
        store = PlanStore(RecordStore("plans", base_dir=__import__("tempfile").mkdtemp()))
        store.set("u", "pro", until=now - 1)
        self.assertEqual(store.get("u"), "free")
        self.assertIsNone(store.until("u"))

    def test_public_config_hides_secrets(self):
        with mock.patch.dict(os.environ, {
            "RAZORPAY_KEY_ID": KEY_ID,
            "RAZORPAY_KEY_SECRET": KEY_SECRET,
            "RAZORPAY_WEBHOOK_SECRET": WEBHOOK_SECRET,
            "RAZORPAY_ME_URL": "https://razorpay.me/@joelsmithmohanrajdavid",
        }):
            config = billing.public_config()
        self.assertEqual(config, {
            "enabled": True,
            "key_id": KEY_ID,
            "test_mode": True,
            "price_inr": 100,
            "days": 30,
            "currency": "INR",
            "payment_page_url": "https://razorpay.me/@joelsmithmohanrajdavid",
            "plans": [
                {"id": "pro_10", "days": 10, "price_inr": 30, "label": "10 days"},
                {"id": "pro_20", "days": 20, "price_inr": 60, "label": "20 days"},
                {"id": "pro_30", "days": 30, "price_inr": 100, "label": "30 days"},
            ],
        })
        self.assertNotIn(KEY_SECRET, json.dumps(config))


class BillingApiTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"RAZORPAY_KEY_ID": KEY_ID, "RAZORPAY_KEY_SECRET": KEY_SECRET, "RAZORPAY_WEBHOOK_SECRET": WEBHOOK_SECRET, "ADMIN_EMAILS": "admin@college.edu"})
        self.env.start()
        for key in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"):
            os.environ.pop(key, None)
        self.razorpay = FakeRazorpay()
        main.claim_limiter.reset()
        self.patch = mock.patch.object(billing, "_client", self.razorpay.client)
        self.patch.start()
        self.saved_override = main.app.dependency_overrides.get(main.get_current_user)
        self.as_user({"id": "student-1", "email": "s1@college.edu", "name": "Asha"})
        self.client = TestClient(main.app)

    def tearDown(self):
        self.patch.stop()
        self.env.stop()
        if self.saved_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.saved_override

    def as_user(self, user):
        main.app.dependency_overrides[main.get_current_user] = lambda: user

    def pay(self, payment_id="pay_1", plan_id="pro_30"):
        order = self.client.post("/api/billing/order", json={"plan_id": plan_id}).json()
        return order, {"razorpay_order_id": order["order_id"], "razorpay_payment_id": payment_id, "razorpay_signature": sign(f"{order['order_id']}|{payment_id}", KEY_SECRET)}

    def claim(self, payment_id):
        return self.client.post("/api/billing/claim", json={"payment_id": payment_id})

    def test_config_and_order(self):
        config = self.client.get("/api/billing/config").json()
        self.assertTrue(config["enabled"])
        self.assertEqual(config["price_inr"], 100)
        self.assertEqual(config["days"], 30)
        self.assertEqual(config["plans"], [
            {"id": "pro_10", "days": 10, "price_inr": 30, "label": "10 days"},
            {"id": "pro_20", "days": 20, "price_inr": 60, "label": "20 days"},
            {"id": "pro_30", "days": 30, "price_inr": 100, "label": "30 days"},
        ])
        for plan_id, amount in (("pro_10", 3000), ("pro_20", 6000), ("pro_30", 10000)):
            order = self.client.post("/api/billing/order", json={"plan_id": plan_id}).json()
            self.assertEqual(order["amount"], amount)
            self.assertEqual(order["key_id"], KEY_ID)
            self.assertEqual(self.razorpay.orders[order["order_id"]]["notes"]["user_id"], "student-1")
            self.assertEqual(self.razorpay.orders[order["order_id"]]["notes"]["plan"], plan_id)
            self.assertNotIn(KEY_SECRET, json.dumps(order))

    def test_unknown_plan_is_refused(self):
        response = self.client.post("/api/billing/order", json={"plan_id": "unknown"})
        self.assertEqual(response.status_code, 400)

    def test_missing_plan_defaults_to_30_days(self):
        order = self.client.post("/api/billing/order", json={}).json()
        self.assertEqual(order["amount"], 10000)
        self.assertEqual(order["days"], 30)
        order = self.client.post("/api/billing/order").json()
        self.assertEqual(order["amount"], 10000)
        self.assertEqual(order["days"], 30)

    def test_paying_gives_pro_for_30_days_and_removes_limit(self):
        _, confirmation = self.pay()
        response = self.client.post("/api/billing/verify", json=confirmation)
        self.assertEqual(response.status_code, 200, response.text)
        until = to_timestamp(response.json()["pro_until"])
        self.assertAlmostEqual(until, time.time() + 30 * DAY, delta=60)
        usage = self.client.get("/api/usage/me").json()
        self.assertEqual(usage["plan"], "pro")
        self.assertTrue(usage["unlimited"])
        self.assertEqual(to_timestamp(usage["pro_until"]), until)

    def test_each_plan_grants_the_right_days(self):
        for index, (plan_id, days) in enumerate((("pro_10", 10), ("pro_20", 20), ("pro_30", 30)), 1):
            self.as_user({"id": f"student-{index}", "email": f"s{index}@college.edu", "name": "Student"})
            _, confirmation = self.pay(f"pay_{index}", plan_id)
            response = self.client.post("/api/billing/verify", json=confirmation)
            self.assertEqual(response.status_code, 200, response.text)
            until = to_timestamp(response.json()["pro_until"])
            self.assertAlmostEqual(until, time.time() + days * DAY, delta=60)

    def test_claiming_payment_page_payments_grants_the_exact_plan(self):
        for index, (amount, days) in enumerate(((3000, 10), (6000, 20), (10000, 30)), 1):
            payment_id = f"pay_claim{index}0000"
            self.as_user({"id": f"claim-{index}", "email": f"claim{index}@college.edu", "name": "Claim"})
            self.razorpay.add_payment(payment_id, amount, email=f"claim{index}@college.edu")
            response = self.claim(payment_id)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["days"], days)
            until = to_timestamp(response.json()["pro_until"])
            self.assertAlmostEqual(until, time.time() + days * DAY, delta=60)

    def test_claim_refuses_wrong_amount_and_uncaptured_payment(self):
        self.razorpay.add_payment("pay_wrong50000", 5000)
        response = self.claim("pay_wrong50000")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "The amount must be exactly Rs 30, Rs 60 or Rs 100.")

        self.razorpay.add_payment("pay_pending000", 3000, status="authorized")
        response = self.claim("pay_pending000")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "This payment is not complete yet.")

    def test_claim_refuses_different_email(self):
        self.razorpay.add_payment("pay_otheremail", 3000, email="other@college.edu")
        response = self.claim("pay_otheremail")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["message"],
            "This payment was made with a different email. Pay again using your account email, or contact the admin.",
        )

    def test_claim_reuses_payment_once_and_does_not_extend_again(self):
        self.razorpay.add_payment("pay_reuse00000", 3000)
        first = self.claim("pay_reuse00000")
        self.assertEqual(first.status_code, 200, first.text)
        until = plans.until("student-1")
        again = self.claim("pay_reuse00000")
        self.assertEqual(again.status_code, 409)
        self.assertEqual(again.json()["message"], "This payment has already been used.")
        self.assertEqual(plans.until("student-1"), until)

    def test_another_user_cannot_claim_a_used_payment(self):
        self.razorpay.add_payment("pay_another000", 3000)
        self.assertEqual(self.claim("pay_another000").status_code, 200)
        self.as_user({"id": "student-2", "email": "s1@college.edu", "name": "Other"})
        response = self.claim("pay_another000")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(plans.get("student-2"), "free")

    def test_claim_refuses_payment_older_than_seven_days(self):
        self.razorpay.add_payment("pay_old0000000", 3000, created_at=time.time() - 8 * DAY)
        response = self.claim("pay_old0000000")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["message"], "This payment is older than 7 days.")

    def test_claim_limits_attempts_to_five_per_hour(self):
        for _ in range(5):
            self.assertEqual(self.claim("bad").status_code, 400)
        response = self.claim("bad")
        self.assertEqual(response.status_code, 429)

    def test_same_payment_is_applied_once_and_second_payment_adds_time(self):
        _, confirmation = self.pay("pay_1")
        first = to_timestamp(self.client.post("/api/billing/verify", json=confirmation).json()["pro_until"])
        again = to_timestamp(self.client.post("/api/billing/verify", json=confirmation).json()["pro_until"])
        self.assertEqual(first, again)
        _, second = self.pay("pay_2")
        later = to_timestamp(self.client.post("/api/billing/verify", json=second).json()["pro_until"])
        self.assertAlmostEqual(later - first, 30 * DAY, delta=5)

    def test_bad_signature_and_other_users_order_are_refused(self):
        _, confirmation = self.pay()
        tampered = {**confirmation, "razorpay_signature": "0" * 64}
        self.assertEqual(self.client.post("/api/billing/verify", json=tampered).status_code, 400)
        self.as_user({"id": "student-2", "email": "s2@college.edu"})
        self.assertEqual(self.client.post("/api/billing/verify", json=confirmation).status_code, 403)
        self.assertEqual(plans.get("student-2"), "free")
        self.assertEqual(plans.get("student-1"), "free")

    def test_mismatched_paid_amount_is_refused(self):
        order, confirmation = self.pay("pay_mismatch", "pro_20")
        self.razorpay.orders[order["order_id"]]["amount"] = 3000
        response = self.client.post("/api/billing/verify", json=confirmation)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(plans.get("student-1"), "free")

    def test_not_configured(self):
        os.environ.pop("RAZORPAY_KEY_SECRET")
        self.assertFalse(self.client.get("/api/billing/config").json()["enabled"])
        self.assertEqual(self.client.post("/api/billing/order").status_code, 503)

    def test_expired_pro_gets_the_limit_back(self):
        import pymupdf
        document = pymupdf.open(); document.new_page(); pdf = document.tobytes(); document.close()
        compress = lambda: self.client.post("/api/pdf/compress", files={"files": ("a.pdf", pdf, "application/pdf")})
        plans.set("student-1", "pro", until=time.time() + 60)
        for _ in range(4):
            self.assertEqual(compress().status_code, 200)
        plans.set("student-1", "pro", until=time.time() - 5)
        self.assertEqual(self.client.get("/api/usage/me").json()["plan"], "free")
        for _ in range(3):  # uses made while on Pro were not counted
            self.assertEqual(compress().status_code, 200)
        self.assertEqual(compress().status_code, 429)

    def test_webhook_gives_pro_once(self):
        order = self.client.post("/api/billing/order").json()
        event = {"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_w", "order_id": order["order_id"], "amount": 10000, "notes": {}}}}}
        body = json.dumps(event).encode()
        self.assertEqual(self.client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": "bad"}).status_code, 400)
        ok = self.client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": sign(body, WEBHOOK_SECRET)})
        self.assertEqual(ok.json(), {"status": "ok"})
        until = plans.until("student-1")
        self.client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": sign(body, WEBHOOK_SECRET)})
        self.assertEqual(plans.until("student-1"), until)
        ignored = json.dumps({"event": "payment.failed", "payload": {}}).encode()
        self.assertEqual(self.client.post("/api/billing/webhook", content=ignored, headers={"X-Razorpay-Signature": sign(ignored, WEBHOOK_SECRET)}).json(), {"status": "ignored"})
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        listed = self.client.get("/api/admin/payments").json()["payments"]
        self.assertEqual([(row["payment_id"], row["amount_inr"]) for row in listed], [("pay_w", 100.0)])

    def test_admin_given_pro_keeps_no_end_date(self):
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        self.client.post("/api/admin/users/student-1/plan", json={"plan": "pro"})
        self.as_user({"id": "student-1", "email": "s1@college.edu"})
        _, confirmation = self.pay()
        self.assertIsNone(self.client.post("/api/billing/verify", json=confirmation).json()["pro_until"])
        self.assertEqual(plans.get("student-1"), "pro")

    def test_supabase_stores_plan_end_date(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "service-role-placeholder"
        metadata = {"provider": "email"}
        updates = []

        def update(uid, attributes):
            updates.append((uid, attributes))
            metadata.update(attributes["app_metadata"])

        admin_api = SimpleNamespace(
            get_user_by_id=lambda uid: SimpleNamespace(user=SimpleNamespace(id=uid, app_metadata=dict(metadata))),
            update_user_by_id=update,
        )
        with mock.patch.object(main, "_get_supabase_admin_client", return_value=SimpleNamespace(auth=SimpleNamespace(admin=admin_api))):
            _, confirmation = self.pay("pay_s")
            body = self.client.post("/api/billing/verify", json=confirmation).json()
            self.assertEqual(len(updates), 1)
            saved = updates[0][1]["app_metadata"]
            self.assertEqual(saved["plan"], "pro")
            self.assertEqual(saved["last_payment_id"], "pay_s")
            self.assertEqual(saved["pro_until"], body["pro_until"])
            self.assertEqual(saved["payments"][0]["payment_id"], "pay_s")
            self.assertEqual(saved["payments"][0]["plan_id"], "pro_30")
            self.assertEqual(saved["payments"][0]["days"], 30)
            self.assertEqual(saved["payments"][0]["amount_inr"], 100.0)
            self.assertEqual(saved["payments"][0]["pro_until"], body["pro_until"])
            self.assertEqual(plan_from_metadata(metadata), "pro")

            again = self.client.post("/api/billing/verify", json=confirmation)
            self.assertEqual(again.status_code, 200)
            self.assertEqual(len(updates), 1)
            self.assertEqual(len(metadata["payments"]), 1)

    def test_billing_me_returns_only_current_users_payments(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "service-role-placeholder"
        payments_by_user = {
            "student-1": [{"payment_id": "pay_1", "days": 10, "amount_inr": 30, "paid_at": "2026-01-01T00:00:00+00:00"}],
            "student-2": [{"payment_id": "pay_2", "days": 20, "amount_inr": 60, "paid_at": "2026-01-02T00:00:00+00:00"}],
        }

        def get_user(uid):
            return SimpleNamespace(user=SimpleNamespace(app_metadata={
                "plan": "pro",
                "pro_until": "2999-01-01T00:00:00Z",
                "payments": payments_by_user[uid],
            }))

        fake_client = SimpleNamespace(auth=SimpleNamespace(admin=SimpleNamespace(get_user_by_id=get_user)))
        with mock.patch.object(main, "_get_supabase_admin_client", return_value=fake_client):
            body = self.client.get("/api/billing/me").json()
        self.assertEqual(body["payments"], payments_by_user["student-1"])
        self.assertNotIn("pay_2", json.dumps(body))

    def test_admin_payments_uses_supabase_names_without_emails(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "service-role-placeholder"
        account = SimpleNamespace(
            id="student-1",
            email="private@example.com",
            user_metadata={"full_name": "Asha"},
            app_metadata={"payments": [{
                "payment_id": "pay_admin",
                "order_id": "order_1",
                "plan_id": "pro_10",
                "days": 10,
                "amount_inr": 30,
                "paid_at": "2026-01-01T00:00:00+00:00",
                "pro_until": "2026-01-11T00:00:00+00:00",
            }]},
        )
        admin_api = SimpleNamespace(list_users=lambda page, per_page: [account])
        fake_client = SimpleNamespace(auth=SimpleNamespace(admin=admin_api))
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        with mock.patch.object(main, "_get_supabase_admin_client", return_value=fake_client):
            body = self.client.get("/api/admin/payments").json()
        self.assertEqual(body["payments"][0]["name"], "Asha")
        self.assertEqual(body["payments"][0]["payment_id"], "pay_admin")
        self.assertNotIn("email", json.dumps(body))
        self.assertNotIn("private@example.com", json.dumps(body))
