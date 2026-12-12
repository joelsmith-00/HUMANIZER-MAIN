"""Pro plan: admins grant it, Pro users have no hourly limit, and the admin list shows every Supabase account."""

import os
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

import pymupdf
from fastapi.testclient import TestClient

import main
from job_store import RecordStore
from plans import PlanStore, plan_from_metadata, plans, valid_user_id


def make_pdf():
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "P1")
    data = document.tobytes()
    document.close()
    return data


class FakeAdmin:
    def __init__(self, accounts):
        self.accounts = accounts
        self.updates = []

    def list_users(self, page=None, per_page=None):
        start = ((page or 1) - 1) * (per_page or 50)
        return self.accounts[start:start + (per_page or 50)]

    def update_user_by_id(self, user_id, attributes):
        self.updates.append((user_id, attributes))
        return SimpleNamespace(user=SimpleNamespace(id=user_id))


def account(user_id, name, plan=None, signed_in=True):
    return SimpleNamespace(
        id=user_id,
        email=f"{user_id}@college.edu",
        phone="+919876543210",
        user_metadata={"full_name": name, "role": "student"},
        app_metadata={"provider": "email", **({"plan": plan} if plan else {})},
        created_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        last_sign_in_at=datetime(2026, 12, 10, tzinfo=timezone.utc) if signed_in else None,
    )


class PlanStoreTests(unittest.TestCase):
    def test_plans_persist_across_restarts(self):
        folder = tempfile.mkdtemp()
        first = PlanStore(RecordStore("plans", base_dir=folder))
        self.assertEqual(first.get("u1"), "free")
        first.set("u1", "pro", by="admin")
        self.assertEqual(PlanStore(RecordStore("plans", base_dir=folder)).get("u1"), "pro")

    def test_unknown_plan_is_refused(self):
        with self.assertRaises(ValueError):
            plans.set("u1", "gold")

    def test_metadata_and_ids(self):
        self.assertEqual(plan_from_metadata({"plan": "pro"}), "pro")
        self.assertIsNone(plan_from_metadata({"plan": "gold"}))
        self.assertIsNone(plan_from_metadata(None))
        self.assertTrue(valid_user_id("0b6c2a3e-1111-4c4c-9999-123456789abc"))
        self.assertFalse(valid_user_id("../etc/passwd"))


class PlanApiTests(unittest.TestCase):
    def setUp(self):
        self.saved_override = main.app.dependency_overrides.get(main.get_current_user)
        self.saved_env = {key: os.environ.get(key) for key in ("ADMIN_EMAILS", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY")}
        os.environ["ADMIN_EMAILS"] = "admin@college.edu"
        for key in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY"):
            os.environ.pop(key, None)
        self.client = TestClient(main.app)

    def tearDown(self):
        if self.saved_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.saved_override
        for key, value in self.saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def as_user(self, user):
        main.app.dependency_overrides[main.get_current_user] = lambda: user

    def compress(self):
        return self.client.post("/api/pdf/compress", files={"files": ("a.pdf", make_pdf(), "application/pdf")})

    def test_admin_grants_pro_and_limit_goes_away(self):
        student = {"id": "student-9", "email": "s9@college.edu", "name": "Kavya"}
        self.as_user(student)
        for _ in range(3):
            self.assertEqual(self.compress().status_code, 200)
        self.assertEqual(self.compress().status_code, 429)
        self.assertEqual(self.client.get("/api/usage/me").json()["plan"], "free")

        self.as_user({"id": "admin", "email": "admin@college.edu"})
        granted = self.client.post("/api/admin/users/student-9/plan", json={"plan": "pro"})
        self.assertEqual(granted.status_code, 200)
        self.assertEqual(granted.json(), {"id": "student-9", "plan": "pro", "saved_to": "server"})

        self.as_user(student)
        self.assertEqual(self.compress().status_code, 200)
        usage = self.client.get("/api/usage/me").json()
        self.assertEqual(usage["plan"], "pro")
        self.assertTrue(usage["unlimited"])

        self.as_user({"id": "admin", "email": "admin@college.edu"})
        self.assertEqual(self.client.post("/api/admin/users/student-9/plan", json={"plan": "free"}).status_code, 200)
        self.as_user(student)
        self.assertEqual(self.compress().status_code, 429)

    def test_only_admins_change_plans(self):
        self.as_user({"id": "s", "email": "s@college.edu"})
        self.assertEqual(self.client.post("/api/admin/users/s/plan", json={"plan": "pro"}).status_code, 403)
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        self.assertEqual(self.client.post("/api/admin/users/s/plan", json={"plan": "gold"}).status_code, 400)
        self.assertEqual(self.client.post("/api/admin/users/bad%20id/plan", json={"plan": "pro"}).status_code, 400)

    def test_supabase_lists_every_account_and_saves_plan(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "service-role-placeholder"
        admin_api = FakeAdmin([account("u-1", "Priya", plan="pro"), account("u-2", "Arun", signed_in=False), account("u-3", "")])
        fake_client = SimpleNamespace(auth=SimpleNamespace(admin=admin_api))
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        with mock.patch.object(main, "_get_supabase_admin_client", return_value=fake_client):
            body = self.client.get("/api/admin/users").json()
            self.assertEqual(body["source"], "supabase-auth")
            self.assertEqual(body["pro"], 1)
            names = {user["name"]: user for user in body["users"]}
            self.assertEqual(names["Priya"]["plan"], "pro")
            self.assertEqual(names["Arun"]["plan"], "free")
            self.assertIsNone(names["Arun"]["last_sign_in"])
            self.assertTrue(names["Priya"]["last_sign_in"].startswith("2026-12-10"))
            self.assertIn("Unnamed user", names)
            for user in body["users"]:
                self.assertNotIn("email", user)
                self.assertNotIn("phone", user)

            saved = self.client.post("/api/admin/users/u-2/plan", json={"plan": "pro"})
            self.assertEqual(saved.json()["saved_to"], "supabase")
            self.assertEqual(admin_api.updates, [("u-2", {"app_metadata": {"plan": "pro", "pro_until": None}})])

    def test_supabase_failure_is_reported(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "service-role-placeholder"

        class Broken(FakeAdmin):
            def update_user_by_id(self, user_id, attributes):
                raise RuntimeError("user not found")

        fake_client = SimpleNamespace(auth=SimpleNamespace(admin=Broken([])))
        self.as_user({"id": "admin", "email": "admin@college.edu"})
        with mock.patch.object(main, "_get_supabase_admin_client", return_value=fake_client):
            response = self.client.post("/api/admin/users/u-9/plan", json={"plan": "pro"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(plans.get("u-9"), "free")

    def test_token_check_reads_plan_from_app_metadata(self):
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        os.environ["SUPABASE_ANON_KEY"] = "anon-placeholder"
        main.app.dependency_overrides.pop(main.get_current_user, None)
        user = account("u-7", "Nila", plan="pro")
        fake = SimpleNamespace(auth=SimpleNamespace(get_user=lambda token: SimpleNamespace(user=user)))
        with mock.patch.object(main, "_get_supabase_client", return_value=fake):
            current = main.get_current_user("Bearer token")
        self.assertEqual(current["plan"], "pro")
        self.assertEqual(plans.get("u-7"), "pro")
