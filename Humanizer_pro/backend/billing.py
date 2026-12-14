"""Razorpay payments for the Pro plan.

Flow (Razorpay Standard Checkout):
1. The app asks the server for an order (`POST /api/billing/order`). The server creates it with Razorpay using the
   secret key and puts the user's id in the order's notes.
2. The browser opens Razorpay Checkout with that order. The student pays with UPI, card, netbanking or a wallet.
3. Checkout returns payment id + order id + signature. The server checks the signature with the secret key
   (`POST /api/billing/verify`), confirms the order belongs to this user, and gives Pro.
4. Razorpay also calls the webhook (`POST /api/billing/webhook`) for `payment.captured` / `order.paid`, so the
   user still gets Pro if they closed the tab before step 3. Each payment is applied only once.

Settings (environment variables, server only; never put the secret in the frontend):
  RAZORPAY_KEY_ID          rzp_test_... or rzp_live_... (the public half, sent to the browser)
  RAZORPAY_KEY_SECRET      the secret half
  RAZORPAY_WEBHOOK_SECRET  the secret you type when you add the webhook in the Razorpay dashboard
  RAZORPAY_ME_URL          public Razorpay payment page URL (default empty)
  PRO_PRICE_INR            price of one Pro period in rupees (default 99)
  PRO_PLAN_DAYS            length of one Pro period in days (default 30)
"""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time
from typing import Any

import httpx

from job_store import RecordStore

API_BASE = "https://api.razorpay.com/v1"
PLANS = (
    {"id": "pro_10", "days": 10, "price_inr": 30, "label": "10 days"},
    {"id": "pro_20", "days": 20, "price_inr": 60, "label": "20 days"},
    {"id": "pro_30", "days": 30, "price_inr": 100, "label": "30 days"},
)
PLAN_BY_ID = {plan["id"]: plan for plan in PLANS}


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def settings() -> dict[str, Any]:
    key_id = (os.getenv("RAZORPAY_KEY_ID") or "").strip()
    key_secret = (os.getenv("RAZORPAY_KEY_SECRET") or "").strip()
    return {
        "key_id": key_id,
        "key_secret": key_secret,
        "webhook_secret": (os.getenv("RAZORPAY_WEBHOOK_SECRET") or "").strip(),
        "enabled": bool(key_id and key_secret),
        "test_mode": key_id.startswith("rzp_test_"),
        "price_inr": PLAN_BY_ID["pro_30"]["price_inr"],
        "days": PLAN_BY_ID["pro_30"]["days"],
        "currency": "INR",
        "payment_page_url": (os.getenv("RAZORPAY_ME_URL") or "").strip(),
    }


def public_config() -> dict[str, Any]:
    """What the browser may see: never the secrets."""
    config = settings()
    public = {key: config[key] for key in ("enabled", "key_id", "test_mode", "price_inr", "days", "currency", "payment_page_url")}
    public["plans"] = [dict(plan) for plan in PLANS]
    return public


def plan_for_id(plan_id: str) -> dict[str, Any]:
    plan = PLAN_BY_ID.get(plan_id)
    if plan is None:
        raise BillingError("Unknown Pro plan.", 400)
    return dict(plan)


def plan_for_amount(paise: int) -> dict[str, Any]:
    for plan in PLANS:
        if plan["price_inr"] * 100 == paise:
            return dict(plan)
    raise BillingError("The amount must be exactly Rs 30, Rs 60 or Rs 100.", 400)


def _client(config: dict[str, Any], client: httpx.Client | None) -> httpx.Client:
    return client or httpx.Client(base_url=API_BASE, auth=(config["key_id"], config["key_secret"]), timeout=20)


def _call(method: str, path: str, config: dict[str, Any], client: httpx.Client | None = None, **kwargs: Any) -> dict[str, Any]:
    owned = client is None
    http = _client(config, client)
    try:
        response = http.request(method, path, **kwargs)
    except httpx.HTTPError as exc:
        raise BillingError("Could not reach Razorpay. Please try again in a minute.", 502) from exc
    finally:
        if owned:
            http.close()
    if response.status_code >= 400:
        try:
            description = response.json().get("error", {}).get("description") or ""
        except ValueError:
            description = ""
        if response.status_code in (401, 403):
            raise BillingError("Razorpay rejected the API keys. Check RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.", 502)
        raise BillingError(f"Razorpay error: {description or response.status_code}", 502)
    return response.json()


def create_order(user_id: str, plan_id: str = "pro_30", client: httpx.Client | None = None) -> dict[str, Any]:
    config = settings()
    plan = plan_for_id(plan_id)
    if not config["enabled"]:
        raise BillingError("Payments are not set up on this server yet.", 503)
    amount = plan["price_inr"] * 100  # Razorpay amounts are in paise
    receipt = f"pro-{user_id[:12]}-{int(time.time())}"[:40]
    order = _call("POST", "/orders", config, client, json={
        "amount": amount,
        "currency": config["currency"],
        "receipt": receipt,
        "notes": {"user_id": user_id, "plan": plan_id, "days": str(plan["days"])},
    })
    return {
        "order_id": order["id"],
        "amount": order.get("amount", amount),
        "currency": order.get("currency", config["currency"]),
        "key_id": config["key_id"],
        "price_inr": plan["price_inr"],
        "days": plan["days"],
    }


def fetch_order(order_id: str, client: httpx.Client | None = None) -> dict[str, Any]:
    return _call("GET", f"/orders/{order_id}", settings(), client)


def fetch_payment(payment_id: str, client: httpx.Client | None = None) -> dict[str, Any]:
    return _call("GET", f"/payments/{payment_id}", settings(), client)


def _hmac(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def payment_signature_ok(order_id: str, payment_id: str, signature: str, key_secret: str | None = None) -> bool:
    secret = key_secret if key_secret is not None else settings()["key_secret"]
    if not (secret and order_id and payment_id and signature):
        return False
    return hmac.compare_digest(_hmac(secret, f"{order_id}|{payment_id}".encode()), signature)


def webhook_signature_ok(body: bytes, signature: str, webhook_secret: str | None = None) -> bool:
    secret = webhook_secret if webhook_secret is not None else settings()["webhook_secret"]
    if not (secret and signature):
        return False
    return hmac.compare_digest(_hmac(secret, body), signature)


class PaymentLog:
    """Payments that have already given Pro, so a payment is never applied twice (verify + webhook)."""

    def __init__(self, store: RecordStore | None = None) -> None:
        self._store = store or RecordStore("payments")
        self._lock = threading.Lock()
        self._cache: dict[str, dict[str, Any]] = {}
        self._loaded = False

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        for record in self._store.load_all().values():
            if record and record.get("payment_id"):
                self._cache[str(record["payment_id"])] = record

    def claim(self, payment_id: str, record: dict[str, Any]) -> bool:
        """True the first time a payment is seen; False if it was already applied."""
        with self._lock:
            self._load()
            if payment_id in self._cache:
                return False
            entry = {**record, "payment_id": payment_id, "at": time.time()}
            self._cache[payment_id] = entry
            self._store.save(payment_id, dict(entry))
            return True

    def forget(self, payment_id: str) -> None:
        with self._lock:
            self._cache.pop(payment_id, None)
            self._store.delete(payment_id)

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            self._load()
            return sorted(self._cache.values(), key=lambda item: item.get("at") or 0, reverse=True)[:limit]

    def reset(self) -> None:
        with self._lock:
            self._cache.clear()
            self._loaded = True


payments = PaymentLog()
