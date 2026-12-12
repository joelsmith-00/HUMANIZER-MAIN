"""Admin page access and usage counters."""

import os
import unittest

from fastapi.testclient import TestClient

import main
from usage_stats import UsageStats, is_admin


class UsageTests(unittest.TestCase):
    def test_counts_and_errors(self):
        stats = UsageStats()
        stats.record("GET /api/x", 200, 10)
        stats.record("GET /api/x", 502, 30, "u1")
        snapshot = stats.snapshot()
        self.assertEqual(snapshot["total_requests"], 2)
        self.assertEqual(snapshot["endpoints"][0], {"route": "GET /api/x", "count": 2, "errors": 1, "avg_ms": 20.0})
        self.assertEqual(snapshot["active_users"], 1)

    def test_is_admin_reads_env(self):
        original = os.environ.get("ADMIN_EMAILS")
        os.environ["ADMIN_EMAILS"] = "Guide@College.edu, other@x.org"
        try:
            self.assertTrue(is_admin("guide@college.edu"))
            self.assertFalse(is_admin("student@college.edu"))
            self.assertFalse(is_admin(None))
        finally:
            if original is None:
                os.environ.pop("ADMIN_EMAILS", None)
            else:
                os.environ["ADMIN_EMAILS"] = original


class AdminApiTests(unittest.TestCase):
    def setUp(self):
        self.original_override = main.app.dependency_overrides.get(main.get_current_user)
        self.original_env = os.environ.get("ADMIN_EMAILS")
        os.environ["ADMIN_EMAILS"] = "admin@college.edu"
        self.user = {"id": "a", "email": "student@college.edu"}
        main.app.dependency_overrides[main.get_current_user] = lambda: self.user
        self.client = TestClient(main.app)

    def tearDown(self):
        if self.original_env is None:
            os.environ.pop("ADMIN_EMAILS", None)
        else:
            os.environ["ADMIN_EMAILS"] = self.original_env
        if self.original_override is None:
            main.app.dependency_overrides.pop(main.get_current_user, None)
        else:
            main.app.dependency_overrides[main.get_current_user] = self.original_override

    def test_only_admins_see_stats(self):
        self.assertEqual(self.client.get("/api/admin/me").json(), {"is_admin": False})
        self.assertEqual(self.client.get("/api/admin/stats").status_code, 403)
        self.user = {"id": "b", "email": "admin@college.edu"}
        self.client.get("/api/health")
        response = self.client.get("/api/admin/stats")
        self.assertEqual(response.status_code, 200)
        routes = [e["route"] for e in response.json()["usage"]["endpoints"]]
        self.assertIn("GET /api/health", routes)
        self.assertIn("providers", response.json())


if __name__ == "__main__":
    unittest.main()
